"""Diagnóstico inicial con bytes y reloj simulados; nunca abre un puerto real."""

import unittest
from unittest.mock import patch

from terminal_at import FalloPrueba, TerminalAT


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


if __name__ == "__main__":
    unittest.main()
