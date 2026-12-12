"""Admisión USB, bitácoras de ensayos iniciados y recuperación de resultados en disco."""

from contextlib import ExitStack, redirect_stdout
import io
import json
from pathlib import Path
import sys
import threading
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "BK-A7670SA-MASA"))
import panel_bridge as puente
from terminal_at import FalloPrueba


class PuertoMemoria:
    def __init__(self, modelo="A7670SA-MASA"):
        self.modelo = modelo
        self.pendiente = bytearray()
        self.ordenes = []
        self.cerrado = False

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.cerrado = True

    @property
    def in_waiting(self):
        return len(self.pendiente)

    def read(self, cantidad):
        datos = self.pendiente[:cantidad]
        del self.pendiente[:cantidad]
        return bytes(datos)

    def write(self, datos):
        orden = datos.decode().strip()
        self.ordenes.append(orden)
        valores = {"AT": "", "AT+CGMI": "SIMCOM", "AT+CGMM": self.modelo, "AT+CGMR": "F101",
                   "AT+CFUN?": "+CFUN: 1", "AT+CPIN?": "+CPIN: SIM PIN"}
        self.pendiente.extend((valores[orden] + "\r\nOK\r\n").encode())
        return len(datos)


class ResultadosPuente(unittest.TestCase):
    def setUp(self):
        pila = ExitStack()
        self.addCleanup(pila.close)
        self.carpeta = Path(pila.enter_context(TemporaryDirectory())) / "panel"
        pila.enter_context(patch.object(puente, "carpeta_panel", return_value=self.carpeta))
        self.publicar = pila.enter_context(patch.object(puente, "publicar"))
        pila.enter_context(redirect_stdout(io.StringIO()))
        self.id = str(uuid4())
        self.o = puente.opciones({"servicio": "ping"})
        self.serial = PuertoMemoria()
        self.abrir = Mock(return_value=self.serial)
        self.seleccionar = Mock(return_value="COM_TEST")
        self.sincronizar = Mock()
        configurador = SimpleNamespace(puerto_at=self.abrir, seleccionar=self.seleccionar, sincronizar=self.sincronizar)
        pila.enter_context(patch.dict(sys.modules, {"configurador": configurador,
                          "inventario_usb": SimpleNamespace(puertos=lambda: [])}))

    def registrar(self, eventos, codigo=2):
        opciones = puente.opciones({"servicio": "sms"}) if any(e == "ENVIO_SMS" for e, _ in eventos) else self.o
        with puente.RegistroPanel(self.carpeta, self.id, opciones) as log:
            log.emitir("APERTURA", "Placa identificada.", id_ensayo=self.id, servicio=opciones.servicio, red="actual")
            for evento, detalle in eventos:
                log.emitir(evento, detalle)
            return log.terminar(codigo, "Fin del controlador.")

    def test_ausencia_no_crea_historial_ni_carpeta(self):
        self.seleccionar.side_effect = FalloPrueba("Falta el puerto AT.")
        with self.assertRaises(puente.ConexionRechazada):
            puente.prueba_fisica(self.o, self.id)
        self.abrir.assert_not_called()
        self.assertEqual(puente.historial(), {"history": []})
        self.assertFalse(self.carpeta.exists())

    def test_baudios_fuera_de_lista_se_rechazan_antes_del_usb(self):
        with self.assertRaisesRegex(ValueError, "velocidad del puerto"):
            puente.atender({"action": "run", "id": self.id, "options": {"servicio": "ping", "baudios": 115201}})
        self.seleccionar.assert_not_called()
        self.abrir.assert_not_called()
        self.assertFalse(self.carpeta.exists())

    def test_defaults_respeta_baudios_configurados_y_explica_config_invalida(self):
        with patch.object(puente.config, "BAUDIOS", 38400):
            self.assertEqual(puente.atender({"action": "defaults"})["options"]["baudios"], 38400)
        with patch.object(puente.config, "BAUDIOS", 115201), self.assertRaisesRegex(ValueError, "config.py"):
            puente.atender({"action": "defaults"})

    def test_fallo_al_abrir_o_sincronizar_no_genera_bitacora(self):
        for operacion in (self.abrir, self.sincronizar):
            with self.subTest(operacion=operacion):
                operacion.side_effect = OSError("USB")
                with self.assertRaises(puente.ConexionRechazada):
                    puente.prueba_fisica(self.o, self.id)
                self.assertFalse(self.carpeta.exists())
                operacion.side_effect = None

    def test_equipo_que_no_es_a7670_se_cierra_sin_archivo(self):
        self.serial.modelo = "OTRO_MODELO"
        with self.assertRaises(puente.ConexionRechazada):
            puente.prueba_fisica(self.o, self.id)
        self.assertTrue(self.serial.cerrado)
        self.assertFalse(self.carpeta.exists())
        self.assertEqual(self.serial.ordenes, ["AT", "AT+CGMI", "AT+CGMM"])

    def test_sim_bloqueada_tras_identificar_si_deja_evidencia(self):
        resultado = puente.prueba_fisica(self.o, self.id)
        self.assertTrue(self.serial.cerrado)
        self.assertEqual(resultado["status"], "failed")
        self.assertIn("SIM PIN", resultado["detail"])
        self.abrir.assert_called_once_with("COM_TEST", self.o.baudios)
        filas = puente.historial()["history"]
        self.assertEqual(len(filas), 1)
        self.assertEqual((filas[0]["id"], filas[0]["status"]), (self.id, "failed"))
        self.assertEqual(filas[0]["events"][0]["event"], "APERTURA")
        self.assertEqual(filas[0]["events"][-1]["event"], "RESULTADO")
        self.assertTrue(any(e["detail"] == "A7670SA-MASA" for e in filas[0]["events"]))

    def test_corte_despues_de_admitir_se_conserva_en_disco(self):
        with patch.object(puente, "operar", side_effect=OSError("USB desconectado")):
            resultado = puente.prueba_fisica(self.o, self.id)
        self.assertEqual(resultado["status"], "failed")
        self.assertEqual(puente.historial()["history"][0]["detail"], resultado["detail"])
        self.assertTrue(self.serial.cerrado)

    def test_consulta_de_celdas_conserva_datos_al_reabrir_historial(self):
        muestra = [{"role": "servidora", "plmn": "00101", "pci": 37, "technology": "LTE", "eci": None}]
        detener = threading.Event()

        def fotografiar(at):
            if observar.call_count == 2:
                detener.set()
            return {"detail": "Una celda observada.", "cells": muestra}

        observar = Mock(side_effect=fotografiar)
        with patch.dict(sys.modules, {"observacion_celdas": SimpleNamespace(observar_celdas=observar)}), \
                patch.object(puente, "PAUSA_OBSERVACION", 0), patch.object(puente, "operar") as trafico:
            resultado = puente.prueba_fisica(puente.opciones({"servicio": "celdas"}), self.id, detener=detener)
        trafico.assert_not_called()
        self.assertEqual(observar.call_count, 2)
        self.abrir.assert_called_once()
        self.assertEqual(resultado["cells"], muestra)
        filas = puente.historial()["history"]
        self.assertEqual(len(filas), 1)
        self.assertEqual(filas[0]["cells"], muestra)
        self.assertEqual(filas[0]["observationCount"], 2)
        self.assertEqual(filas[0]["observations"][-1]["time"], filas[0]["observedAt"])
        self.assertEqual(len(filas[0]["observations"]), 2)
        self.assertTrue(self.serial.cerrado)

    def test_parada_antes_del_puerto_no_crea_archivos(self):
        detener = threading.Event()
        detener.set()
        with self.assertRaisesRegex(puente.ConexionRechazada, "antes de abrir"):
            puente.prueba_fisica(puente.opciones({"servicio": "celdas"}), self.id, detener=detener)
        self.abrir.assert_not_called()
        self.assertFalse(self.carpeta.exists())

    def test_detalle_distingue_error_sim_transitorio_registrado(self):
        with puente.RegistroPanel(self.carpeta, self.id, self.o) as log:
            log.emitir("APERTURA", "Placa identificada.", id_ensayo=self.id,
                       servicio="http", red="lte")
            log.emitir("TX", "AT+CPIN?")
            log.emitir("RX", "+CME ERROR: SIM busy", transitorio=True)
            log.emitir("ESPERA", "SIM ocupada; se consultará de nuevo.")
            log.terminar(2, "Terminó el plazo de preparación.")
        detalle = puente.atender({"action": "history_detail", "id": self.id})
        self.assertTrue(detalle["events"][2]["transient"])
        self.assertNotIn("transient", detalle["events"][1])

    def test_historial_detallado_conserva_admision_y_todas_las_lecturas(self):
        with puente.RegistroPanel(self.carpeta, self.id, self.o) as log:
            log.emitir("APERTURA", "Placa identificada.", id_ensayo=self.id,
                       servicio="celdas", red="actual")
            log.emitir("TX", "AT+CGMI")
            log.emitir("RX", "SIMCOM INCORPORATED")
            log.emitir("RX", "OK")
            for indice in range(80):
                log.emitir("TX", "AT+CPSI?")
                log.emitir("RX", "+CPSI: NO SERVICE,Online")
                log.emitir("RX", "OK")
                log.emitir("CELDAS", "Sin celda actual.", cells=[],
                           observada=f"2026-12-11T10:{indice // 60:02}:{indice % 60:02}-05:00")
            log.terminar(0, "Observación detenida.")

        detalle = puente.atender({"action": "history_detail", "id": self.id})
        self.assertEqual(len(detalle["observations"]), 80)
        self.assertEqual(detalle["observationCount"], 80)
        self.assertEqual(len(detalle["events"]), 325)
        self.assertEqual(detalle["events"][1]["detail"], "AT+CGMI")
        self.assertEqual(detalle["observations"][0]["time"], "2026-12-11T10:00:00-05:00")

        resumen = puente.historial()["history"][0]
        self.assertEqual(len(resumen["observations"]), 20)
        self.assertEqual(len(resumen["events"]), 250)
        self.assertEqual(resumen["observationCount"], 80)
        pagina = puente.atender({"action": "history_page", "page": 1, "size": 10})
        self.assertNotIn("events", pagina["rows"][0])
        self.assertNotIn("observations", pagina["rows"][0])

    def test_cnetci_no_disponible_conserva_foto_parcial_y_cierra(self):
        def solo_actual(at):
            at.disponible = False
            return {"detail": "El módem rechazó CNETCI.", "cells": [{"role": "Actual"}]}
        observar = Mock(side_effect=solo_actual)
        with patch.dict(sys.modules, {"observacion_celdas": SimpleNamespace(observar_celdas=observar)}):
            resultado = puente.prueba_fisica(puente.opciones({"servicio": "celdas"}), self.id)
        observar.assert_called_once()
        self.assertIn("rechazó CNETCI", resultado["detail"])
        self.assertEqual(puente.historial()["history"][0]["observationCount"], 1)
        self.assertTrue(self.serial.cerrado)

    def test_cierre_del_control_o_comando_correcto_senalan_detencion(self):
        orden = json.dumps({"action": "stop", "id": self.id}).encode() + b"\n"
        for entrada in (io.BytesIO(b""), io.BytesIO(b"otro\n" + orden + b"siguiente\n")):
            detener = threading.Event()
            puente.escuchar_detencion(entrada, self.id, detener)
            self.assertTrue(detener.is_set())
            self.assertIn(entrada.read(), [b"", b"siguiente\n"])

    def test_plazo_normal_termina_despues_de_una_foto_conservada(self):
        observar = Mock(return_value={"detail": "Lectura sin servicio.", "cells": []})
        with patch.dict(sys.modules, {"observacion_celdas": SimpleNamespace(observar_celdas=observar)}), \
                patch.object(puente.time, "monotonic", side_effect=[0, 3, 3]):
            log = Mock()
            detalle, celdas = puente.observar_sesion(Mock(disponible=True), log, threading.Event(), 2)
        self.assertEqual(celdas, [])
        self.assertIn("Límite de observación", detalle)
        observar.assert_called_once()
        log.emitir.assert_called_once()

    def test_la_observacion_exige_conservar_la_red(self):
        with self.assertRaises(puente.ErrorCampo) as error:
            puente.opciones({"servicio": "celdas", "red": "lte"})
        self.assertEqual(error.exception.campo, "red")

    def test_servicio_sin_apn_prescinde_de_clave_local_omitida(self):
        with patch.object(puente.config, "AUTENTICACION", "pap"), patch.object(puente.config, "PERFIL_DATOS", "personalizado"):
            for servicio in ("sms", "celdas"):
                self.assertEqual(puente.opciones({"servicio": servicio}).autenticacion, "ninguna")
            with self.assertRaisesRegex(ValueError, "PAP"):
                puente.opciones({"servicio": "http"})

    def test_datos_sin_respuesta_final_pueden_haber_salido(self):
        for orden in ("AT+HTTPACTION=0", 'AT+CPING="192.0.2.1",1,1,32,1000,10000,64'):
            with self.subTest(orden=orden):
                resultado = self.registrar([("TX", orden), ("RX", "OK")])
                self.assertEqual(resultado["status"], "uncertain")
                self.assertEqual(puente.historial()["history"][0]["status"], "uncertain")

    def test_resultados_negativos_del_modem_son_fallos_confirmados(self):
        for orden, respuesta in (("AT+HTTPACTION=0", "+HTTPACTION: 0,713,0"),
                ('AT+CPING="192.0.2.1",1,1,32,1000,10000,64', "+CPING: 3,1,0,1"),
                ("AT+HTTPACTION=0", "+CME ERROR: 3")):
            with self.subTest(respuesta=respuesta):
                self.assertEqual(self.registrar([("TX", orden), ("RX", respuesta)])["status"], "failed")

    def test_fallo_de_cierre_preserva_aceptacion_y_advertencias(self):
        resultado = self.registrar([("ENVIO_SMS", "Un Ctrl-Z."), ("SMS_ACEPTADO", "SMS aceptado con referencia 7."),
                                    ("RESTAURACION_PENDIENTE", "Revisar el ajuste CMGF.")])
        self.assertEqual(resultado["status"], "passed")
        self.assertIn("referencia 7", resultado["detail"])
        self.assertIn("CMGF", resultado["detail"])

    def test_cierre_fallido_no_oculta_un_sms_incierto(self):
        self.assertEqual(self.registrar([("ENVIO_SMS", "Un Ctrl-Z.")])["status"], "uncertain")

    def test_rechazo_explicito_de_sms_permanece_fallo(self):
        self.assertEqual(self.registrar([("ENVIO_SMS", "Un Ctrl-Z."), ("RX", "+CMS ERROR: 42")])["status"], "failed")

    def test_recupera_bitacora_interrumpida_y_completa_solo_una_vez(self):
        with puente.RegistroPanel(self.carpeta, self.id, self.o) as log:
            log.emitir("APERTURA", "Placa identificada.", id_ensayo=self.id, servicio="ping", red="actual")
            log.emitir("TX", 'AT+CPING="192.0.2.1",1,1,32,1000,10000,64')
        self.assertEqual(puente.historial()["history"][0]["status"], "uncertain")
        for _ in range(2):
            puente.completar_log({"id": self.id, "status": "uncertain", "detail": "Terminó el plazo total."})
        lineas = [json.loads(linea) for linea in log.ruta.read_text(encoding="utf8").splitlines()]
        self.assertEqual([e["evento"] for e in lineas].count("RESULTADO"), 1)
        self.assertEqual(puente.historial()["history"][0]["detail"], "Terminó el plazo total.")
