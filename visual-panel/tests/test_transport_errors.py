"""Errores de E/S del panel: diagnóstico verificable, privacidad y resultado de tráfico."""

import json
import unittest
from unittest.mock import patch

from serial import SerialException

import test_bridge_results as fixtures

puente = fixtures.puente


class ErroresTransporte(unittest.TestCase):
    setUp = fixtures.ResultadosPuente.setUp

    def test_error_de_apertura_conserva_causa_sin_crear_ensayo(self):
        self.abrir.side_effect = PermissionError(13, "Acceso denegado")
        with self.assertRaises(puente.ConexionRechazada) as fallo:
            puente.prueba_fisica(self.o, self.id)
        detalle = str(fallo.exception)
        self.assertIn("apertura del puerto AT", detalle)
        self.assertIn("PermissionError", detalle)
        self.assertIn("Acceso denegado", detalle)
        self.assertIn("13", detalle)
        self.assertFalse(self.carpeta.exists())

    def test_error_al_sincronizar_identifica_fase_y_cierra_sin_historial(self):
        self.sincronizar.side_effect = SerialException("ClearCommError failed")
        with self.assertRaises(puente.ConexionRechazada) as fallo:
            puente.prueba_fisica(self.o, self.id)
        self.assertIn("sincronización", str(fallo.exception))
        self.assertIn("SerialException", str(fallo.exception))
        self.assertIn("ClearCommError failed", str(fallo.exception))
        self.assertTrue(self.serial.cerrado)
        self.assertFalse(self.carpeta.exists())

    def test_identificacion_sin_respuesta_y_cierre_fallido_preservan_ambas_causas(self):
        with patch.object(puente, "identificar_modem", side_effect=puente.FalloPrueba("AT agotó 10 s; 0 bytes.")), \
                patch.object(fixtures.PuertoMemoria, "__exit__", side_effect=OSError("CloseHandle failed")):
            with self.assertRaises(puente.ConexionRechazada) as fallo:
                puente.prueba_fisica(self.o, self.id)
        self.assertIn("AT agotó 10 s; 0 bytes", str(fallo.exception))
        self.assertIn("CloseHandle failed", str(fallo.exception))
        self.assertFalse(self.carpeta.exists())

    def test_error_de_lectura_conserva_ultima_orden_y_bitacora_real(self):
        def leer(at, _):
            at.emitir("TX", "AT+CSQ")
            raise SerialException("ClearCommError failed (WinError 31)")

        with patch.object(puente, "operar", side_effect=leer):
            resultado = puente.prueba_fisica(self.o, self.id)
        self.assertEqual(resultado["status"], "failed")
        self.assertIn("ejecución del ensayo", resultado["detail"])
        self.assertIn("SerialException", resultado["detail"])
        self.assertIn("WinError 31", resultado["detail"])
        self.assertIn("Última orden enviada: AT+CSQ", resultado["detail"])
        self.assertEqual(puente.historial()["history"][0]["detail"], resultado["detail"])

    def test_fallo_despues_de_solicitar_http_sigue_incierto(self):
        def enviar(at, _):
            at.emitir("TX", "AT+HTTPACTION=0")
            at.emitir("RX", "OK")
            raise SerialException("ReadFile failed (WinError 31)")

        with patch.object(puente, "operar", side_effect=enviar):
            resultado = puente.prueba_fisica(self.o, self.id)
        self.assertEqual(resultado["status"], "uncertain")
        self.assertIn("ReadFile failed", resultado["detail"])
        self.assertIn("pudo salir sin confirmación", resultado["detail"])

    def test_rechazo_http_confirmado_no_se_convierte_en_incierto(self):
        def enviar(at, _):
            at.emitir("TX", "AT+HTTPACTION=0")
            at.emitir("RX", "+HTTPACTION: 0,713,0")
            raise SerialException("ReadFile failed")

        with patch.object(puente, "operar", side_effect=enviar):
            resultado = puente.prueba_fisica(self.o, self.id)
        self.assertEqual(resultado["status"], "failed")
        self.assertIn("ReadFile failed", resultado["detail"])

    def test_sms_incierto_conserva_la_causa_y_no_la_confunde_con_cierre(self):
        self.o = puente.opciones({"servicio": "sms"})
        for causa in (SerialException("ReadFile failed"), KeyboardInterrupt()):
            with self.subTest(causa=type(causa).__name__):
                def enviar(at, _, **_campos):
                    at.emitir("ENVIO_SMS", "Un Ctrl-Z.")
                    raise puente.EnvioIncierto("No se confirmó el envío.") from causa

                with patch.object(puente, "enviar_tanda", side_effect=enviar), \
                        patch.object(fixtures.PuertoMemoria, "__exit__", side_effect=OSError("CloseHandle failed")):
                    resultado = puente.prueba_fisica(self.o, self.id)
                self.assertEqual(resultado["status"], "uncertain")
                esperado = "ReadFile failed" if isinstance(causa, OSError) else "interrumpida por el operador"
                self.assertIn(esperado, resultado["detail"])
                self.assertIn("CloseHandle failed", resultado["detail"])

    def test_doble_fallo_no_sustituye_el_original(self):
        with patch.object(puente, "operar", side_effect=SerialException("ReadFile failed")), \
                patch.object(fixtures.PuertoMemoria, "__exit__", side_effect=OSError("CloseHandle failed")):
            resultado = puente.prueba_fisica(self.o, self.id)
        self.assertEqual(resultado["status"], "failed")
        self.assertLess(resultado["detail"].index("ReadFile failed"), resultado["detail"].index("CloseHandle failed"))
        cierre = next(e for e in puente.historial()["history"][0]["events"] if e["event"] == "CIERRE")
        self.assertIn("No se pudo confirmar", cierre["detail"])

    def test_cierre_fallido_con_sms_aceptado_conserva_aceptacion(self):
        self.o = puente.opciones({"servicio": "sms"})

        def enviar(at, _, **_campos):
            at.emitir("ENVIO_SMS", "Un Ctrl-Z.")
            at.emitir("SMS_ACEPTADO", "SMS aceptado con referencia 9.")
            return "SMS aceptado."

        with patch.object(puente, "enviar_tanda", side_effect=enviar), \
                patch.object(fixtures.PuertoMemoria, "__exit__", side_effect=OSError("CloseHandle failed")):
            resultado = puente.prueba_fisica(self.o, self.id)
        self.assertEqual(resultado["status"], "passed")
        self.assertIn("referencia 9", resultado["detail"])
        self.assertIn("CloseHandle failed", resultado["detail"])

    def test_cancelacion_del_operador_se_distingue_de_fallo_usb(self):
        with patch.object(puente, "operar", side_effect=KeyboardInterrupt()):
            resultado = puente.prueba_fisica(self.o, self.id)
        self.assertEqual(resultado["status"], "failed")
        self.assertIn("interrumpida por el operador", resultado["detail"])
        self.assertNotIn("entrada/salida", resultado["detail"])

    def test_diagnostico_no_publica_destino_credenciales_ni_pin(self):
        self.o.destino_sms = "+51987654321"
        self.o.usuario_apn = "usuario-privado"
        self.o.clave_apn = "clave-privada"
        causa = SerialException("ReadFile failed: +51987654321 usuario-privado clave-privada PIN=1234 AT+CPIN=5678")
        with patch.object(puente, "operar", side_effect=causa):
            resultado = puente.prueba_fisica(self.o, self.id)
        publicado = resultado["detail"] + json.dumps(self.publicar.call_args_list, default=str)
        publicado += next(self.carpeta.glob("*.jsonl")).read_text(encoding="utf-8")
        for secreto in (self.o.destino_sms, self.o.usuario_apn, self.o.clave_apn, "1234", "5678"):
            self.assertNotIn(secreto, publicado)
        self.assertIn("ReadFile failed", publicado)

    def test_privacidad_tambien_antes_de_admision(self):
        self.o.destino_sms = "+51987654321"
        self.abrir.side_effect = SerialException("Open failed +51987654321 PIN=1234")
        with self.assertRaises(puente.ConexionRechazada) as fallo:
            puente.prueba_fisica(self.o, self.id)
        self.assertNotIn(self.o.destino_sms, str(fallo.exception))
        self.assertNotIn("1234", str(fallo.exception))
        self.assertFalse(self.carpeta.exists())
