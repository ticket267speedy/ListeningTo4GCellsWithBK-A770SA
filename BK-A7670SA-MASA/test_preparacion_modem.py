"""Preparación de radio/SIM con reloj y puerto simulados; no usa hardware."""

import unittest
from unittest.mock import patch

import modem_brco
from terminal_at import FalloPrueba, TerminalAT


class RelojSimulado:
    def __init__(self):
        self.instante = 0.0
        self.pausas = []

    def monotonic(self):
        return self.instante

    def sleep(self, segundos):
        self.pausas.append(segundos)
        self.instante += segundos


class PuertoProgramado:
    """Entrega fragmentos programados después de cada escritura exacta."""

    def __init__(self, reloj, responder):
        self.reloj = reloj
        self.responder = responder
        self.escrituras = []
        self.buffer = bytearray()
        self.pendientes = []

    def entregar_pendientes(self):
        while self.pendientes and self.pendientes[0][0] <= self.reloj.instante:
            _, datos = self.pendientes.pop(0)
            self.buffer.extend(datos)

    @property
    def in_waiting(self):
        self.entregar_pendientes()
        return min(7, len(self.buffer))

    def write(self, datos):
        self.escrituras.append(datos)
        orden = datos.removesuffix(b"\r\n").decode("ascii")
        for demora, respuesta in self.responder(orden):
            self.pendientes.append((self.reloj.instante + demora, respuesta.encode("ascii")))
        self.pendientes.sort(key=lambda item: item[0])
        return len(datos)

    def read(self, cantidad):
        self.entregar_pendientes()
        if not self.buffer:
            proximo = self.pendientes[0][0] if self.pendientes else float("inf")
            self.reloj.instante = min(self.reloj.instante + 0.1, proximo)
            self.entregar_pendientes()
        datos = bytes(self.buffer[:cantidad])
        del self.buffer[:cantidad]
        return datos


class PruebasPreparacionModem(unittest.TestCase):
    def preparar(self, responder):
        reloj = RelojSimulado()
        puerto = PuertoProgramado(reloj, responder)
        eventos = []
        at = TerminalAT(puerto, lambda evento, detalle, **datos: eventos.append((evento, detalle, datos)))
        for funcion, reemplazo in (("monotonic", reloj.monotonic), ("sleep", reloj.sleep)):
            parche = patch(f"modem_brco.time.{funcion}", reemplazo)
            parche.start()
            self.addCleanup(parche.stop)
        return at, puerto, reloj, eventos

    @staticmethod
    def respuestas_preparadas(orden):
        respuestas = {"AT+CFUN=1": "OK\r\n", "AT+CFUN?": "+CFUN: 1\r\nOK\r\n",
                      "AT+CPIN?": "+CPIN: READY\r\nOK\r\n"}
        return [(0, respuestas[orden])]

    def test_sin_urc_consulta_radio_y_sim_sin_reenviar_cfun(self):
        at, puerto, reloj, eventos = self.preparar(self.respuestas_preparadas)
        modem_brco.habilitar_radio(at)
        self.assertEqual(puerto.escrituras, [b"AT+CFUN=1\r\n", b"AT+CFUN?\r\n", b"AT+CPIN?\r\n"])
        self.assertTrue(at.disponible)
        self.assertEqual(reloj.pausas, [])
        self.assertEqual([datos["estado"] for evento, _, datos in eventos if evento == "SIM"], ["READY"])

    def test_urc_antes_despues_y_duplicado_del_ok_no_sustituye_consulta(self):
        for respuesta in ("+CPIN: READY\r\nOK\r\n", "OK\r\n+CPIN: READY\r\n",
                          "+CPIN: READY\r\nOK\r\n+CPIN: READY\r\n"):
            with self.subTest(respuesta=respuesta):
                def responder(orden):
                    return [(0, respuesta)] if orden == "AT+CFUN=1" else self.respuestas_preparadas(orden)

                at, puerto, _, eventos = self.preparar(responder)
                modem_brco.habilitar_radio(at)
                self.assertEqual(puerto.escrituras[-1], b"AT+CPIN?\r\n")
                self.assertEqual(puerto.escrituras.count(b"AT+CFUN=1\r\n"), 1)
                self.assertTrue(any(evento == "URC" and detalle == "+CPIN: READY"
                                    for evento, detalle, _ in eventos))

    def test_not_ready_temporario_se_consulta_hasta_ready_sin_ruido_de_esperas(self):
        for transitorio in ("NOT READY", "SIM NOT READY"):
            with self.subTest(transitorio=transitorio):
                estados = iter((transitorio, transitorio, "READY"))

                def responder(orden):
                    if orden == "AT+CPIN?":
                        return [(0, f"+CPIN: {next(estados)}\r\nOK\r\n")]
                    return self.respuestas_preparadas(orden)

                at, puerto, reloj, eventos = self.preparar(responder)
                modem_brco.habilitar_radio(at)
                self.assertEqual(puerto.escrituras.count(b"AT+CPIN?\r\n"), 3)
                self.assertEqual(puerto.escrituras.count(b"AT+CFUN=1\r\n"), 1)
                self.assertEqual(reloj.pausas, [1, 1])
                esperas_sim = [datos for evento, _, datos in eventos if evento == "ESPERA" and "estado" in datos]
                self.assertEqual(len(esperas_sim), 1)

    def test_sim_busy_numerico_y_textual_permiten_esperar_hasta_ready(self):
        for ocupado in ("+CME ERROR: 14", "+CME ERROR: SIM busy"):
            with self.subTest(ocupado=ocupado):
                respuestas = iter((ocupado + "\r\n", ocupado + "\r\n",
                                   "+CPIN: NOT READY\r\nOK\r\n", "+CPIN: READY\r\nOK\r\n"))

                def responder(orden):
                    if orden == "AT+CPIN?":
                        return [(0, next(respuestas))]
                    return self.respuestas_preparadas(orden)

                at, puerto, reloj, eventos = self.preparar(responder)
                modem_brco.habilitar_radio(at)
                self.assertEqual(puerto.escrituras.count(b"AT+CPIN?\r\n"), 4)
                self.assertEqual(puerto.escrituras.count(b"AT+CFUN=1\r\n"), 1)
                self.assertEqual(reloj.pausas, [1, 1, 1])
                estados = [datos["estado"] for evento, _, datos in eventos if evento == "ESPERA" and "estado" in datos]
                self.assertEqual(estados, ["SIM BUSY", "NOT READY"])
                self.assertEqual(sum(datos.get("transitorio", False) for _, _, datos in eventos), 2)
                self.assertTrue(at.disponible)

    def test_sim_busy_persistente_agota_el_plazo_original_sin_reactivar(self):
        def responder(orden):
            if orden == "AT+CFUN=1":
                return [(30, "OK\r\n")]
            if orden == "AT+CFUN?":
                return [(9, "+CFUN: 1\r\nOK\r\n")]
            return [(0, "+CME ERROR: SIM busy\r\n")]

        at, puerto, reloj, eventos = self.preparar(responder)
        with self.assertRaisesRegex(FalloPrueba, "ventana de preparación"):
            modem_brco.habilitar_radio(at)
        self.assertAlmostEqual(reloj.instante, 45)
        self.assertEqual(reloj.pausas, [1] * 6)
        self.assertEqual(puerto.escrituras.count(b"AT+CPIN?\r\n"), 6)
        self.assertEqual(puerto.escrituras.count(b"AT+CFUN=1\r\n"), 1)
        self.assertFalse(any(evento == "SIM" for evento, _, _ in eventos))

    def test_busy_no_permite_ignorar_error_timeout_o_reinicio_posterior(self):
        for respuesta in ("+CME ERROR: 10\r\n", "", "+CME ERROR: SIM b", "RDY\r\n"):
            with self.subTest(respuesta=respuesta):
                respuestas = iter(("+CME ERROR: SIM busy\r\n", respuesta))

                def responder(orden):
                    if orden == "AT+CPIN?":
                        return [(0, next(respuestas))]
                    return self.respuestas_preparadas(orden)

                at, puerto, reloj, _ = self.preparar(responder)
                with self.assertRaises(FalloPrueba):
                    modem_brco.habilitar_radio(at)
                self.assertFalse(at.disponible)
                self.assertEqual(puerto.escrituras.count(b"AT+CPIN?\r\n"), 2)
                self.assertEqual(puerto.escrituras.count(b"AT+CFUN=1\r\n"), 1)
                self.assertEqual(reloj.pausas, [1])

    def test_cfun_busy_no_recibe_la_excepcion_reservada_para_cpin(self):
        for fallida in ("AT+CFUN=1", "AT+CFUN?"):
            with self.subTest(fallida=fallida):
                def responder(orden):
                    return [(0, "+CME ERROR: SIM busy\r\n")] if orden == fallida else self.respuestas_preparadas(orden)

                at, puerto, reloj, _ = self.preparar(responder)
                with self.assertRaisesRegex(FalloPrueba, "CME ERROR: SIM busy"):
                    modem_brco.habilitar_radio(at)
                self.assertFalse(at.disponible)
                self.assertNotIn(b"AT+CPIN?\r\n", puerto.escrituras)
                self.assertEqual(reloj.pausas, [])

    def test_ok_residual_tras_busy_no_confirma_la_consulta_siguiente(self):
        respuestas = iter(("+CME ERROR: 14\r\nOK\r\n", "+CPIN: READY\r\nOK\r\n"))

        def responder(orden):
            if orden == "AT+CPIN?":
                return [(0, next(respuestas))]
            return self.respuestas_preparadas(orden)

        at, puerto, _, eventos = self.preparar(responder)
        with self.assertRaisesRegex(FalloPrueba, "0 respuestas de datos reconocibles"):
            modem_brco.habilitar_radio(at)
        self.assertFalse(at.disponible)
        self.assertEqual(puerto.escrituras.count(b"AT+CPIN?\r\n"), 2)
        self.assertFalse(any(evento == "SIM" for evento, _, _ in eventos))

    def test_plazo_comun_incluye_cfun_verificacion_consultas_y_pausas(self):
        def responder(orden):
            if orden == "AT+CFUN=1":
                return [(30, "OK\r\n")]
            if orden == "AT+CFUN?":
                return [(9, "+CFUN: 1\r\nOK\r\n")]
            return [(0, "+CPIN: NOT READY\r\nOK\r\n")]

        at, puerto, reloj, _ = self.preparar(responder)
        with self.assertRaisesRegex(FalloPrueba, "ventana de preparación"):
            modem_brco.habilitar_radio(at)
        self.assertAlmostEqual(reloj.instante, 45)
        self.assertEqual(reloj.pausas, [1] * 6)
        self.assertEqual(puerto.escrituras.count(b"AT+CPIN?\r\n"), 6)
        self.assertEqual(puerto.escrituras.count(b"AT+CFUN=1\r\n"), 1)

    def test_consulta_final_se_acota_al_resto_de_la_ventana(self):
        def responder(orden):
            if orden == "AT+CFUN=1":
                return [(40, "OK\r\n")]
            if orden == "AT+CFUN?":
                return [(4, "+CFUN: 1\r\nOK\r\n")]
            return [(2, "+CPIN: READY\r\nOK\r\n")]

        at, puerto, reloj, _ = self.preparar(responder)
        with self.assertRaisesRegex(FalloPrueba, "AT\\+CPIN\\? agotó 1 s"):
            modem_brco.habilitar_radio(at)
        self.assertLessEqual(reloj.instante, 45.1)
        self.assertFalse(at.disponible)
        self.assertEqual(len(puerto.escrituras), 3)

    def test_sin_terminal_cfun_no_consulta_ni_reenvia_aunque_llegue_ready(self):
        at, puerto, reloj, _ = self.preparar(lambda _: [(0, "+CPIN: READY\r\n")])
        with self.assertRaisesRegex(FalloPrueba, "terminal de la orden"):
            modem_brco.habilitar_radio(at)
        self.assertGreaterEqual(reloj.instante, 45)
        self.assertLessEqual(reloj.instante, 45.1)
        self.assertFalse(at.disponible)
        self.assertEqual(puerto.escrituras, [b"AT+CFUN=1\r\n"])
        puerto.buffer.extend(b"OK\r\n")
        with self.assertRaisesRegex(FalloPrueba, "sesión AT anterior"):
            at.orden("AT+CPIN?")
        self.assertEqual(len(puerto.escrituras), 1)

    def test_pin_puk_y_otro_bloqueo_detienen_sin_intentar_credenciales(self):
        for estado in ("SIM PIN", "SIM PUK", "SIM PIN2", "SIM PUK2", "PH-NET PIN"):
            with self.subTest(estado=estado):
                def responder(orden):
                    if orden == "AT+CPIN?":
                        return [(0, f"+CPIN: {estado}\r\nOK\r\n")]
                    return self.respuestas_preparadas(orden)

                at, puerto, reloj, _ = self.preparar(responder)
                with self.assertRaisesRegex(FalloPrueba, f"SIM informa {estado}"):
                    modem_brco.habilitar_radio(at)
                self.assertEqual(puerto.escrituras[-1], b"AT+CPIN?\r\n")
                self.assertEqual(len(puerto.escrituras), 3)
                self.assertEqual(reloj.pausas, [])

    def test_error_terminal_en_cada_etapa_bloquea_sin_mas_ordenes(self):
        secuencia = ["AT+CFUN=1", "AT+CFUN?", "AT+CPIN?"]
        for etapa, orden_fallida in enumerate(secuencia):
            with self.subTest(orden=orden_fallida):
                def responder(orden):
                    return [(0, "+CME ERROR: 10\r\n")] if orden == orden_fallida else self.respuestas_preparadas(orden)

                at, puerto, _, _ = self.preparar(responder)
                with self.assertRaisesRegex(FalloPrueba, "CME ERROR"):
                    modem_brco.habilitar_radio(at)
                self.assertFalse(at.disponible)
                self.assertEqual(puerto.escrituras, [(orden + "\r\n").encode() for orden in secuencia[:etapa + 1]])
                with self.assertRaisesRegex(FalloPrueba, "sesión AT anterior"):
                    at.orden("AT+CPIN?")
                self.assertEqual(len(puerto.escrituras), etapa + 1)

    def test_radio_no_confirmada_detiene_antes_de_consultar_sim(self):
        def responder(orden):
            return [(0, "+CFUN: 0\r\nOK\r\n")] if orden == "AT+CFUN?" else self.respuestas_preparadas(orden)

        at, puerto, _, _ = self.preparar(responder)
        with self.assertRaisesRegex(FalloPrueba, "funcionalidad completa"):
            modem_brco.habilitar_radio(at)
        self.assertEqual(puerto.escrituras, [b"AT+CFUN=1\r\n", b"AT+CFUN?\r\n"])

    def test_ready_tardio_o_duplicado_durante_cpin_no_oculta_estado_ni_falta_dato(self):
        for respuesta in ("+CPIN: READY\r\n+CPIN: NOT READY\r\nOK\r\n",
                          "+CPIN: READY\r\n+CPIN: READY\r\nOK\r\n", "OK\r\n"):
            with self.subTest(respuesta=respuesta):
                def responder(orden):
                    if orden == "AT+CPIN?":
                        return [(0, respuesta)]
                    if orden == "AT+CFUN=1":
                        return [(0, "+CPIN: READY\r\nOK\r\n")]
                    return self.respuestas_preparadas(orden)

                at, puerto, _, eventos = self.preparar(responder)
                with self.assertRaisesRegex(FalloPrueba, "respuestas de datos reconocibles"):
                    modem_brco.habilitar_radio(at)
                self.assertFalse(at.disponible)
                self.assertEqual(len(puerto.escrituras), 3)
                self.assertFalse(any(evento == "SIM" for evento, _, _ in eventos))

    def test_identificar_con_radio_activa_espera_sim_sin_modificar_cfun(self):
        estados = iter(("NOT READY", "READY"))

        def responder(orden):
            if orden == "AT+CPIN?":
                return [(0, f"+CPIN: {next(estados)}\r\nOK\r\n")]
            return self.respuestas_preparadas(orden)

        at, puerto, _, _ = self.preparar(responder)
        with patch.object(modem_brco, "identificar_modem"):
            self.assertFalse(modem_brco.identificar(at, recuperar=False))
        self.assertEqual(puerto.escrituras, [b"AT+CFUN?\r\n", b"AT+CPIN?\r\n", b"AT+CPIN?\r\n"])

    def test_identificar_recuperado_no_repite_preparacion_sim(self):
        funciones = iter(("0", "1"))

        def responder(orden):
            if orden == "AT+CFUN?":
                return [(0, f"+CFUN: {next(funciones)}\r\nOK\r\n")]
            return self.respuestas_preparadas(orden)

        at, puerto, _, _ = self.preparar(responder)
        with patch.object(modem_brco, "identificar_modem"):
            self.assertTrue(modem_brco.identificar(at, recuperar=True))
        self.assertEqual(puerto.escrituras, [b"AT+CFUN?\r\n", b"AT+CFUN=1\r\n", b"AT+CFUN?\r\n", b"AT+CPIN?\r\n"])

    def test_consultas_de_contexto_respetan_el_plazo_solicitado(self):
        for consulta, respuesta in ((modem_brco.activos, "+CGACT: 1,1"),
                                    (modem_brco.adjunto, "+CGATT: 1"),
                                    (modem_brco.direccion, '+CGPADDR: 1,"10.0.0.1"')):
            with self.subTest(consulta=consulta.__name__):
                at, puerto, reloj, _ = self.preparar(lambda _: [(1, respuesta + "\r\nOK\r\n")])
                with self.assertRaisesRegex(FalloPrueba, "agotó 0.5 s"):
                    consulta(at, segundos=0.5)
                self.assertAlmostEqual(reloj.instante, 0.5)
                self.assertFalse(at.disponible)
                self.assertEqual(len(puerto.escrituras), 1)

    def test_direccion_sin_ip_solo_es_pendiente_cuando_se_solicita(self):
        for respuesta in ("+CGPADDR: 1", '+CGPADDR: 1,""', '+CGPADDR: 1,"0.0.0.0"',
                          '+CGPADDR: 1,"::"', '+CGPADDR: 1,"2001:db8::1"'):
            with self.subTest(respuesta=respuesta):
                at, _, _, _ = self.preparar(lambda _: [(0, respuesta + "\r\nOK\r\n")])
                self.assertIsNone(modem_brco.direccion(at, permitir_pendiente=True))
                self.assertTrue(at.disponible)
                with self.assertRaisesRegex(FalloPrueba, "carece de una IPv4 utilizable"):
                    modem_brco.direccion(at)

    def test_direccion_pendiente_no_oculta_error_ni_respuesta_invalida(self):
        for respuesta in ("ERROR\r\n", "OK\r\n", '+CGPADDR: 2,"10.0.0.1"\r\nOK\r\n',
                          "+CGPADDR: 1\r\n+CGPADDR: 1\r\nOK\r\n",
                          "+CGPADDR: 1,basura\r\nOK\r\n",
                          "+CGPADDR: 1,10.0.0.8,basura\r\nOK\r\n",
                          '+CGPADDR: 1,"10.0.0.8\r\nOK\r\n',
                          "+CGPADDR: 1,999.0.0.1\r\nOK\r\n",
                          "+CGPADDR: 1,10.0.0.1,::,extra\r\nOK\r\n",
                          "+CGPADDR 1,10.0.0.1\r\nOK\r\n"):
            with self.subTest(respuesta=respuesta):
                at, puerto, _, _ = self.preparar(lambda _: [(0, respuesta)])
                with self.assertRaises(FalloPrueba):
                    modem_brco.direccion(at, permitir_pendiente=True)
                self.assertFalse(at.disponible)
                self.assertEqual(puerto.escrituras, [b"AT+CGPADDR=1\r\n"])

    def test_direccion_valida_no_cambia_con_opcion_pendiente(self):
        for permitir_pendiente in (False, True):
            for direcciones in ('"10.0.0.8"', '"10.0.0.8","2001:db8::1"'):
                with self.subTest(permitir_pendiente=permitir_pendiente, direcciones=direcciones):
                    at, _, _, _ = self.preparar(lambda _: [(0, f'+CGPADDR: 1,{direcciones}\r\nOK\r\n')])
                    self.assertEqual(modem_brco.direccion(at, permitir_pendiente=permitir_pendiente), "10.0.0.8")

    def test_contextos_inactivos_son_validos_y_no_se_confunden_con_filas_ausentes(self):
        for respuesta, esperados in (("+CGACT: 1,0", []), ("+CGACT: 1,1\r\n+CGACT: 8,1", ["1", "8"]),
                                    ("+CGACT: 1,0\r\n+CGACT: 2,1", ["2"])):
            with self.subTest(respuesta=respuesta):
                at, _, _, _ = self.preparar(lambda _: [(0, respuesta + "\r\nOK\r\n")])
                self.assertEqual(modem_brco.activos(at), esperados)
                self.assertTrue(at.disponible)

    def test_contextos_ausentes_duplicados_o_malformados_bloquean_sin_reintento(self):
        for respuesta in ("", "+CGACT: 1,2", "+CGACT: 1,1\r\n+CGACT: 2,2",
                          "+CGACT: 1,1\r\n+CGACT: 1,0", "+CGACT: 1,1\r\n+CGACT: 01,1",
                          "+CGACT: 0,1", "+CGACT: 16,1", "+CGACT: 1,1,extra",
                          "+CGACT: 1,1\r\n+CGACT sin separador"):
            with self.subTest(respuesta=respuesta):
                at, puerto, _, _ = self.preparar(lambda _: [(0, respuesta + "\r\nOK\r\n")])
                with self.assertRaises(FalloPrueba):
                    modem_brco.activos(at)
                self.assertFalse(at.disponible)
                with self.assertRaisesRegex(FalloPrueba, "sesión AT anterior"):
                    modem_brco.activos(at)
                self.assertEqual(puerto.escrituras, [b"AT+CGACT?\r\n"])


if __name__ == "__main__":
    unittest.main()
