"""Tandas SMS contra un puerto en memoria. Nunca abre hardware ni envía tráfico real."""

import json
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

import test_bridge_results as fixtures
import tanda_sms
from sms_encoding import analizar_texto
from test_sms_encoding import descodificar


puente = fixtures.puente


class PuertoTanda(fixtures.PuertoMemoria):
    """Responde a la secuencia AT completa y a cada CMGS sin simular su implementación."""

    def __init__(self, respuestas=(), *, fallo_cierre=False, fallo_restauracion=False, fallo_preparacion=False):
        super().__init__()
        self.respuestas = iter(respuestas)
        self.escrituras = []
        self.textos = []
        self.cmgs = 0
        self.en_texto = False
        self.desconectado = False
        self.fallo_cierre = fallo_cierre
        self.fallo_restauracion = fallo_restauracion
        self.fallo_preparacion = fallo_preparacion
        self.formato = {"CMGF": "1", "CSCS": '"IRA"', "CSMP": "17,167,0,0"}

    def __exit__(self, *_):
        self.cerrado = True
        if self.fallo_cierre:
            raise OSError("CloseHandle falló")

    def read(self, cantidad):
        if self.desconectado:
            raise OSError("USB desconectado después de Ctrl-Z")
        return super().read(cantidad)

    def write(self, datos):
        self.escrituras.append(datos)
        if datos == b"\x1a":
            self.en_texto = False
            respuesta = next(self.respuestas, f"+CMGS: {self.cmgs}\r\nOK\r\n".encode())
            if respuesta is None:
                self.desconectado = True
            else:
                self.pendiente.extend(respuesta)
            return len(datos)
        if self.en_texto:
            self.textos.append(datos.decode("ascii"))
            return len(datos)
        orden = datos.decode("ascii").strip()
        self.ordenes.append(orden)
        if orden.startswith('AT+CMGS='):
            self.cmgs += 1
            self.en_texto = True
            self.pendiente.extend(b"\r\n> ")
            return len(datos)
        valores = {"AT": "", "AT+CGMI": "SIMCOM", "AT+CGMM": self.modelo, "AT+CGMR": "F101",
                   "AT+CFUN?": "+CFUN: 1", "AT+CPIN?": "+CPIN: READY", "AT+CREG?": "+CREG: 0,1",
                   "AT+CEREG?": "+CEREG: 0,1", "AT+CSQ": "+CSQ: 20,99",
                   "AT+CPSI?": "+CPSI: LTE,Online,001-01", "AT+COPS?": '+COPS: 0,2,"00101",7'}
        if self.fallo_preparacion and self.cmgs and orden == "AT+CPIN?":
            respuesta = "ERROR\r\n"
        elif self.fallo_restauracion and self.cmgs and orden == "AT+CMGF=1":
            respuesta = "ERROR\r\n"
        elif orden in valores:
            respuesta = valores[orden] + "\r\nOK\r\n"
        elif orden.startswith("AT+") and orden.endswith("?") and orden[3:-1] in self.formato:
            nombre = orden[3:-1]
            respuesta = f"+{nombre}: {self.formato[nombre]}\r\nOK\r\n"
        elif orden.startswith("AT+") and orden.partition("=")[0][3:] in self.formato:
            nombre, _, valor = orden[3:].partition("=")
            self.formato[nombre] = valor
            respuesta = "OK\r\n"
        else:
            raise AssertionError(f"Orden inesperada en el puerto de prueba: {orden}")
        self.pendiente.extend(respuesta.encode("ascii"))
        return len(datos)


class TandasPanel(unittest.TestCase):
    setUp = fixtures.ResultadosPuente.setUp

    def ejecutar(self, cantidad=3, *, respuestas=(), pausa_error=None, texto="Prueba exacta", **fallos):
        self.id = str(uuid4())
        self.o = puente.opciones({"servicio": "sms", "tipo_demo": "texto", "texto_demo": texto, "red": "actual",
                                  "destino_sms": "+12025550123", "cantidad_sms": cantidad})
        self.serial = PuertoTanda(respuestas, **fallos)
        self.abrir.reset_mock()
        self.abrir.return_value = self.serial
        pausa = Mock(side_effect=pausa_error)
        with patch.object(tanda_sms, "time", SimpleNamespace(sleep=pausa)):
            resultado = puente.prueba_fisica(self.o, self.id)
        self.abrir.assert_called_once()
        self.assertTrue(self.serial.cerrado)
        fila = puente.atender({"action": "history_detail", "id": self.id})
        for campo in ("status", "detail", "smsRequested", "smsAccepted"):
            self.assertEqual(fila[campo], resultado[campo])
        self.assertEqual(self.serial.escrituras.count(b"\x1a"), self.serial.cmgs)
        self.assertNotIn(b"\x1b", self.serial.escrituras)
        return resultado, fila, pausa

    def test_una_a_cinco_confirmaciones_envian_exactamente_lo_solicitado(self):
        for cantidad in range(1, 6):
            with self.subTest(cantidad=cantidad):
                resultado, fila, pausa = self.ejecutar(cantidad)
                self.assertEqual(resultado["status"], "passed")
                self.assertEqual((resultado["smsRequested"], resultado["smsAccepted"]), (cantidad, cantidad))
                self.assertEqual(self.serial.cmgs, cantidad)
                self.assertEqual([descodificar(pdu)["texto"] for pdu in self.serial.textos], ["Prueba exacta"] * cantidad)
                self.assertEqual(pausa.call_args_list, [unittest.mock.call(2)] * (cantidad - 1))
                aceptados = [e for e in fila["events"] if e["event"] == "SMS_ACEPTADO"]
                self.assertEqual([e["smsAccepted"] for e in aceptados], list(range(1, cantidad + 1)))
                self.assertEqual([e["smsIndex"] for e in aceptados], list(range(1, cantidad + 1)))
                self.assertEqual(fila["events"][0]["smsRequested"], cantidad)
                self.assertEqual(self.serial.formato, {"CMGF": "1", "CSCS": '"IRA"', "CSMP": "17,167,0,0"})

    def test_rechazo_segundo_detiene_tanda_y_conserva_aceptado_primero(self):
        resultado, _, pausa = self.ejecutar(respuestas=[b"+CMGS: 1\r\nOK\r\n", b"+CMS ERROR: 42\r\n"])
        self.assertEqual((resultado["status"], resultado["smsAccepted"]), ("failed", 1))
        self.assertEqual(self.serial.cmgs, 2)
        pausa.assert_called_once_with(2)
        self.assertIn("rechazó", resultado["detail"])

    def test_usb_perdido_despues_de_ctrl_z_segundo_es_incierto_sin_tercero(self):
        resultado, _, pausa = self.ejecutar(respuestas=[b"+CMGS: 1\r\nOK\r\n", None])
        self.assertEqual((resultado["status"], resultado["smsAccepted"]), ("uncertain", 1))
        self.assertEqual(self.serial.cmgs, 2)
        pausa.assert_called_once_with(2)
        self.assertIn("USB desconectado", resultado["detail"])

    def test_fallo_preparando_segundo_no_se_convierte_en_exito_ni_incertidumbre(self):
        resultado, _, pausa = self.ejecutar(fallo_preparacion=True)
        self.assertEqual((resultado["status"], resultado["smsAccepted"]), ("failed", 1))
        self.assertEqual(self.serial.cmgs, 1)
        pausa.assert_called_once_with(2)

    def test_restauracion_fallida_bloquea_siguiente_cmgs(self):
        resultado, _, pausa = self.ejecutar(fallo_restauracion=True)
        self.assertEqual((resultado["status"], resultado["smsAccepted"]), ("failed", 1))
        self.assertEqual(self.serial.cmgs, 1)
        pausa.assert_not_called()
        self.assertIn("CMGF", resultado["detail"])

    def test_advertencia_con_terminal_disponible_tambien_bloquea_siguiente(self):
        def advertir(at, destino, texto, **_):
            at.emitir("ENVIO_SMS", "Un Ctrl-Z.")
            at.emitir("SMS_ACEPTADO", "SMS aceptado con referencia 1.")
            at.emitir("RESTAURACION_PENDIENTE", "No se confirmó la preferencia de radio.")
            self.assertTrue(at.disponible)
            return 1

        self.o = puente.opciones({"servicio": "sms", "cantidad_sms": 3, "red": "actual"})
        with patch.object(tanda_sms, "enviar_desde_modem", side_effect=advertir) as enviar, \
                patch.object(tanda_sms, "time", SimpleNamespace(sleep=Mock())) as reloj:
            resultado = puente.prueba_fisica(self.o, self.id)
        self.assertEqual((resultado["status"], resultado["smsAccepted"]), ("failed", 1))
        enviar.assert_called_once()
        reloj.sleep.assert_not_called()

    def test_cierre_fallido_despues_de_todos_aceptados_conserva_exito_y_advertencia(self):
        resultado, _, _ = self.ejecutar(fallo_cierre=True)
        self.assertEqual((resultado["status"], resultado["smsAccepted"]), ("passed", 3))
        self.assertIn("CloseHandle falló", resultado["detail"])

    def test_interrupcion_durante_pausa_conserva_resultado_parcial(self):
        resultado, _, pausa = self.ejecutar(pausa_error=KeyboardInterrupt())
        self.assertEqual((resultado["status"], resultado["smsAccepted"]), ("failed", 1))
        self.assertEqual(self.serial.cmgs, 1)
        pausa.assert_called_once_with(2)

    def test_limites_invalidos_se_rechazan_antes_de_abrir_usb(self):
        for cantidad in (0, 6, -1, True, False, 1.0, "3", None):
            with self.subTest(cantidad=cantidad), self.assertRaisesRegex(ValueError, "entre 1 y 5"):
                puente.atender({"action": "run", "id": self.id, "options": {
                    "servicio": "sms", "cantidad_sms": cantidad, "destino_sms": "+12025550123"}})
        self.seleccionar.assert_not_called()
        self.abrir.assert_not_called()

    def test_texto_libre_y_largo_es_exacto_y_limites_son_tecnicos(self):
        for texto in ("A", "A" * 161, "  Mi prueba  ", "Hola Luis :)", "Texto\n", "Texto\x1a", "Mañana á ☺"):
            self.assertEqual(puente.opciones({"tipo_demo": "texto", "texto_demo": texto}).muestra, texto)
        for texto in ("", "A" * (152 * 255 + 1), "😀", "\ud800"):
            with self.subTest(texto=repr(texto)), self.assertRaises(ValueError):
                puente.opciones({"tipo_demo": "texto", "texto_demo": texto})

    def test_pdu_no_inyecta_controles_ni_publica_destino_en_bitacora(self):
        texto = "Hola Luis :)\n¿Mañana? á\rAT+CMGS=1\x1a\x1b\x00"
        resultado, fila, _ = self.ejecutar(1, texto=texto)
        self.assertEqual(resultado["status"], "passed")
        self.assertEqual(descodificar(self.serial.textos[0])["texto"], texto)
        self.assertRegex(self.serial.textos[0], r"\A[0-9A-F]+\Z")
        self.assertNotIn(self.o.destino_sms, str(fila))
        self.assertNotIn(self.serial.textos[0], str(fila))
        comando, = [c for c in self.serial.ordenes if c.startswith("AT+CMGS=")]
        self.assertEqual(comando, f"AT+CMGS={len(bytes.fromhex(self.serial.textos[0])) - 1}")

    def test_multipart_cuenta_mensajes_completos_y_referencias_distintas_por_copia(self):
        texto = "Texto á con ñ y salto\n" * 8
        n = len(analizar_texto(texto).partes)
        resultado, fila, pausa = self.ejecutar(3, texto=texto)
        self.assertEqual((resultado["smsRequested"], resultado["smsAccepted"]), (3, 3))
        self.assertEqual(self.serial.cmgs, 3 * n)
        decodificadas = [descodificar(pdu) for pdu in self.serial.textos]
        referencias = []
        for inicio in range(0, len(decodificadas), n):
            mensaje = decodificadas[inicio:inicio + n]
            self.assertEqual("".join(parte["texto"] for parte in mensaje), texto)
            referencias.append(mensaje[0]["cabecera"][3:5])
            self.assertTrue(all(p["cabecera"][3:5] == referencias[-1] for p in mensaje))
        self.assertEqual(len(set(referencias)), 3)
        aceptaciones = [e for e in fila["events"] if e["event"] == "SMS_ACEPTADO"]
        partes = [e for e in fila["events"] if e["event"] == "SMS_PARTE_ACEPTADA"]
        self.assertEqual(len(aceptaciones), 3)
        self.assertEqual(len(partes), 3 * n)
        self.assertEqual([e["smsAccepted"] for e in aceptaciones], [1, 2, 3])
        self.assertEqual(pausa.call_count, 2)

    def test_falla_segunda_parte_no_cuenta_mensaje_ni_envia_tercera(self):
        for respuesta, estado in ((b"+CMS ERROR: 42\r\n", "failed"), (None, "uncertain")):
            with self.subTest(estado=estado):
                resultado, fila, pausa = self.ejecutar(3, texto="á" * 140,
                    respuestas=[b"+CMGS: 1\r\nOK\r\n", respuesta])
                self.assertEqual((resultado["status"], resultado["smsAccepted"]), (estado, 0))
                self.assertEqual(self.serial.cmgs, 2)
                self.assertEqual(sum(e["event"] == "SMS_PARTE_ACEPTADA" for e in fila["events"]), 1)
                self.assertFalse(any(e["event"] == "SMS_ACEPTADO" for e in fila["events"]))
                pausa.assert_not_called()

    def test_recuperacion_entre_partes_confirmadas_es_parcial_no_incierta(self):
        for evento_final, esperado in ((None, "failed"), ("ENVIO_SMS", "uncertain")):
            with self.subTest(evento=evento_final):
                self.id = str(uuid4())
                o = puente.opciones({"servicio": "sms", "cantidad_sms": 1, "texto_demo": "á" * 140, "tipo_demo": "texto"})
                with puente.RegistroPanel(self.carpeta, self.id, o) as log:
                    log.emitir("APERTURA", "Inicio", id_ensayo=self.id, servicio="sms", red="actual")
                    log.emitir("ENVIO_SMS", "Primera parte.", smsPartIndex=1, smsParts=3)
                    log.emitir("SMS_PARTE_ACEPTADA", "Primera parte confirmada.", smsPartIndex=1, smsParts=3)
                    if evento_final:
                        log.emitir(evento_final, "Segunda parte.", smsPartIndex=2, smsParts=3)
                fila = puente.leer_ensayo(log.ruta)
                self.assertEqual((fila["status"], fila["smsAccepted"]), (esperado, 0))

    def test_mensaje_completo_anterior_se_conserva_si_siguiente_queda_parcial(self):
        resultado, fila, pausa = self.ejecutar(3, texto="á" * 71,
            respuestas=[b"+CMGS: 1\r\nOK\r\n", b"+CMGS: 2\r\nOK\r\n",
                        b"+CMGS: 3\r\nOK\r\n", None])
        self.assertEqual((resultado["status"], resultado["smsAccepted"]), ("uncertain", 1))
        self.assertEqual(self.serial.cmgs, 4)
        self.assertEqual(sum(e["event"] == "SMS_ACEPTADO" for e in fila["events"]), 1)
        pausa.assert_called_once_with(2)

    def test_recupera_tanda_interrumpida_y_reconcilia_finish_con_evidencia_durable(self):
        casos = [(1, None, "failed"), (1, "pendiente", "uncertain"), (1, "rechazado", "failed"),
                 (3, None, "passed")]
        for aceptados, ultimo, esperado in casos:
            with self.subTest(aceptados=aceptados, ultimo=ultimo):
                self.id = str(uuid4())
                o = puente.opciones({"servicio": "sms", "cantidad_sms": 3})
                with puente.RegistroPanel(self.carpeta, self.id, o) as log:
                    log.emitir("APERTURA", "Placa identificada.", id_ensayo=self.id, servicio="sms", red="actual")
                    for indice in range(aceptados):
                        log.emitir("ENVIO_SMS", "Un Ctrl-Z.")
                        log.emitir("SMS_ACEPTADO", f"SMS aceptado con referencia {indice}.")
                    if ultimo:
                        log.emitir("ENVIO_SMS", "Un Ctrl-Z.")
                    if ultimo == "rechazado":
                        log.emitir("RX", "+CMS ERROR: 42")
                with log.ruta.open("a", encoding="utf-8") as archivo:
                    archivo.write('{"evento": "RX"')
                fila = puente.leer_ensayo(log.ruta)
                self.assertEqual((fila["status"], fila["smsAccepted"]), (esperado, aceptados))
                self.assertEqual(fila["smsRequested"], 3)
                for _ in range(2):
                    final = puente.completar_log({"id": self.id, "status": "passed", "detail": "Estado IPC atrasado.",
                                                  "smsRequested": 3, "smsAccepted": 0})
                    self.assertEqual((final["status"], final["smsAccepted"]), (esperado, aceptados))
                    self.assertNotIn("IPC atrasado", final["detail"])
                lineas = log.ruta.read_text(encoding="utf-8").splitlines()
                self.assertEqual(sum('"evento": "RESULTADO"' in linea for linea in lineas), 1)
                pagina = puente.atender({"action": "history_page", "page": 1, "size": 50})
                resumen = next(f for f in pagina["rows"] if f["id"] == self.id)
                self.assertEqual((resumen["smsRequested"], resumen["smsAccepted"]), (3, aceptados))

    def test_bitacora_sms_historica_sin_cantidad_sigue_siendo_un_sms(self):
        ruta = self.carpeta / f"historico_{self.id}.jsonl"
        self.carpeta.mkdir()
        registros = [dict(evento="APERTURA", hora="2026-12-01T10:00:00Z", detalle="Inicio",
                          id_ensayo=self.id, servicio="sms", red="actual"),
                     dict(evento="SMS_ACEPTADO", hora="2026-12-01T10:00:01Z", detalle="SMS aceptado.")]
        ruta.write_text("\n".join(json.dumps(r) for r in registros), encoding="utf-8")
        fila = puente.leer_ensayo(ruta)
        self.assertEqual((fila["status"], fila["smsRequested"], fila["smsAccepted"]), ("passed", 1, 1))
