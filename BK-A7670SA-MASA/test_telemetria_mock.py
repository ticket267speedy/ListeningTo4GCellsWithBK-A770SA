"""Validaciones que evitan datos ambiguos o SMS divididos en la prueba."""

import unittest

from telemetria_mock import TelemetriaMock


class PruebasTelemetriaMock(unittest.TestCase):
    def test_muestra_identificada_y_un_solo_sms(self):
        mensaje = TelemetriaMock().a_sms()
        self.assertEqual(
            mensaje,
            "OHM MOCK seq=1 rpm=3200 tempC=78.5 batV=12.4 velKmh=42.0",
        )
        self.assertRegex(mensaje, r"\A[A-Za-z0-9 =.\-]+\Z")
        self.assertLessEqual(len(mensaje), 160)

    def test_valores_invalidos_no_se_publican_como_telemetria(self):
        casos = (
            {"temperatura_c": float("nan")},
            {"bateria_v": float("inf")},
            {"velocidad_kmh": -1},
            {"bateria_v": -1},
            {"secuencia": 0},
            {"secuencia": True},
            {"rpm": 1.5},
            {"rpm": -1},
        )
        for datos in casos:
            with self.subTest(datos=datos), self.assertRaises(ValueError):
                TelemetriaMock(**datos).a_sms()

    def test_muestra_demasiado_larga_no_se_divide(self):
        with self.assertRaisesRegex(ValueError, "160"):
            TelemetriaMock(secuencia=10**160).a_sms()


if __name__ == "__main__":
    unittest.main()
