"""Preparación IP con reloj y puerto simulados; nunca abre hardware."""

from collections import deque
import unittest
from unittest.mock import Mock, patch

from ensayo_datos import ejecutar_datos, esperar_paquetes, preparar_datos
from opciones_ensayo import cargar
from terminal_at import FalloPrueba
from test_ensayo import fuente, modem_datos


class Reloj:
    def __init__(self):
        self.ahora = 0
        self.pausas = []

    def monotonic(self):
        return self.ahora

    def sleep(self, segundos):
        self.pausas.append(segundos)
        self.ahora += segundos


class PreparacionDatos(unittest.TestCase):
    def setUp(self):
        self.reloj = Reloj()
        for modulo in ("ensayo_datos", "modem_brco", "terminal_at"):
            parche = patch(f"{modulo}.time", self.reloj)
            parche.start()
            self.addCleanup(parche.stop)

    def modem(self, rat="LTE", *, activo=True, respuestas=None):
        at = modem_datos(rat, activo=activo)
        at.emitir = Mock()
        original = at.puerto.responder
        secuencias = {orden: deque(filas) for orden, filas in (respuestas or {}).items()}

        def responder(orden):
            if orden not in secuencias:
                return original(orden)
            cola = secuencias[orden]
            fila = cola.popleft() if len(cola) > 1 else cola[0]
            return fila + "\r\nOK\r\n"

        at.puerto.responder = responder
        return at

    def ejecutar(self, at, *, red="lte", espera=16, servicio="http"):
        return ejecutar_datos(at, cargar([], fuente=fuente(
            RED=red, SERVICIO=servicio, ESPERA_REGISTRO=espera, ESTADO_HTTP=200)))

    def sin_trafico(self, at):
        self.assertFalse(any(orden.startswith(("AT+CPING=", "AT+HTTPINIT", "AT+HTTPACTION="))
                             for orden in at.puerto.enviadas))

    def test_rechazo_actual_puede_evolucionar_a_busqueda_y_roaming(self):
        at = self.modem(respuestas={"AT+CEREG?": ["+CEREG: 0,3", "+CEREG: 0,2", "+CEREG: 0,5"]})
        self.assertIn("LTE (4G)", self.ejecutar(at))
        self.assertEqual(self.reloj.ahora, 10)
        estados = [llamada.kwargs["estado"] for llamada in at.emitir.call_args_list
                   if llamada.args[0] == "REGISTRO"]
        self.assertEqual(estados[:3], [3, 2, 5])
        self.assertEqual(at.puerto.enviadas.count("AT+HTTPACTION=0"), 1)
        self.assertNotIn("AT+CGACT=1,1", at.puerto.enviadas)
        self.assertFalse(any(orden.startswith(("AT+CGATT=", "AT+CFUN=")) for orden in at.puerto.enviadas))

    def test_rechazo_persistente_agota_una_ventana_sin_trafico(self):
        at = self.modem(respuestas={"AT+CEREG?": ["+CEREG: 0,3"]})
        with self.assertRaisesRegex(FalloPrueba, "11 s.*CEREG=3"):
            self.ejecutar(at, espera=11)
        self.assertEqual(self.reloj.pausas, [5, 5, 1])
        self.assertEqual(at.puerto.enviadas.count("AT+CEREG?"), 3)
        self.sin_trafico(at)

    def test_espera_paquetes_tambien_observa_la_ventana_de_rechazo(self):
        at = self.modem(respuestas={"AT+CEREG?": ["+CEREG: 0,3", "+CEREG: 0,2", "+CEREG: 0,5"]})
        self.assertEqual(esperar_paquetes(at, "lte", 11), "lte")
        self.assertEqual(self.reloj.ahora, 10)

    def test_attach_cid_e_ip_tardios_comparten_una_ventana(self):
        at = self.modem(respuestas={
            "AT+CGATT?": ["+CGATT: 0", "+CGATT: 1"],
            "AT+CGACT?": ["+CGACT: 1,0", "+CGACT: 1,1"],
            "AT+CGPADDR=1": ["+CGPADDR: 1", "+CGPADDR: 1,10.2.3.4"],
        })
        self.assertIn("LTE (4G)", self.ejecutar(at))
        self.assertEqual(self.reloj.ahora, 15)
        self.assertEqual(at.puerto.enviadas.count("AT+HTTPACTION=0"), 1)
        self.assertNotIn("AT+CGACT=1,1", at.puerto.enviadas)
        datos = next(c for c in at.emitir.call_args_list if c.args[0] == "DATOS")
        self.assertEqual(datos.kwargs["ipv4_cid1"], "10.2.3.4")

    def test_registro_y_attach_no_reciben_ventanas_separadas(self):
        at = self.modem(respuestas={
            "AT+CEREG?": ["+CEREG: 0,2", "+CEREG: 0,5"],
            "AT+CGATT?": ["+CGATT: 0"],
        })
        with self.assertRaisesRegex(FalloPrueba, "6 s.*attach"):
            self.ejecutar(at, espera=6)
        self.assertEqual(self.reloj.ahora, 6)
        self.assertEqual(at.puerto.enviadas.count("AT+CGATT?"), 1)
        self.sin_trafico(at)

    def test_cada_consulta_respeta_el_plazo_restante(self):
        at = self.modem(respuestas={"AT+CGATT?": ["+CGATT: 0"]})
        original = at.orden
        presupuestos = []

        def orden(comando, *args, **kwargs):
            presupuestos.append((comando, self.reloj.ahora, kwargs.get("segundos", 10)))
            resultado = original(comando, *args, **kwargs)
            self.reloj.sleep(1)
            return resultado

        at.orden = orden
        with self.assertRaisesRegex(FalloPrueba, "ventana"):
            preparar_datos(at, "lte", 12)
        self.assertEqual(self.reloj.ahora, 12)
        for comando, inicio, segundos in presupuestos:
            with self.subTest(comando=comando, inicio=inicio):
                self.assertGreater(segundos, 0)
                self.assertLessEqual(segundos, 12 - inicio)
        self.sin_trafico(at)

    def test_lte_exclusivo_no_transmite_sobre_gsm(self):
        at = self.modem("GSM")
        with self.assertRaisesRegex(FalloPrueba, "selección lte"):
            self.ejecutar(at, espera=6)
        self.assertEqual(self.reloj.ahora, 6)
        self.assertNotIn("AT+CGATT?", at.puerto.enviadas)
        self.sin_trafico(at)

    def test_cpsi_sin_servicio_valido_puede_evolucionar_a_lte(self):
        at = self.modem(respuestas={
            "AT+CPSI?": ["+CPSI: NO SERVICE,Online", "+CPSI: LTE,Online,001-01"],
        })
        self.assertIn("LTE (4G)", self.ejecutar(at, espera=6))
        self.assertEqual(self.reloj.ahora, 5)

    def test_sin_servicio_consulta_rechazo_del_dominio_solicitado(self):
        for seleccion, dominio in [("lte", "CEREG"), ("gsm", "CGREG")]:
            with self.subTest(seleccion=seleccion):
                at = self.modem(respuestas={
                    "AT+CPSI?": ["+CPSI: NO SERVICE,Online"],
                    "AT+COPS?": ["+COPS: 0"],
                    f"AT+{dominio}?": [f"+{dominio}: 0,3"],
                })
                inicio = self.reloj.ahora
                with self.assertRaisesRegex(FalloPrueba, f"{dominio}=3"):
                    preparar_datos(at, seleccion, 6)
                self.assertEqual(self.reloj.ahora - inicio, 6)
                registros = [c for c in at.emitir.call_args_list if c.args[0] == "REGISTRO"]
                self.assertEqual([c.kwargs["dominio"] for c in registros], [dominio, dominio])
                self.assertTrue(all("rechazó" in c.args[1] for c in registros))
                at.emitir.assert_any_call("RX", f"+{dominio}: 0,3")
                self.assertNotIn("AT+CGATT?", at.puerto.enviadas)
                self.assertFalse(any(c.startswith(("AT+CEREG=", "AT+CGREG=", "AT+CNMP=", "AT+CFUN=", "AT+CGDCONT="))
                                     for c in at.puerto.enviadas))
                self.sin_trafico(at)

    def test_sin_tecnologia_auto_y_actual_observan_ambos_dominios(self):
        for seleccion in ("auto", "actual"):
            with self.subTest(seleccion=seleccion):
                at = self.modem(respuestas={
                    "AT+CPSI?": ["+CPSI: NO SERVICE,Online"],
                    "AT+CEREG?": ["+CEREG: 0,3"],
                    "AT+CGREG?": ["+CGREG: 0,0"],
                })
                with self.assertRaisesRegex(FalloPrueba, "CEREG=3, CGREG=0"):
                    preparar_datos(at, seleccion, 1)
                self.assertEqual(at.puerto.enviadas.count("AT+CEREG?"), 1)
                self.assertEqual(at.puerto.enviadas.count("AT+CGREG?"), 1)
                self.assertNotIn("AT+CGATT?", at.puerto.enviadas)
                self.sin_trafico(at)

    def test_radio_pendiente_con_tecnologia_observada_consulta_su_dominio(self):
        casos = [("actual", "GSM", "Offline", "+COPS: 0", "CGREG"),
                 ("auto", "LTE", "Online", "+COPS: 0", "CEREG"),
                 ("auto", "LTE", "Online", '+COPS: 0,2,"00101",3', "CEREG")]
        for seleccion, rat, modo, operador, dominio in casos:
            with self.subTest(seleccion=seleccion, rat=rat, modo=modo, operador=operador):
                at = self.modem(respuestas={
                    "AT+CPSI?": [f"+CPSI: {rat},{modo}"],
                    "AT+COPS?": [operador],
                    f"AT+{dominio}?": [f"+{dominio}: 0,3"],
                })
                with self.assertRaisesRegex(FalloPrueba, f"{dominio}=3"):
                    preparar_datos(at, seleccion, 1)
                consultas = [c for c in at.puerto.enviadas if c in ("AT+CEREG?", "AT+CGREG?")]
                self.assertEqual(consultas, [f"AT+{dominio}?"])
                self.sin_trafico(at)

    def test_registro_positivo_con_sin_servicio_no_habilita_datos(self):
        for estado in (1, 5):
            with self.subTest(estado=estado):
                at = self.modem(respuestas={
                    "AT+CPSI?": ["+CPSI: NO SERVICE,Online"],
                    "AT+CEREG?": [f"+CEREG: 0,{estado}"],
                })
                with self.assertRaisesRegex(FalloPrueba, f"CEREG={estado}"):
                    self.ejecutar(at, espera=1)
                self.assertNotIn("AT+CGATT?", at.puerto.enviadas)
                self.sin_trafico(at)

    def test_diagnostico_sin_servicio_no_extiende_deadline_para_segundo_dominio(self):
        at = self.modem(respuestas={"AT+CPSI?": ["+CPSI: NO SERVICE,Online"]})
        original = at.orden
        presupuestos = []

        def orden(comando, *args, **kwargs):
            presupuestos.append((comando, self.reloj.ahora, kwargs.get("segundos", 10)))
            resultado = original(comando, *args, **kwargs)
            self.reloj.sleep(1)
            return resultado

        at.orden = orden
        with self.assertRaisesRegex(FalloPrueba, "ventana"):
            preparar_datos(at, "actual", 4)
        self.assertEqual(self.reloj.ahora, 4)
        self.assertEqual(presupuestos[-1], ("AT+CEREG?", 3, 1))
        self.assertNotIn("AT+CGREG?", at.puerto.enviadas)
        self.sin_trafico(at)

    def test_error_de_consulta_sin_servicio_detiene_la_sesion(self):
        for dominio, respuesta in [("CEREG", "ERROR"), ("CGREG", "ERROR"),
                                    ("CEREG", "+CEREG: 0,malformado")]:
            with self.subTest(dominio=dominio, respuesta=respuesta):
                at = self.modem(respuestas={
                    "AT+CPSI?": ["+CPSI: NO SERVICE,Online"],
                    f"AT+{dominio}?": [respuesta],
                })
                with self.assertRaises(FalloPrueba):
                    preparar_datos(at, "actual", 6)
                self.assertEqual(at.puerto.enviadas.count(f"AT+{dominio}?"), 1)
                self.assertFalse(at.disponible)
                self.sin_trafico(at)
        self.assertEqual(self.reloj.ahora, 0)

    def test_flujo_compatible_no_duplica_consultas_de_registro(self):
        at = self.modem()
        self.assertIn("LTE (4G)", self.ejecutar(at))
        # Una al preparar, otra tras el contexto y la última después del GET.
        self.assertEqual(at.puerto.enviadas.count("AT+CEREG?"), 3)
        self.assertNotIn("AT+CGREG?", at.puerto.enviadas)
        self.assertEqual(at.puerto.enviadas.count("AT+HTTPACTION=0"), 1)
        self.assertEqual(self.reloj.ahora, 0)

    def test_registro_perdido_durante_contexto_no_usa_lectura_anterior(self):
        at = self.modem(respuestas={"AT+CEREG?": ["+CEREG: 0,1", "+CEREG: 0,3"]})
        with self.assertRaisesRegex(FalloPrueba, "CEREG=3"):
            self.ejecutar(at, espera=6)
        self.assertEqual(self.reloj.ahora, 6)
        self.sin_trafico(at)

    def test_cambio_rat_durante_contexto_impide_trafico_lte(self):
        at = self.modem(respuestas={
            "AT+CPSI?": ["+CPSI: LTE,Online,001-01", "+CPSI: GSM,Online,001-01"],
        })
        with self.assertRaisesRegex(FalloPrueba, "selección lte"):
            self.ejecutar(at, espera=6)
        self.sin_trafico(at)

    def test_gsm_activa_una_vez_aunque_cid_e_ip_tarden(self):
        at = self.modem("GSM", activo=False, respuestas={
            "AT+CGATT?": ["+CGATT: 0", "+CGATT: 1"],
            "AT+CGACT?": ["+CGACT: 1,0", "+CGACT: 1,0", "+CGACT: 1,1"],
            "AT+CGPADDR=1": ["+CGPADDR: 1,0.0.0.0", "+CGPADDR: 1,10.2.3.4"],
        })
        self.assertIn("GPRS/EDGE (2G)", self.ejecutar(at, red="gsm", espera=21))
        ordenes = at.puerto.enviadas
        self.assertEqual(self.reloj.ahora, 20)
        self.assertEqual(ordenes.count("AT+CGACT=1,1"), 1)
        activar = ordenes.index("AT+CGACT=1,1")
        self.assertEqual(ordenes[activar - 1], "AT+CNMP?")
        self.assertEqual(ordenes[:activar].count("AT+CGATT?"), 2)
        self.assertEqual(ordenes[-2:], ["AT+CNMP=2", "AT+CNMP?"])

    def test_error_y_respuesta_malformada_no_se_reintentan(self):
        for comando, respuesta in [("AT+CPSI?", "+CPSI: LTE,"),
                                    ("AT+CPSI?", "+CPSI: LTE,Banana,001-01"),
                                    ("AT+CPSI?", "+CPSI: Banana,Online,001-01"),
                                    ("AT+COPS?", '+COPS: 0,2,"00101",invalido'),
                                    ("AT+CEREG?", "+CEREG: 0,invalido"),
                                    ("AT+CGATT?", "ERROR"),
                                    ("AT+CGACT?", ""),
                                    ("AT+CGACT?", "+CGACT: 1,2"),
                                    ("AT+CGACT?", "+CGACT: 1,1\r\n+CGACT: 1,0"),
                                    ("AT+CGACT?", "+CGACT: 1,1\r\n+CGACT: 2,2"),
                                    ("AT+CGPADDR=1", "+CGPADDR: 2,10.2.3.4"),
                                    ("AT+CGPADDR=1", "+CGPADDR: 1,basura")]:
            with self.subTest(comando=comando):
                at = self.modem(respuestas={comando: [respuesta]})
                with self.assertRaises(FalloPrueba):
                    self.ejecutar(at)
                self.assertEqual(at.puerto.enviadas.count(comando), 1)
                self.assertFalse(at.disponible)
                self.sin_trafico(at)
        self.assertEqual(self.reloj.ahora, 0)

    def test_activacion_manual_exige_confirmar_modo_13(self):
        at = self.modem("GSM", activo=False)
        with self.assertRaisesRegex(FalloPrueba, "GSM exclusivo"):
            preparar_datos(at, "gsm", 6)
        self.assertEqual(at.puerto.enviadas[-1], "AT+CNMP?")
        self.assertNotIn("AT+CGACT=1,1", at.puerto.enviadas)
        self.assertEqual(self.reloj.ahora, 0)
        self.sin_trafico(at)

    def test_fallo_http_no_repite_trafico(self):
        at = self.modem(respuestas={"AT+HTTPACTION=0": ["ERROR"]})
        with self.assertRaisesRegex(FalloPrueba, "ERROR"):
            self.ejecutar(at)
        self.assertEqual(at.puerto.enviadas.count("AT+HTTPACTION=0"), 1)
        self.assertEqual(self.reloj.ahora, 0)

    def test_timeout_contexto_o_diagnostico_no_se_reintenta(self):
        for consulta, respuestas in [("CGATT", {}), ("CEREG", {"AT+CPSI?": ["+CPSI: NO SERVICE,Online"]})]:
            with self.subTest(consulta=consulta):
                at = self.modem(respuestas=respuestas)
                responder = at.puerto.responder
                at.puerto.responder = lambda orden: "" if orden == f"AT+{consulta}?" else responder(orden)
                leer = at.puerto.read

                def leer_con_reloj(cantidad):
                    if not at.puerto.buffer:
                        self.reloj.sleep(1)
                    return leer(cantidad)

                at.puerto.read = leer_con_reloj
                inicio = self.reloj.ahora
                with self.assertRaisesRegex(FalloPrueba, f"{consulta}.*agotó 6 s"):
                    self.ejecutar(at, espera=6)
                self.assertEqual(self.reloj.ahora - inicio, 6)
                self.assertEqual(at.puerto.enviadas.count(f"AT+{consulta}?"), 1)
                self.assertFalse(at.disponible)
                self.sin_trafico(at)

    def test_rechazo_o_perdida_despues_del_trafico_falla_inmediatamente(self):
        for estado in (0, 3):
            with self.subTest(estado=estado):
                at = self.modem(respuestas={"AT+CEREG?": ["+CEREG: 0,1", "+CEREG: 0,1", f"+CEREG: 0,{estado}"]})
                with self.assertRaises(FalloPrueba):
                    self.ejecutar(at)
                self.assertEqual(at.puerto.enviadas.count("AT+HTTPACTION=0"), 1)
                self.assertEqual(at.puerto.enviadas.count("AT+CEREG?"), 3)
                self.assertFalse(any(c.args[0] == "DATOS" for c in at.emitir.call_args_list))
        self.assertEqual(self.reloj.ahora, 0)


if __name__ == "__main__":
    unittest.main()
