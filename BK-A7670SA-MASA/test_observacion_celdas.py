"""Respuestas de manual y fallos de transporte; no usa USB ni redes celulares."""

import unittest

from observacion_celdas import interpretar_cnetci, interpretar_cops, interpretar_cpsi, observar_celdas
from terminal_at import FalloPrueba, TerminalAT


LTE = "+CPSI: LTE,Online,716-06,0x230A,175499523,318,EUTRAN-BAND3,1650,5,0,21,67,255,19"
VECINA = "+CNETCINONINFO: 0,MCC-MNC: 716-06,TAC: 8970,cellid: 60789825,rsrp: 25,rsrq: 22,pci: 180,earfcn: 38950"


class PuertoRespuestas:
    """Emula bytes fragmentados y exige el orden de las consultas AT esperadas."""

    def __init__(self, guion):
        self.guion = list(guion)
        self.buffer = bytearray()
        self.enviadas = []

    @property
    def in_waiting(self):
        return min(len(self.buffer), 7)

    def write(self, datos):
        comando = datos.decode().strip()
        esperado, respuesta = self.guion.pop(0)
        if comando != esperado:
            raise AssertionError(f"Se esperaba {esperado}, llegó {comando}")
        self.enviadas.append(comando)
        self.buffer.extend((respuesta + "\r\n").encode())
        return len(datos)

    def read(self, cantidad):
        resultado = self.buffer[:cantidad]
        del self.buffer[:cantidad]
        return bytes(resultado)


def ejecutar(respuesta_cnetci, *, respuesta_cpsi=LTE):
    puerto = PuertoRespuestas([
        ("AT+CPSI?", respuesta_cpsi + "\r\nOK"),
        ("AT+COPS?", '+COPS: 0,0,"Operador informado",7\r\nOK'),
        ("AT+CNETCI?", respuesta_cnetci),
    ])
    terminal = TerminalAT(puerto, lambda *_: None)
    return observar_celdas(terminal), terminal, puerto


class ObservacionCeldasTest(unittest.TestCase):
    def test_lte_normaliza_tac_hex_sin_confundir_tai_con_eci(self):
        fila = interpretar_cpsi(LTE)
        self.assertEqual(fila["tac"], 8970)
        self.assertEqual(fila["tai"], "716-06:8970")
        self.assertEqual(fila["eci"], 175499523)
        self.assertEqual(fila["pci"], 318)
        self.assertEqual(fila["rsrp"], "67 (CPSI)")

    def test_tai_preserva_mnc_de_tres_digitos_y_cero_tac(self):
        fila = interpretar_cpsi(LTE.replace("716-06,0x230A", "310-001,0x0000"))
        self.assertEqual(fila["tai"], "310-001:0")

    def test_vecina_incompleta_no_inventa_identidad_ni_potencia(self):
        fila = interpretar_cnetci([VECINA.replace("716-06", "000-00").replace("60789825", "-1")
                                 .replace("rsrp: 25", "rsrp: 255")])[0]
        for clave in ("plmn", "tai", "eci", "operator", "rsrp"):
            self.assertIsNone(fila[clave])
        self.assertEqual(fila["pci"], 180)

    def test_identificadores_fuera_de_rango_no_se_presentan_validos(self):
        fila = interpretar_cpsi(LTE.replace("175499523,318", "4294967295,504"))
        self.assertIsNone(fila["eci"])
        self.assertIsNone(fila["pci"])

    def test_cops_numerico_no_se_presenta_como_nombre(self):
        self.assertIsNone(interpretar_cops('+COPS: 0,2,"71606",7'))
        self.assertEqual(interpretar_cops('+COPS: 0,0,"Operador, regional",7'), "Operador, regional")

    def test_gsm_no_reutiliza_columnas_de_lte(self):
        resultado, _, puerto = ejecutar("ERROR", respuesta_cpsi="+CPSI: GSM,Online,716-06,0x01F2,12345,127,-80,0,0")
        fila = resultado["cells"][0]
        self.assertEqual(fila["lac"], 498)
        self.assertEqual(fila["cellId"], 12345)
        self.assertTrue(all(fila[c] is None for c in ("tac", "tai", "eci", "pci", "earfcn")))
        self.assertEqual(puerto.enviadas, ["AT+CPSI?", "AT+COPS?"])

    def test_lectura_fragmentada_conserva_actual_y_vecina_sin_atribuir_nombre(self):
        resultado, _, puerto = ejecutar(VECINA + "\r\n+CNETCI: 1\r\nOK")
        self.assertEqual(len(resultado["cells"]), 2)
        self.assertEqual(resultado["cells"][0]["operator"], "Operador informado")
        self.assertIsNone(resultado["cells"][1]["operator"])
        self.assertEqual(resultado["cells"][1]["tai"], "716-06:8970")
        self.assertEqual(puerto.enviadas, ["AT+CPSI?", "AT+COPS?", "AT+CNETCI?"])
        self.assertIn("autenticidad no determinada", resultado["detail"])

    def test_comando_vecinas_rechazado_conserva_actual_y_cierra_sesion(self):
        resultado, terminal, _ = ejecutar("ERROR")
        self.assertEqual(len(resultado["cells"]), 1)
        self.assertIn("vecinas no disponibles", resultado["detail"])
        self.assertFalse(terminal.disponible)

    def test_reinicio_no_se_disfraza_de_falta_de_vecinas(self):
        with self.assertRaisesRegex(FalloPrueba, "alimentación"):
            ejecutar("RDY")

    def test_sin_servicio_no_dispara_consultas_adicionales(self):
        resultado, _, puerto = ejecutar("ERROR", respuesta_cpsi="+CPSI: NO SERVICE, Low Power Mode")
        self.assertEqual(resultado["cells"], [])
        self.assertEqual(puerto.enviadas, ["AT+CPSI?"])

    def test_respuesta_lte_truncada_es_fallo(self):
        with self.assertRaises(FalloPrueba):
            interpretar_cpsi("+CPSI: LTE,Online,716-06,0x230A,175499523")

    def test_otra_actual_puede_cambiar_entre_consultas(self):
        respuesta = VECINA.replace("CNETCINONINFO: 0,", "CNETCISRVINFO: ")
        resultado, _, _ = ejecutar(respuesta + "\r\n+CNETCI: 1\r\nOK")
        self.assertEqual(len(resultado["cells"]), 2)
        self.assertEqual(resultado["cells"][1]["role"], "Actual · CNETCI")

    def test_identidad_actual_ausente_no_descarta_mediciones_adicionales(self):
        cpsi = LTE.replace("716-06", "000-00").replace("175499523", "-1")
        respuesta = VECINA.replace("CNETCINONINFO: 0,", "CNETCISRVINFO: ")
        respuesta = respuesta.replace("716-06", "000-00").replace("60789825", "-1")
        resultado, _, _ = ejecutar(respuesta + "\r\n+CNETCI: 1\r\nOK", respuesta_cpsi=cpsi)
        self.assertEqual(len(resultado["cells"]), 1)
        self.assertEqual(resultado["cells"][0]["pci"], 180)
        self.assertIn("CPSI no proporcionó una identidad válida", resultado["detail"])

    def test_patron_real_sin_plmn_no_inventa_celda_cero(self):
        cpsi = "+CPSI: GSM,Online,000-00,0x0,0,0 INVALID BAND,0,0,0-0"
        resultado, _, puerto = ejecutar("ERROR", respuesta_cpsi=cpsi)
        self.assertEqual(resultado["cells"], [])
        self.assertIn("identidad de celda no está disponible", resultado["detail"])
        self.assertEqual(puerto.enviadas, ["AT+CPSI?", "AT+COPS?"])

    def test_cero_con_plmn_valido_puede_identificar_una_celda(self):
        cpsi = "+CPSI: GSM,Online,716-06,0x0,0,130 CELL 850,48,0,41-41"
        resultado, _, _ = ejecutar("ERROR", respuesta_cpsi=cpsi)
        self.assertEqual(resultado["cells"][0]["cellId"], 0)
        self.assertEqual(resultado["cells"][0]["operationMode"], "Online")

    def test_modo_inactivo_no_se_presenta_como_celda_actual(self):
        for modo in ("Offline", "Reset", "Low Power Mode"):
            with self.subTest(modo=modo):
                resultado, _, puerto = ejecutar("ERROR", respuesta_cpsi=LTE.replace("Online", modo))
                self.assertEqual(resultado["cells"], [])
                self.assertIn(modo, resultado["detail"])
                self.assertEqual(puerto.enviadas, ["AT+CPSI?"])

    def test_medidas_cnetci_invalidas_y_sentinela_numerico(self):
        for codigo in ("-1", "0255", "999", "98"):
            with self.subTest(codigo=codigo):
                fila = interpretar_cnetci([VECINA.replace("rsrp: 25", "rsrp: " + codigo)])[0]
                self.assertIsNone(fila["rsrp"])
        fila = interpretar_cnetci([VECINA.replace("rsrq: 22", "rsrq: 35")])[0]
        self.assertIsNone(fila["rsrq"])

    def test_cell_id_gsm_no_excede_sus_16_bits(self):
        fila = interpretar_cpsi("+CPSI: GSM,Online,716-06,0x01F2,65536,127,-80,0,0")
        self.assertIsNone(fila["cellId"])


if __name__ == "__main__":
    unittest.main()
