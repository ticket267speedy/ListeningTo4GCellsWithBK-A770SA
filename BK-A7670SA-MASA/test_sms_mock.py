"""Regresiones del envío SMS. Este puerto en memoria nunca accede a la placa."""

import contextlib
import io
import unittest
from unittest.mock import Mock, patch

import sms_mock
import red_celular
from terminal_at import FalloPrueba, TerminalAT


GSM_EN_LINEA = (("GSM", "Online"), ("0", "2", "00101", "3"))
LTE_EN_LINEA = (("LTE", "Online"), ("0", "2", "00101", "7"))


class PuertoSMS:
    def __init__(self, prompt, respuesta):
        self.prompt = prompt
        self.respuesta = respuesta
        self.buffer = bytearray()
        self.escrituras = []

    @property
    def in_waiting(self):
        return min(1, len(self.buffer))

    def read(self, cantidad):
        datos = bytes(self.buffer[:cantidad])
        del self.buffer[:cantidad]
        return datos

    def write(self, datos):
        self.escrituras.append(datos)
        if datos.startswith(b"AT+CMGS="):
            self.buffer.extend(datos + b"\n" + self.prompt)
        if datos == b"\x1a":
            self.buffer.extend(self.respuesta)
        return len(datos)


class PruebasSMS(unittest.TestCase):
    def setUp(self):
        self.eventos = []
        self.destino = "+12025550123"  # Número ficticio reservado para ejemplos.
        self.texto = "OHM MOCK seq=1"

    def terminal(self, respuesta, prompt=b"\r\n> "):
        return TerminalAT(PuertoSMS(prompt, respuesta),
                          lambda *args, **kwargs: self.eventos.append((args, kwargs)))

    def enviar(self, at, *, plazo=0.025):
        return sms_mock.enviar_una_vez(at, self.destino, self.texto, espera_prompt=plazo, espera_envio=plazo)

    @contextlib.contextmanager
    def registro_simulado(self, cs, eps, *lecturas_radio):
        """Simula cada observación y avanza el reloj sólo cuando se pide una pausa."""
        at = Mock(disponible=True)
        at.dato.return_value = f"+CREG: 0,{cs}"
        reloj = Mock()
        reloj.monotonic.return_value = 0

        def avanzar(segundos):
            reloj.monotonic.return_value += segundos

        reloj.sleep.side_effect = avanzar
        formato = {"CMGF": "1", "CSCS": '"GSM"', "CSMP": "17,167,0,0"}
        with patch.object(sms_mock, "time", reloj), patch.object(sms_mock, "registro", return_value=eps), \
                patch.object(sms_mock, "radio", side_effect=lecturas_radio), \
                patch.object(sms_mock, "opciones_texto", return_value=formato), \
                patch.object(sms_mock, "enviar_una_vez", return_value=41) as envio:
            yield at, envio, reloj.sleep

    def test_prompt_fragmentado_referencia_y_ok(self):
        at = self.terminal(b"\r\n+CMGS: 41\r\nOK\r\n")
        self.assertEqual(self.enviar(at), 41)
        self.assertEqual(at.puerto.escrituras[1:], [self.texto.encode(), b"\x1a"])
        self.assertNotIn(self.destino, str(self.eventos))

    def test_cmgs_admite_scts_y_conserva_variantes_previas(self):
        for adicional in ('', ',A0b1', ',"A0b1"', ',"26/12/12,01:30:00-20"', ',"24/02/29,23:59:59+08"'):
            with self.subTest(adicional=adicional):
                respuesta = f"+CMGS: 41{adicional}"
                at = self.terminal((respuesta + "\r\nOK\r\n").encode())
                # Este caso comprueba el formato, no un vencimiento del reloj.
                self.assertEqual(self.enviar(at, plazo=1), 41)
                self.assertTrue(at.disponible)
                self.assertEqual(at.puerto.escrituras.count(b"\x1a"), 1)
                self.assertIn((("RX", respuesta), {}), self.eventos)

    def test_scts_malformado_o_duplicado_no_confirma_ni_reintenta(self):
        valido = '+CMGS: 41,"26/12/12,01:30:00-20"\r\n'
        casos = [
            '+CMGS: 41,"26/13/12,01:30:00-20"\r\n',
            '+CMGS: 41,"26/02/30,01:30:00-20"\r\n',
            '+CMGS: 41,"26/12/12,24:30:00-20"\r\n',
            '+CMGS: 41,"26/12/12,01:30:00"\r\n',
            '+CMGS: 41,"26/12/12,01:30:00-20\r\n',
            '+CMGS: 256,"26/12/12,01:30:00-20"\r\n',
            valido + valido,
            valido + '+CMGS: 42,"26/12/12,01:30:00-20"\r\n',
            valido + '+CMGS: 41,"fecha inválida"\r\n',
        ]
        for respuesta in casos:
            with self.subTest(respuesta=respuesta):
                at = self.terminal((respuesta + "OK\r\n").encode())
                with self.assertRaisesRegex(sms_mock.EnvioIncierto, "malformada|inválida|fuera del intervalo|duplicada"):
                    self.enviar(at, plazo=1)
                self.assertFalse(at.disponible)
                with self.assertRaisesRegex(FalloPrueba, "sincronizada"):
                    self.enviar(at)
                self.assertEqual(at.puerto.escrituras.count(b"\x1a"), 1)

    def test_scts_sin_ok_no_confirma_envio(self):
        at = self.terminal(b'+CMGS: 41,"26/12/12,01:30:00-20"\r\n')
        with self.assertRaises(sms_mock.EnvioIncierto):
            self.enviar(at)
        self.assertFalse(at.disponible)
        self.assertEqual(at.puerto.escrituras.count(b"\x1a"), 1)

    def test_cms_error_antes_y_despues_de_ctrl_z(self):
        for prompt, salida, confirmaciones in [(b"\r\n+CMS ERROR: 310\r\n", b"", 0),
                                              (b"\r\n> ", b"\r\n+CMS ERROR: 500\r\n", 1)]:
            with self.subTest(confirmaciones=confirmaciones):
                at = self.terminal(salida, prompt)
                with self.assertRaises(sms_mock.RechazoSMS):
                    self.enviar(at)
                self.assertEqual(at.puerto.escrituras.count(b"\x1a"), confirmaciones)

    def test_plazo_tras_ctrl_z_y_ok_sin_referencia_son_inciertos(self):
        for salida in [b"", b"\r\nOK\r\n", b"\r\n+CMGS: 41\r\n"]:
            with self.subTest(salida=salida):
                at = self.terminal(salida)
                with self.assertRaises(sms_mock.EnvioIncierto):
                    self.enviar(at)
                with self.assertRaisesRegex(FalloPrueba, "sincronizada"):
                    self.enviar(at)
                self.assertEqual(at.puerto.escrituras.count(b"\x1a"), 1)

    def test_expira_prompt_se_cancela_antes_de_enviar(self):
        at = self.terminal(b"", prompt=b"\r\n")
        with self.assertRaisesRegex(FalloPrueba, "plazo"):
            self.enviar(at)
        self.assertEqual(at.puerto.escrituras[-1], b"\x1b")
        self.assertNotIn(b"\x1a", at.puerto.escrituras)

    def test_vista_previa_y_validaciones_no_abren_puerto(self):
        with patch("sys.argv", ["sms_mock.py"]), patch("ensayo.abrir_y_ejecutar") as abrir, \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(sms_mock.main(), 0)
            abrir.assert_not_called()
        for destino, texto in [("12345", self.texto), (self.destino, "X" * 161), (self.destino, "A\x1a")]:
            with self.assertRaises(ValueError):
                sms_mock.validar(destino, texto)

    def test_error_de_restauracion_conserva_el_envio_aceptado(self):
        at = Mock(disponible=True)
        at.dato.return_value = "+CREG: 0,1"
        at.orden.side_effect = [[], FalloPrueba("ERROR")]
        originales = {"CMGF": "0", "CSCS": '"IRA"', "CSMP": "17,167,0,0"}
        verificadas = dict(originales, CMGF="1")
        with patch.object(sms_mock, "identificar"), patch.object(sms_mock, "radio", return_value=(["LTE", "Online"], ["0","2","00101","7"])), \
                patch.object(sms_mock, "registro", return_value=1), \
                patch.object(sms_mock, "opciones_texto", side_effect=[originales, verificadas]), \
                patch.object(sms_mock, "enviar_una_vez", return_value=29) as envio:
            self.assertEqual(sms_mock.enviar_desde_modem(at, self.destino, self.texto), 29)
            envio.assert_called_once()
        self.assertIn("SMS_ACEPTADO", str(at.emitir.call_args_list))
        self.assertIn("RESTAURACION_PENDIENTE", str(at.emitir.call_args_list))

    def test_sms_admite_2g_en_roaming_y_se_detiene_si_se_rechazan_ambos_registros(self):
        at = Mock()
        at.dato.return_value = "+CREG: 0,5"
        with patch.object(sms_mock, "registro", return_value=0), \
                patch.object(sms_mock, "radio", return_value=(["GSM", "Online"], ["0","2","00101","3"])):
            sms_mock.esperar_servicio_sms(at, 1)
        at.dato.return_value = "+CREG: 0,3"
        with patch.object(sms_mock, "registro", return_value=3), self.assertRaisesRegex(FalloPrueba, "rechazó"):
            sms_mock.esperar_servicio_sms(at, 1)
        at.orden.assert_not_called()

    def test_sms_exige_radio_en_linea_operador_y_acceso_coherentes(self):
        casos = [
            ("actual", (("NO SERVICE", "Online"), ("0",))),
            ("auto", (("GSM", "Low Power Mode"), GSM_EN_LINEA[1])),
            ("auto", (GSM_EN_LINEA[0], LTE_EN_LINEA[1])),
            ("gsm", (GSM_EN_LINEA[0], ("0", "2", "", "3"))),
            ("lte", (LTE_EN_LINEA[0], ("0", "2", "", "7"))),
        ]
        for red, observacion in casos:
            with self.subTest(red=red, observacion=observacion), self.registro_simulado(1, 1, observacion) as (at, envio, pausa):
                with self.assertRaisesRegex(FalloPrueba, "Sin registro"):
                    sms_mock.enviar_con_formato(at, self.destino, self.texto, 1, red)
                envio.assert_not_called()
                pausa.assert_called_once_with(1)

    def test_sms_auto_y_actual_no_usan_el_registro_de_otra_tecnologia(self):
        for red in ("actual", "auto"):
            for cs, eps, observacion in ((0, 1, GSM_EN_LINEA), (1, 0, LTE_EN_LINEA)):
                with self.subTest(red=red, cs=cs, eps=eps), self.registro_simulado(cs, eps, observacion) as (at, envio, _):
                    with self.assertRaisesRegex(FalloPrueba, "Sin registro"):
                        sms_mock.enviar_con_formato(at, self.destino, self.texto, 1, red)
                    envio.assert_not_called()

    def test_creg_solo_sms_en_lte_permite_enviar_sin_esperar_datos_eps(self):
        for cs in (6, 7):
            for eps in (0, 2, 4):
                with self.subTest(cs=cs, eps=eps), self.registro_simulado(cs, eps, LTE_EN_LINEA) as (at, envio, pausa):
                    self.assertEqual(sms_mock.enviar_con_formato(at, self.destino, self.texto, 1, "lte"), 41)
                    envio.assert_called_once()
                    pausa.assert_not_called()

    def test_estados_no_admitidos_o_de_emergencia_no_autorizan_cmgs(self):
        for estado in (6, 7, 9, 10, 11):
            for red, cs, eps, observacion in (("gsm", estado, 0, GSM_EN_LINEA), ("lte", 6, estado, LTE_EN_LINEA)):
                with self.subTest(red=red, cs=cs, eps=eps), self.registro_simulado(cs, eps, observacion) as (at, envio, _):
                    with self.assertRaisesRegex(FalloPrueba, "Sin registro"):
                        sms_mock.enviar_con_formato(at, self.destino, self.texto, 1, red)
                    envio.assert_not_called()

    def test_rechazo_del_dominio_relevante_detiene_antes_de_cmgs_sin_pausa(self):
        for red, cs, eps, observacion in (("actual", 3, 1, GSM_EN_LINEA), ("auto", 5, 3, LTE_EN_LINEA),
                                         ("lte", 6, 3, LTE_EN_LINEA)):
            with self.subTest(red=red), self.registro_simulado(cs, eps, observacion) as (at, envio, pausa):
                with self.assertRaisesRegex(FalloPrueba, "rechazó"):
                    sms_mock.enviar_con_formato(at, self.destino, self.texto, 1, red)
                envio.assert_not_called()
                pausa.assert_not_called()

    def test_sms_espera_que_la_radio_coincida_con_el_registro_y_envia_una_vez(self):
        with self.registro_simulado(0, 1, GSM_EN_LINEA, LTE_EN_LINEA) as (at, envio, pausa):
            self.assertEqual(sms_mock.enviar_con_formato(at, self.destino, self.texto, 6, "actual"), 41)
            pausa.assert_called_once_with(5)
            envio.assert_called_once()

    def test_red_actual_y_modo_ya_seleccionado_no_reescriben_cnmp(self):
        at = Mock(disponible=True)
        with red_celular.usar_red(at, "actual"):
            at.dato.assert_not_called()
        at.dato.side_effect = ["+CNMP: (2,13,38)", "+CNMP: 13"]
        with red_celular.usar_red(at, "gsm"):
            pass
        at.orden.assert_not_called()

    def test_modo_no_admitido_no_cambia_la_radio(self):
        at = Mock(disponible=True)
        at.dato.side_effect = ["+CNMP: (2,13)", "+CNMP: 2"]
        with self.assertRaisesRegex(FalloPrueba, "no anuncia"), red_celular.usar_red(at, "lte"):
            self.fail("El envío no debe iniciarse")
        at.orden.assert_not_called()

    def test_cambio_y_restauracion_verifican_preferencia_previa(self):
        at = Mock(disponible=True)
        at.dato.side_effect = ["+CNMP: (2,13,38)", "+CNMP: 13", "+CNMP: 38", "+CNMP: 13"]
        with red_celular.usar_red(at, "lte"):
            at.orden.assert_called_once_with("AT+CNMP=38", segundos=10)
        self.assertEqual([llamada.args[0] for llamada in at.orden.call_args_list], ["AT+CNMP=38", "AT+CNMP=13"])
        self.assertIn("RADIO_RESTAURADA", str(at.emitir.call_args_list))

    def test_ok_sin_cambio_real_detiene_el_envio(self):
        at = Mock(disponible=True)
        at.dato.side_effect = ["+CNMP: (2,13,38)", "+CNMP: 2", "+CNMP: 2", "+CNMP: 2"]
        with self.assertRaisesRegex(FalloPrueba, "no confirmó"), red_celular.usar_red(at, "gsm"):
            self.fail("Faltó confirmar el cambio por lectura")
        at.orden.assert_called_with("AT+CNMP=2", segundos=10)

    def test_restauracion_pendiente_respeta_envio_incierto_y_aceptado(self):
        for incierto in (True, False):
            with self.subTest(incierto=incierto):
                at = Mock(disponible=True)
                at.dato.side_effect = ["+CNMP: (2,13,38)", "+CNMP: 2", "+CNMP: 38"]
                at.orden.side_effect = [[], FalloPrueba("restauración rechazada")]

                def envio(*_):
                    if incierto:
                        at.disponible = False
                        raise sms_mock.EnvioIncierto("respuesta pendiente")
                    return 37

                with patch.object(sms_mock, "identificar"), patch.object(sms_mock, "enviar_con_formato", side_effect=envio):
                    if incierto:
                        with self.assertRaises(sms_mock.EnvioIncierto):
                            sms_mock.enviar_desde_modem(at, self.destino, self.texto, red="lte")
                        self.assertEqual(at.orden.call_count, 1)
                    else:
                        self.assertEqual(sms_mock.enviar_desde_modem(at, self.destino, self.texto, red="lte"), 37)
                        self.assertEqual(at.orden.call_count, 2)
                self.assertIn("RESTAURACION_PENDIENTE", str(at.emitir.call_args_list))

    def test_lte_forzada_espera_cpsi_y_no_envia_sobre_gsm(self):
        at = Mock(disponible=True)
        at.dato.return_value = "+CREG: 0,5"
        ajustes = {"CMGF": "1", "CSCS": '"GSM"', "CSMP": "17,167,0,0"}
        reloj = [0]

        def dormir(segundos):
            reloj[0] += segundos

        with patch.object(sms_mock, "opciones_texto", return_value=ajustes), \
                patch.object(sms_mock, "registro", return_value=5), \
                patch.object(sms_mock, "radio", return_value=(["GSM", "Online"], ["0", "2", "00101", "3"])), \
                patch.object(sms_mock.time, "monotonic", side_effect=lambda: reloj[0]), \
                patch.object(sms_mock.time, "sleep", side_effect=dormir), patch.object(sms_mock, "enviar_una_vez") as envio:
            with self.assertRaisesRegex(FalloPrueba, "selección lte"):
                sms_mock.enviar_con_formato(at, self.destino, self.texto, 6, "lte")
            envio.assert_not_called()
