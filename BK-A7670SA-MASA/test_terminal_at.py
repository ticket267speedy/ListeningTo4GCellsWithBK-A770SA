"""Diagnóstico inicial con bytes y reloj simulados; nunca abre un puerto real."""

import unittest
from unittest.mock import patch

from terminal_at import ErrorAT, ErrorATTransitorio, FalloPrueba, TerminalAT


SIM_OCUPADA = (r"\+CME ERROR:\s*(?:14|SIM busy)",)


class RelojSimulado:
    def __init__(self):
        self.instante = 0.0

    def monotonic(self):
        return self.instante


class PuertoEnMemoria:
    """Entrega un byte por lectura y conserva las escrituras sin normalizarlas."""

    def __init__(self, reloj, respuesta):
        self.reloj = reloj
        self.respuesta = respuesta
        self.buffer = bytearray()
        self.escrituras = []
        self.lecturas = 0

    @property
    def in_waiting(self):
        return min(1, len(self.buffer))

    def write(self, datos):
        self.escrituras.append(datos)
        self.buffer.extend(self.respuesta)
        return len(datos)

    def read(self, cantidad):
        self.lecturas += 1
        self.reloj.instante += 0.25
        datos = bytes(self.buffer[:cantidad])
        del self.buffer[:cantidad]
        return datos


class PruebasDiagnosticoAT(unittest.TestCase):
    def preparar(self, respuesta):
        reloj = RelojSimulado()
        puerto = PuertoEnMemoria(reloj, respuesta)
        at = TerminalAT(puerto, lambda *args, **kwargs: None)
        parche = patch("terminal_at.time.monotonic", reloj.monotonic)
        parche.start()
        self.addCleanup(parche.stop)
        return at, puerto, reloj

    def test_at_inicial_silencioso_conserva_plazo_y_escritura_unica(self):
        at, puerto, reloj = self.preparar(b"")
        with self.assertRaisesRegex(FalloPrueba, "puerto se abrió, pero no se recibieron bytes.*0 bytes"):
            at.orden("AT", segundos=1)
        self.assertEqual(reloj.instante, 1)
        self.assertEqual(puerto.escrituras, [b"AT\r\n"])
        self.assertFalse(at.disponible)

    def test_at_inicial_con_fragmento_sin_terminador(self):
        at, puerto, _ = self.preparar(b"OK")
        with self.assertRaisesRegex(FalloPrueba, "respuesta quedó incompleta.*2 bytes recibidos"):
            at.orden("AT", segundos=1)
        self.assertEqual(at.buffer, b"OK")
        self.assertEqual(puerto.escrituras, [b"AT\r\n"])
        self.assertFalse(at.disponible)

    def test_datos_sin_confirmacion_no_se_confunden_con_silencio(self):
        for respuesta in (b"AT\r\n", b"0\r", b"APP RDY\r\n", b"\r\n"):
            with self.subTest(respuesta=respuesta):
                at, puerto, _ = self.preparar(respuesta)
                with self.assertRaisesRegex(FalloPrueba, "bytes sin una confirmación AT reconocible"):
                    at.orden("AT", segundos=5)
                self.assertEqual(puerto.escrituras, [b"AT\r\n"])
                self.assertFalse(at.disponible)

    def test_ok_fragmentado_acepta_cr_lf_y_crlf(self):
        for respuesta in (b"OK\r", b"OK\n", b"AT\r\r\nOK\r\n"):
            with self.subTest(respuesta=respuesta):
                at, puerto, _ = self.preparar(respuesta)
                self.assertEqual(at.orden("AT", segundos=5), [])
                self.assertTrue(at.disponible)
                self.assertEqual(puerto.escrituras, [b"AT\r\n"])

    def test_ok_tardio_no_habilita_otra_orden_ni_otro_at(self):
        for respuesta, tardio in ((b"", b"OK\r\n"), (b"OK", b"\r\n")):
            with self.subTest(respuesta=respuesta):
                at, puerto, _ = self.preparar(respuesta)
                with self.assertRaises(FalloPrueba):
                    at.orden("AT", segundos=1)
                puerto.buffer.extend(tardio)
                lecturas_antes = puerto.lecturas
                for siguiente in ("AT+CGMI", "AT"):
                    with self.assertRaisesRegex(FalloPrueba, "sesión AT anterior quedó interrumpida"):
                        at.orden(siguiente)
                self.assertEqual(puerto.escrituras, [b"AT\r\n"])
                self.assertEqual(puerto.lecturas, lecturas_antes)
                self.assertFalse(at.disponible)

    def test_timeout_de_otros_comandos_conserva_mensaje(self):
        at, puerto, _ = self.preparar(b"")
        with self.assertRaises(FalloPrueba) as fallo:
            at.orden("AT+CGMI", segundos=1)
        self.assertEqual(str(fallo.exception),
                         "AT+CGMI agotó 1 s esperando el terminal de la orden. Fin de la sesión.")
        self.assertEqual(puerto.escrituras, [b"AT+CGMI\r\n"])

    def test_at_posterior_no_usa_diagnostico_inicial(self):
        at, puerto, _ = self.preparar(b"OK\r\n")
        at.orden("AT", segundos=5)
        puerto.respuesta = b""
        with self.assertRaises(FalloPrueba) as fallo:
            at.orden("AT", segundos=1)
        self.assertEqual(str(fallo.exception),
                         "AT agotó 1 s esperando el terminal de la orden. Fin de la sesión.")
        self.assertEqual(puerto.escrituras, [b"AT\r\n", b"AT\r\n"])

    def test_error_transitorio_requiere_terminal_completo_y_autorizacion(self):
        for respuesta in (b"+CME ERROR: 14\r\n", b"+CME ERROR: SIM busy\r\n", b"+CME ERROR:14\r\n"):
            with self.subTest(respuesta=respuesta):
                at, puerto, _ = self.preparar(respuesta)
                eventos = []
                at.emitir = lambda evento, detalle, **datos: eventos.append((evento, detalle, datos))
                with self.assertRaises(ErrorATTransitorio) as fallo:
                    at.dato("AT+CPIN?", r"\+CPIN:.*", errores_transitorios=SIM_OCUPADA)
                self.assertEqual(fallo.exception.comando, "AT+CPIN?")
                self.assertEqual(fallo.exception.respuesta, respuesta.decode().strip())
                self.assertTrue(at.disponible)
                self.assertEqual(puerto.escrituras, [b"AT+CPIN?\r\n"])
                self.assertEqual(eventos[-1][2], {"transitorio": True, "comando": "AT+CPIN?"})
                puerto.respuesta = b"+CPIN: READY\r\nOK\r\n"
                self.assertEqual(at.dato("AT+CPIN?", r"\+CPIN:.*"), "+CPIN: READY")

    def test_busy_sin_autorizacion_y_otros_errores_siempre_bloquean(self):
        for comando, respuesta, permisos in (
                ("AT+CPIN?", b"+CME ERROR: 14\r\n", ()),
                ("AT+CFUN=1", b"+CME ERROR: SIM busy\r\n", ()),
                ("AT+CMGS=1", b"+CME ERROR: 14\r\n", ()),
                ("AT+CPIN?", b"+CME ERROR: 10\r\n", SIM_OCUPADA),
                ("AT+CPIN?", b"+CME ERROR: 140\r\n", SIM_OCUPADA),
                ("AT+CPIN?", b"+CMS ERROR: 14\r\n", SIM_OCUPADA),
                ("AT+CPIN?", b"ERROR\r\n", SIM_OCUPADA)):
            with self.subTest(comando=comando, respuesta=respuesta, permisos=permisos):
                at, puerto, _ = self.preparar(respuesta)
                with self.assertRaises(ErrorAT) as fallo:
                    at.orden(comando, errores_transitorios=permisos)
                self.assertNotIsInstance(fallo.exception, ErrorATTransitorio)
                self.assertFalse(at.disponible)
                self.assertEqual(fallo.exception.comando, comando)
                with self.assertRaisesRegex(FalloPrueba, "sesión AT anterior"):
                    at.orden("AT+CPIN?", errores_transitorios=SIM_OCUPADA)
                self.assertEqual(len(puerto.escrituras), 1)

    def test_busy_incompleto_o_tardio_no_desbloquea_un_timeout(self):
        for respuesta in (b"", b"+CME ERROR: SIM b", b"+CME ERROR: 14"):
            with self.subTest(respuesta=respuesta):
                at, puerto, _ = self.preparar(respuesta)
                with self.assertRaises(FalloPrueba) as fallo:
                    at.orden("AT+CPIN?", segundos=8, errores_transitorios=SIM_OCUPADA)
                self.assertNotIsInstance(fallo.exception, ErrorATTransitorio)
                self.assertFalse(at.disponible)
                puerto.buffer.extend(b"\r\n+CME ERROR: 14\r\n")
                with self.assertRaisesRegex(FalloPrueba, "sesión AT anterior"):
                    at.orden("AT+CPIN?", errores_transitorios=SIM_OCUPADA)
                self.assertEqual(puerto.escrituras, [b"AT+CPIN?\r\n"])

    def test_error_de_operacion_diferida_no_admite_recuperacion_optativa(self):
        at, puerto, _ = self.preparar(b"OK\r\n+CME ERROR: 14\r\n")
        with self.assertRaises(ErrorAT) as fallo:
            at.orden("AT+CPING", segundos=10, fin_urc=r"\+CPING: 3,.*", errores_transitorios=SIM_OCUPADA)
        self.assertNotIsInstance(fallo.exception, ErrorATTransitorio)
        self.assertFalse(at.disponible)
        self.assertEqual(puerto.escrituras, [b"AT+CPING\r\n"])


if __name__ == "__main__":
    unittest.main()
