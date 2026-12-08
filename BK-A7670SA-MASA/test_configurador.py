"""Regresiones del protocolo con un puerto en memoria. No usa la radio del portátil."""

import contextlib
import io
import ipaddress
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import configurador
from evidencia import proteger
import modem_brco
from terminal_at import FalloPrueba, TerminalAT


class PuertoSimulado:
    """La respuesta aparece al escribir la orden y puede llegar fragmentada."""
    def __init__(self, responder):
        self.responder = responder
        self.buffer = bytearray()
        self.enviadas = []
        self.cerrado = True

    def __enter__(self):
        self.cerrado = False
        return self

    def __exit__(self, *args):
        self.cerrado = True

    @property
    def in_waiting(self):
        return min(7, len(self.buffer))

    def read(self, n):
        parte = bytes(self.buffer[:n])
        del self.buffer[:n]
        return parte

    def write(self, datos):
        orden = datos.decode().strip()
        self.enviadas.append(orden)
        self.buffer.extend(self.responder(orden).encode())
        return len(datos)


def terminal(responder):
    return TerminalAT(PuertoSimulado(responder), lambda *args, **kw: None)


class PruebasAT(unittest.TestCase):
    def test_lineas_fragmentadas_eco_y_urc(self):
        at = terminal(lambda _: 'AT+CEREG?\r\r\n+CEREG: 2,"1234","abcdef",7\r\n+CEREG: 0,5\r\nOK\r\n')
        self.assertEqual(modem_brco.registro(at), 5)

    def test_ok_dentro_de_dato_no_es_terminal(self):
        at = terminal(lambda _: '\r\n+COPS: 0,0,"OK Mobile",7\r\nERROR\r\n')
        with self.assertRaisesRegex(FalloPrueba, "ERROR"):
            at.orden("AT+COPS?", r"\+COPS:.*")

    def test_error_bloquea_orden_posterior(self):
        for error in ("ERROR", "+CME ERROR: 30", "+CMS ERROR: 302", "NO CARRIER"):
            with self.subTest(error=error):
                at = terminal(lambda _: error + "\r\n")
                with self.assertRaises(FalloPrueba):
                    at.orden("AT+CGATT=1")
                with self.assertRaises(FalloPrueba):
                    at.orden("AT+CGPADDR=1")
                self.assertEqual(at.puerto.enviadas, ["AT+CGATT=1"])

    def test_timeout_y_ok_tardio_no_pasan_a_la_siguiente_orden(self):
        at = terminal(lambda _: "OK")  # Falta el fin de línea al vencer el plazo.
        with self.assertRaisesRegex(FalloPrueba, "agotó"):
            at.orden("AT", segundos=0.015)
        at.puerto.buffer.extend(b"\r\n")
        with self.assertRaises(FalloPrueba):
            at.orden("AT+CGDCONT?")
        self.assertEqual(at.puerto.enviadas, ["AT"])

    def test_consulta_necesita_dato(self):
        with self.assertRaisesRegex(FalloPrueba, "0 respuestas"):
            modem_brco.registro(terminal(lambda _: "OK\r\n"))

    def test_sms_inesperado_no_se_interpreta_como_respuesta(self):
        at = terminal(lambda _: '+CMT: "remitente"\r\nOK\r\n')
        with self.assertRaisesRegex(FalloPrueba, "mensaje"):
            at.orden("AT")

    def test_ping_requiere_eco_y_estadisticas(self):
        destino = ipaddress.IPv4Address("1.1.1.1")
        bien = 'OK\r\n+CEREG: 5\r\n+CPING: 1,"1.1.1.1",32,58,57\r\n+CPING: 3,1,1,0,58,58,58\r\n'
        modem_brco.ping(terminal(lambda _: bien), destino)
        for mal in (bien.replace("1.1.1.1", "1.0.0.1"), bien.replace("3,1,1,0", "3,1,0,1")):
            with self.assertRaisesRegex(FalloPrueba, "sin un eco"):
                modem_brco.ping(terminal(lambda _: mal), destino)
        at = terminal(lambda _: "OK\r\n")
        with self.assertRaisesRegex(FalloPrueba, "resultado diferido"):
            at.orden("AT+CPING", r"\+CPING:.*", fin_urc=r"\+CPING: 3,.*", segundos=0.015)

    def test_desconexion_de_red_durante_ping_detiene_la_prueba(self):
        at = terminal(lambda _: "OK\r\n+CGEV: NW DETACH\r\n+CPING: 3,1,1,0,58,58,58\r\n")
        at.proteger_sesion_lte = True
        with self.assertRaisesRegex(FalloPrueba, "NW DETACH"):
            modem_brco.ping(at, ipaddress.IPv4Address("1.1.1.1"))
        self.assertFalse(at.disponible)

    def test_get_http_verifica_204_vacio_y_cierra_el_servicio(self):
        casos = [("204,0", None), ("603,0", "error 603"), ("302,0", "HTTP 302"), ("204,5", "5 bytes")]
        for resultado, error in casos:
            with self.subTest(resultado=resultado):
                def responder(orden):
                    return f"OK\r\n+HTTPACTION: 0,{resultado}\r\n" if orden == "AT+HTTPACTION=0" else "OK\r\n"

                at = terminal(responder)
                with patch.object(modem_brco, "identificar"), patch.object(modem_brco, "perfil"), \
                        patch.object(modem_brco, "portador_lte", return_value=(["1", "8"], "10.0.0.1")) as portador:
                    if error:
                        with self.assertRaisesRegex(FalloPrueba, error):
                            modem_brco.probar_http(at)
                    else:
                        self.assertIn("Datos LTE confirmados", modem_brco.probar_http(at))
                    self.assertEqual(portador.call_count, 2)
                    self.assertEqual(at.puerto.enviadas[-1], "AT+HTTPTERM")

    def test_puerto_cerrado_tras_fallo_en_cli(self):
        puerto = PuertoSimulado(lambda _: "ERROR\r\n")
        lista = [dict(puerto="COM99", candidato_at=True)]
        with tempfile.TemporaryDirectory() as carpeta, contextlib.redirect_stdout(io.StringIO()):
            argumentos = ["configurador.py", "--probar", "--bitacoras", carpeta]
            with patch("sys.argv", argumentos), patch.object(configurador, "inventariar", return_value=lista), \
                    patch.object(configurador.serial, "Serial", return_value=puerto), patch.object(configurador, "sincronizar"):
                self.assertEqual(configurador.main(), 2)
            self.assertTrue(puerto.cerrado)
            self.assertEqual(puerto.enviadas, ["AT"])
            self.assertIn('"evento": "CIERRE"', next(Path(carpeta).glob("*.jsonl")).read_text(encoding="utf-8"))

    def test_identificadores_y_credenciales_protegidos(self):
        datos = {"detalle": '+CGAUTH: 1,2,"cuenta","secreto"', "orden": 'AT+CGAUTH=1,1,"clave","usuario" terminó en ERROR',
                 "lineas": ["IMEI: 123456789012345", "PIN=7777"]}
        seguro = str(proteger(datos))
        for secreto in ("cuenta", "secreto", "clave", "usuario", "123456789012345", "7777"):
            self.assertNotIn(secreto, seguro)

    def test_auth_pap_distingue_orden_de_escritura_y_lectura(self):
        def responder(orden):
            if orden == "AT+CGAUTH?":
                return '+CGAUTH: 1,1,"usuario","clave"\r\nOK\r\n'
            return '+CGDCONT: 1,"IP","ejemplo.pe"\r\nOK\r\n'

        _, _, auth = modem_brco.perfil(terminal(responder))
        self.assertEqual(auth.comando(), 'AT+CGAUTH=1,1,"clave","usuario"')
        self.assertNotIn("clave", repr(auth))

    def test_vigilancia_usb_detecta_corte_sin_abrir_puerto(self):
        presente = [dict(puerto="COM6", candidato_at=True)]
        with patch.object(configurador, "puertos", side_effect=[presente, [], presente]), \
                patch.object(configurador.time, "monotonic", side_effect=[0, 0.1, 0.5, 1.0]), \
                patch.object(configurador.time, "sleep"), patch.object(configurador.serial, "Serial") as apertura:
            with self.assertRaisesRegex(FalloPrueba, "faltó o cambió"):
                configurador.vigilar_usb(Mock(), 1, "COM6")
            apertura.assert_not_called()

    def test_ruta_completa_se_actualiza_una_sola_vez(self):
        estado = {"apn": "anterior", "adjunto": 1, "auth": 1, "funcion": 1}

        def responder(orden):
            fijas = {"AT": "", "AT+CGMI": "SIMCOM INCORPORATED", "AT+CGMM": "A7670SA-FASE",
                     "AT+CGMR": "+CGMR: A011B03", "AT+CPIN?": "+CPIN: READY",
                     "AT+CSQ": "+CSQ: 20,99", "AT+CPSI?": "+CPSI: LTE,Online,001-01",
                     "AT+COPS?": '+COPS: 0,0,"Red de prueba",7', "AT+CEREG?": "+CEREG: 0,5",
                     "AT+CGPADDR=1": '+CGPADDR: 1,"10.0.0.8"'}
            if orden in fijas:
                dato = fijas[orden]
            elif orden == "AT+CGATT?":
                dato = f"+CGATT: {estado['adjunto']}"
            elif orden == "AT+CGACT?":
                dato = f"+CGACT: 1,{estado['adjunto']}"
            elif orden == "AT+CGAUTH?":
                dato = f"+CGAUTH: 1,{estado['auth']}"
            elif orden == "AT+CGDCONT?":
                dato = f'+CGDCONT: 1,"IP","{estado["apn"]}"'
            elif orden == "AT+CFUN?":
                dato = f"+CFUN: {estado['funcion']}"
            elif orden == "AT+CFUN=0":
                estado.update(adjunto=0, funcion=0)
                dato = "+CPIN: NOT READY"
            elif orden == "AT+CFUN=1":
                estado.update(adjunto=1, funcion=1)
                return "OK\r\n+CPIN: READY\r\n"
            elif orden == 'AT+CGDCONT=1,"IP","m2m.business"':
                self.assertEqual(estado["adjunto"], 0)
                estado["apn"] = "m2m.business"
                dato = ""
            elif orden == "AT+CGAUTH=1,0":
                estado["auth"] = 0
                dato = ""
            elif orden.startswith("AT+CPING="):
                return 'OK\r\n+CPING: 1,1.1.1.1,32,58,57\r\n+CPING: 3,1,1,0,58,58,58\r\n'
            else:
                self.fail(f"Orden inesperada: {orden}")
            return dato + "\r\nOK\r\n"

        for primera in (True, False):
            at = terminal(responder)
            salida = modem_brco.ejecutar(at, prueba=True, espera=2, destino=ipaddress.IPv4Address("1.1.1.1"))
            self.assertIn("Datos LTE confirmados", salida)
            self.assertEqual(at.puerto.enviadas.count("AT+CFUN=0"), int(primera))
            self.assertEqual(at.puerto.enviadas.count("AT+CFUN=1"), int(primera))
