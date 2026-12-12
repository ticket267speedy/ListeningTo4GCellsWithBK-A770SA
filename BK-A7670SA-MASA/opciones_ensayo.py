"""Lectura de config.py, precedencia de la línea de comandos y validación antes de abrir el USB."""

import argparse
import ipaddress
from pathlib import Path
import re
from urllib.parse import urlsplit

import config
from modem_brco import APN, APN_MOVISTAR, Autenticacion, PAP_MOVISTAR, SIN_AUTH
from telemetria_mock import TelemetriaMock


class Opciones(argparse.Namespace):
    """Evita mostrar el destino SMS y los campos privados al inspeccionar este objeto."""
    def __repr__(self):
        return "Opciones de ensayo (parámetros privados omitidos)"


def formar_muestra(o):
    telemetria = TelemetriaMock(o.secuencia, o.rpm, o.temperatura_c, o.bateria_v, o.velocidad_kmh).a_sms()
    prefijo = f"OHM MOCK seq={o.secuencia}"
    if not isinstance(o.texto_demo, str) or not re.fullmatch(r"[A-Za-z0-9 .=-]+", o.texto_demo):
        raise ValueError("TEXTO_DEMO requiere letras ASCII, números, espacios o los signos = . -.")
    muestra_texto = f"{prefijo} {o.texto_demo}"
    if len(muestra_texto) > 160:
        raise ValueError("La muestra con TEXTO_DEMO excede los 160 septetos de un SMS.")
    return {"telemetria": telemetria, "contador": prefijo, "texto": muestra_texto}[o.tipo_demo]


def perfil_solicitado(o):
    if o.perfil_datos == "actual":
        return None
    if o.perfil_datos == "brco":
        return APN, SIN_AUTH
    if o.perfil_datos == "movistar":
        return APN_MOVISTAR, PAP_MOVISTAR
    modo = {"ninguna": "0", "pap": "1", "chap": "2"}[o.autenticacion]
    return o.apn_personalizado, Autenticacion(modo, o.usuario_apn, o.clave_apn)


def validar_opciones(o, *, servicios=("sms", "ping", "http"),
                     tipos_demo=("telemetria", "texto", "contador"), construir_muestra=formar_muestra):
    elecciones = {"servicio": servicios, "red": ("actual", "auto", "gsm", "lte"),
                  "tipo_demo": tipos_demo,
                  "perfil_datos": ("actual", "brco", "movistar", "personalizado"),
                  "autenticacion": ("ninguna", "pap", "chap")}
    for nombre, permitidas in elecciones.items():
        if getattr(o, nombre) not in permitidas:
            raise ValueError(f"{nombre.upper()} debe ser uno de {', '.join(permitidas)}.")
    enteros = {"baudios": (300, 4000000), "espera_registro": (1, 300), "espera_prompt_sms": (1, 60),
               "espera_envio_sms": (1, 120), "bytes_ping": (4, 188), "tiempo_ping_ms": (10000, 100000),
               "estado_http": (200, 299), "conexion_http": (20, 120), "recepcion_http": (2, 120)}
    for nombre, (minimo, maximo) in enteros.items():
        valor = getattr(o, nombre)
        if type(valor) is not int or not minimo <= valor <= maximo:
            raise ValueError(f"{nombre.upper()} debe ser un entero entre {minimo} y {maximo}.")
    if o.puerto is not None and (not isinstance(o.puerto, str) or not o.puerto.strip() or not o.puerto.isprintable()):
        raise ValueError("PUERTO debe ser None o el nombre del puerto AT.")
    if not isinstance(o.bitacoras, (str, Path)) or not str(o.bitacoras).strip() or not str(o.bitacoras).isprintable():
        raise ValueError("BITACORAS debe indicar una carpeta válida.")
    o.bitacoras = Path(__file__).resolve().parent / o.bitacoras
    if not isinstance(o.destino_sms, str) or (o.destino_sms and not re.fullmatch(r"\+[1-9][0-9]{1,14}", o.destino_sms)):
        raise ValueError("El teléfono para SMS debe incluir +, código de país y número, sin espacios ni paréntesis. Para un celular de Perú: +51 seguido de sus 9 dígitos. Corrige el destino antes de preparar el ensayo; aún no se abrió el puerto.")
    if o.ejecutar and o.servicio == "sms" and not o.destino_sms:
        raise ValueError("Falta el teléfono autorizado para el SMS. Indica el país y el número antes de ejecutar; por terminal usa --destino con el número internacional completo.")

    etiqueta = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    if not isinstance(o.apn_personalizado, str) or len(o.apn_personalizado) > 100 or (
            o.apn_personalizado and not re.fullmatch(etiqueta + rf"(?:\.{etiqueta})*", o.apn_personalizado)):
        raise ValueError("APN_PERSONALIZADO requiere un nombre válido de hasta 100 caracteres o una cadena vacía.")
    for credencial in (o.usuario_apn, o.clave_apn):
        if not isinstance(credencial, str) or len(credencial) > 50 or not re.fullmatch(r'[ -~]*', credencial) or any(c in credencial for c in '"\\;'):
            raise ValueError("Credencial APN inválida. Usa hasta 50 caracteres ASCII sin comillas dobles, barra inversa ni punto y coma.")
    if o.autenticacion == "ninguna" and (o.usuario_apn or o.clave_apn):
        raise ValueError("Deja USUARIO_APN y CLAVE_APN vacíos para autenticación ninguna.")
    if o.autenticacion != "ninguna" and (not o.clave_apn or (o.autenticacion == "pap" and not o.usuario_apn)):
        raise ValueError("PAP requiere usuario y clave. CHAP requiere una clave.")

    try:
        ip = ipaddress.IPv4Address(o.destino_ping) if isinstance(o.destino_ping, str) else None
    except ipaddress.AddressValueError:
        ip = None
    if ip is None or ip.is_unspecified or ip.is_loopback or ip.is_link_local or ip.is_multicast or int(ip) == 0xffffffff:
        raise ValueError("DESTINO_PING requiere una dirección IPv4 unicast accesible desde la red móvil.")
    if not isinstance(o.url_http, str) or not re.fullmatch(r'[!-~]+', o.url_http) or any(c in o.url_http for c in '"\\'):
        raise ValueError("URL_HTTP contiene caracteres inválidos.")
    try:
        url = urlsplit(o.url_http)
        servidor = url.hostname or ""
        correcta = (url.scheme == "http" and len(servidor) <= 253
                    and re.fullmatch(etiqueta + rf"(?:\.{etiqueta})*\.?", servidor)
                    and url.username is None and url.password is None
                    and not url.fragment and url.port != 0)
    except ValueError:
        correcta = False
    if not correcta:
        raise ValueError("URL_HTTP debe indicar una URL http:// con servidor, sin credenciales ni fragmento.")
    o.muestra = construir_muestra(o)


def cargar(argumentos=None, *, solo_sms=False, fuente=config):
    parser = argparse.ArgumentParser(description="Ensayo de un SMS, un eco ICMP o un GET desde la placa USB.",
                                     allow_abbrev=False)
    preferencias = Opciones(**{n.lower(): v for n, v in vars(fuente).items() if n.isupper()})
    # Una variable agregada al archivo nunca autoriza por sí sola una operación física.
    preferencias.ejecutar = preferencias.enviar = preferencias.consultar_red = False
    if solo_sms:
        preferencias.servicio = "sms"
    else:
        parser.add_argument("--servicio", choices=("sms", "ping", "http"))
    acciones = parser.add_mutually_exclusive_group()
    acciones.add_argument("--ejecutar", action="store_true", help="ejecuta físicamente el servicio elegido")
    acciones.add_argument("--enviar", action="store_true", help="ejecuta un único SMS")
    acciones.add_argument("--consultar-red", action="store_true", help="consulta capacidades y radio sin modificar la placa")
    parser.add_argument("--red", choices=("actual", "auto", "gsm", "lte"))
    parser.add_argument("--puerto")
    parser.add_argument("--baudios", type=int)
    parser.add_argument("--bitacoras", type=Path)
    parser.add_argument("--tipo-demo", choices=("telemetria", "texto", "contador"))
    parser.add_argument("--secuencia", type=int)
    parser.add_argument("--destino", "--destino-sms", dest="destino_sms")
    parser.add_argument("--espera-registro", type=int)
    parser.add_argument("--perfil-datos", choices=("actual", "brco", "movistar", "personalizado"))
    parser.add_argument("--destino-ping")
    parser.add_argument("--url-http")
    o = parser.parse_args(argumentos, namespace=preferencias)
    if o.enviar and o.servicio != "sms":
        parser.error("--enviar corresponde al servicio sms. Usa --ejecutar para ensayos de datos.")
    o.ejecutar = o.ejecutar or o.enviar
    try:
        validar_opciones(o)
    except (TypeError, ValueError, OverflowError) as error:
        parser.error(str(error))
    return o
