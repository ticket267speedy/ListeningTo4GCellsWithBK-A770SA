"""Validación de la configuración y de los datos sobre GPRS/EDGE y LTE. Sólo se usan puertos simulados."""

from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, Mock, patch

import config
import ensayo
from ensayo_datos import ejecutar_datos
from evidencia import proteger
from modem_brco import peticion_http
from opciones_ensayo import cargar, perfil_solicitado
from terminal_at import FalloPrueba
from test_configurador import terminal


def fuente(**cambios):
    valores = {n: v for n, v in vars(config).items() if n.isupper()}
    valores.update(cambios)
    return SimpleNamespace(**valores)


class PruebasConfiguracion(unittest.TestCase):
    def test_cli_prevalece_sobre_config_y_entrada_sms_elige_sms(self):
        f = fuente(SERVICIO="http", RED="gsm", SECUENCIA=4, RPM=900, EJECUTAR=True, ENVIAR=True, CONSULTAR_RED=True)
        o = cargar(["--red", "lte", "--secuencia", "7"], fuente=f)
        self.assertEqual((o.servicio, o.red, o.secuencia), ("http", "lte", 7))
        self.assertIn("rpm=900", o.muestra)
        self.assertFalse(o.ejecutar or o.consultar_red)
        self.assertEqual(cargar([], solo_sms=True, fuente=f).servicio, "sms")

    def test_muestras_y_perfiles_editables(self):
        f = fuente(TEXTO_DEMO="Prueba A", TIPO_DEMO="texto", SECUENCIA=8)
        self.assertEqual(cargar([], fuente=f).muestra, "OHM MOCK seq=8 Prueba A")
        self.assertEqual(cargar(["--tipo-demo", "contador"], fuente=f).muestra, "OHM MOCK seq=8")
        self.assertIsNone(perfil_solicitado(cargar([], fuente=f)))
        self.assertEqual(perfil_solicitado(cargar(["--perfil-datos", "brco"], fuente=f))[0], "m2m.business")
        self.assertEqual(perfil_solicitado(cargar(["--perfil-datos", "movistar"], fuente=f))[1].modo, "1")
        o = cargar([], fuente=fuente(PERFIL_DATOS="personalizado", APN_PERSONALIZADO="pista.local",
                                     AUTENTICACION="chap", CLAVE_APN="clave-de-prueba"))
        apn, auth = perfil_solicitado(o)
        self.assertEqual((apn, auth.modo), ("pista.local", "2"))
        self.assertNotIn("clave-de-prueba", str(proteger(auth.comando())))
        self.assertNotIn("clave-de-prueba", repr(o) + ensayo.vista_previa(o))

    def test_vista_previa_e_invalidez_no_abren_el_puerto(self):
        with patch.object(ensayo, "abrir_y_ejecutar") as abrir, redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            for servicio in ("sms", "ping", "http"):
                self.assertEqual(ensayo.main(["--servicio", servicio]), 0)
            for campo, valor in [("RECEPCION_HTTP", float("inf")), ("USUARIO_APN", 'valor"invalido'),
                                  ("URL_HTTP", "http://usuario:clave@localhost/"), ("BYTES_PING", 189),
                                  ("DESTINO_SMS", "numero-invalido"), ("TEXTO_DEMO", "x" * 160)]:
                with self.subTest(campo=campo), patch.object(config, campo, valor), self.assertRaises(SystemExit):
                    ensayo.main(["--servicio", "ping", "--ejecutar"])
            abrir.assert_not_called()

    def test_parametros_sms_llegan_al_transporte_y_se_oculta_destino(self):
        telefono = "+12025550123"
        with TemporaryDirectory() as carpeta, redirect_stdout(io.StringIO()) as consola, \
                patch("inventario_usb.puertos", return_value=[{"puerto": "COM77", "candidato_at": True}]), \
                patch("configurador.puerto_at", return_value=MagicMock()) as abrir, patch("configurador.sincronizar"), \
                patch.object(ensayo, "enviar_desde_modem", return_value=9) as enviar, \
                patch.object(config, "ESPERA_PROMPT_SMS", 4), patch.object(config, "ESPERA_ENVIO_SMS", 43):
            codigo = ensayo.main(["--enviar", "--puerto", "COM77", "--baudios", "57600", "--bitacoras", carpeta,
                                  "--red", "gsm", "--tipo-demo", "contador", "--secuencia", "9", "--destino", telefono])
            self.assertEqual(codigo, 0)
            abrir.assert_called_once_with("COM77", 57600)
            self.assertEqual(enviar.call_args.args[1:], (telefono, "OHM MOCK seq=9"))
            self.assertEqual(enviar.call_args.kwargs, dict(red="gsm", espera_registro=90, espera_prompt=4, espera_envio=43))
            log = next(Path(carpeta).glob("*.jsonl")).read_text(encoding="utf-8")
            self.assertNotIn(telefono, consola.getvalue() + log)
            self.assertEqual(json.loads(log.splitlines()[-1])["codigo_salida"], 0)

    def test_plazos_http_y_url_llegan_al_modem(self):
        at = Mock(disponible=True)
        at.dato.return_value = "+HTTPACTION: 0,200,27"
        self.assertEqual(peticion_http(at, "http://example.test/control", 120, 120), (200, 27))
        ordenes = [c.args[0] for c in at.orden.call_args_list]
        self.assertIn('AT+HTTPPARA="URL","http://example.test/control"', ordenes)
        self.assertIn('AT+HTTPPARA="RECVTO",120', ordenes)
        self.assertGreaterEqual(at.dato.call_args.kwargs["segundos"], 240)
        self.assertEqual(ordenes[-1], "AT+HTTPTERM")


def modem_datos(rat, *, activo, registro_gprs=5):
    estado = {"modo": 2, "activo": activo}

    def responder(orden):
        fijas = {"AT": "", "AT+CGMI": "SIMCOM", "AT+CGMM": "A7670SA-MASA", "AT+CGMR": "A131B03",
                 "AT+CFUN?": "+CFUN: 1", "AT+CPIN?": "+CPIN: READY", "AT+CSQ": "+CSQ: 20,99",
                 "AT+CPSI?": f"+CPSI: {rat},Online,001-01", "AT+COPS?": f'+COPS: 0,2,"00101",{3 if rat == "GSM" else 7}',
                 "AT+CGREG?": f"+CGREG: 0,{registro_gprs}", "AT+CEREG?": "+CEREG: 0,1",
                 "AT+CGATT?": "+CGATT: 1", "AT+CGDCONT?": '+CGDCONT: 1,"IP","privado.local"',
                 "AT+CGAUTH?": "+CGAUTH: 1,0", "AT+CGPADDR=1": "+CGPADDR: 1,10.0.0.2",
                 "AT+CNMP=?": "+CNMP: (2,13,38)", "AT+CNMP?": f"+CNMP: {estado['modo']}",
                 "AT+CGACT?": f"+CGACT: 1,{int(estado['activo'])}"}
        if orden in fijas:
            resultado = fijas[orden]
        elif orden.startswith("AT+CNMP="):
            estado["modo"] = int(orden.partition("=")[2])
            resultado = ""
        elif orden == "AT+CGACT=1,1":
            estado["activo"] = True
            resultado = ""
        elif orden.startswith("AT+CPING="):
            return 'OK\r\n+CPING: 1,"1.1.1.1",64,31,55\r\n+CPING: 3,1,1,0,31,31,31\r\n'
        elif orden == "AT+HTTPACTION=0":
            return "OK\r\n+HTTPACTION: 0,200,14\r\n"
        elif orden in ("AT+HTTPINIT", "AT+HTTPTERM") or orden.startswith("AT+HTTPPARA="):
            resultado = ""
        else:
            raise AssertionError(f"Orden simulada inesperada: {orden}")
        return resultado + "\r\nOK\r\n"

    return terminal(responder)


class PruebasPaquetes(unittest.TestCase):
    def setUp(self):
        self.ahora = 0

        def dormir(segundos):
            self.ahora += segundos

        reloj = SimpleNamespace(monotonic=lambda: self.ahora, sleep=dormir)
        for modulo in ("ensayo_datos", "modem_brco"):
            parche = patch(f"{modulo}.time", reloj)
            parche.start()
            self.addCleanup(parche.stop)

    def test_gprs_usa_cgreg_activacion_unica_y_carga_icmp_editada(self):
        at = modem_datos("GSM", activo=False)
        o = cargar([], fuente=fuente(SERVICIO="ping", RED="gsm", BYTES_PING=64, TIEMPO_PING_MS=18000))
        self.assertIn("GPRS/EDGE (2G)", ejecutar_datos(at, o))
        ordenes = at.puerto.enviadas
        self.assertIn("AT+CGREG?", ordenes)
        self.assertNotIn("AT+CEREG?", ordenes)
        self.assertEqual(ordenes.count("AT+CGACT=1,1"), 1)
        self.assertIn('AT+CPING="1.1.1.1",1,1,64,1000,18000,64', ordenes)
        self.assertFalse(any(c.startswith(("AT+CGDCONT=", "AT+CGAUTH=")) for c in ordenes))
        self.assertEqual(ordenes[-2:], ["AT+CNMP=2", "AT+CNMP?"])

    def test_lte_verifica_eps_http_y_omite_activacion_manual(self):
        at = modem_datos("LTE", activo=True)
        o = cargar([], fuente=fuente(SERVICIO="http", RED="lte", ESTADO_HTTP=200, URL_HTTP="http://example.test/estado"))
        self.assertIn("HTTP 200 con 14 bytes sobre LTE (4G)", ejecutar_datos(at, o))
        ordenes = at.puerto.enviadas
        self.assertIn("AT+CEREG?", ordenes)
        self.assertNotIn("AT+CGREG?", ordenes)
        self.assertNotIn("AT+CGACT=1,1", ordenes)
        self.assertEqual(ordenes.count("AT+HTTPACTION=0"), 1)

    def test_contexto_inactivo_en_lte_o_modo_no_exclusivo_no_se_activa(self):
        for seleccion, rat in [("lte", "LTE"), ("auto", "GSM"), ("actual", "GSM")]:
            with self.subTest(seleccion=seleccion):
                at = modem_datos(rat, activo=False)
                with self.assertRaisesRegex(FalloPrueba, "CID 1 inactivo"):
                    ejecutar_datos(at, cargar(["--servicio", "ping", "--red", seleccion]))
                self.assertNotIn("AT+CGACT=1,1", at.puerto.enviadas)
                self.assertFalse(any(c.startswith("AT+CPING=") for c in at.puerto.enviadas))

    def test_registro_gprs_rechazado_impide_transmitir(self):
        at = modem_datos("GSM", activo=True, registro_gprs=3)
        with self.assertRaisesRegex(FalloPrueba, "CGREG=3"):
            ejecutar_datos(at, cargar(["--servicio", "http", "--red", "gsm"]))
        self.assertEqual(self.ahora, 90)
        self.assertGreater(at.puerto.enviadas.count("AT+CGREG?"), 1)
        self.assertNotIn("AT+HTTPINIT", at.puerto.enviadas)

    def test_aviso_de_perdida_del_dominio_de_paquetes_correcto(self):
        for aviso, falla in [("+CEREG: 0", False), ("+CGREG: 0", True), ("+CGEV: NW DETACH", True)]:
            at = terminal(lambda _: aviso + "\r\nOK\r\n")
            at.registro_paquetes = "CGREG"
            if falla:
                with self.assertRaises(FalloPrueba):
                    at.orden("AT")
            else:
                self.assertEqual(at.orden("AT"), [])
