"""Vista previa y envío de un único SMS de telemetría simulada desde el BK-A7670SA-MASA."""

import argparse
from pathlib import Path
import re
import time

from configurador import puerto_at, seleccionar, sincronizar
from evidencia import Bitacora
from inventario_usb import puertos
from modem_brco import campos, identificar, identificar_modem, radio, registro, REGISTRO
from red_celular import MODOS, consultar_preferencia, usar_red
from telemetria_mock import TelemetriaMock
from terminal_at import FalloPrueba, TerminalAT


class EnvioIncierto(FalloPrueba):
    """Ctrl-Z pudo llegar al módem. Repetir el envío podría duplicar el mensaje."""


class RechazoSMS(FalloPrueba):
    """El módem devolvió un error terminal de la transacción CMGS."""


def validar(destino, texto):
    if not re.fullmatch(r"\+[1-9][0-9]{1,14}", destino):
        raise ValueError("El destino debe usar formato internacional con +, código de país y número.")
    # El mock usa un subconjunto GSM-7 de un septeto por carácter, también representable en ASCII.
    if not re.fullmatch(r"[A-Za-z0-9 .=-]{1,160}", texto):
        raise ValueError("El mock requiere entre 1 y 160 caracteres GSM-7 de telemetría.")


def siguiente(at, limite, *, prompt=False):
    """Reconoce errores y avisos con carga privada antes de interpretar prompt o referencia."""
    linea = at.leer_linea(limite, admitir_prompt=prompt)
    if linea is None:
        raise FalloPrueba("Venció el plazo de respuesta de CMGS.")
    at.comprobar_aviso_critico(linea)
    if linea in ("ERROR", "NO CARRIER", "ABORTED") or linea.startswith(("+CMS ERROR:", "+CME ERROR:")):
        at.emitir("RX", linea)
        raise RechazoSMS(f"El módem rechazó el SMS ({linea}).")
    return linea


def enviar_una_vez(at, destino, texto, *, espera_prompt=10, espera_envio=60):
    """Transacción CMGS en modo texto. Una invocación puede escribir un único Ctrl-Z."""
    validar(destino, texto)
    if not at.disponible:
        raise FalloPrueba("Se requiere una sesión AT sincronizada.")
    at.disponible = False
    cabecera = f'AT+CMGS="{destino}"\r'.encode("ascii")
    at.emitir("TX", 'AT+CMGS="[destino omitido]"')
    if at.puerto.write(cabecera) != len(cabecera):
        raise FalloPrueba("Cabecera CMGS incompleta. Se cierra el puerto.")
    at.total_enviadas += 1
    limite = time.monotonic() + espera_prompt
    try:
        while True:
            linea = siguiente(at, limite, prompt=True)
            if linea == ">":
                break
            if linea == "OK":
                raise FalloPrueba("La orden CMGS terminó antes del prompt.")
            # Puede intercalarse el eco de CMGS, que incluye el destino privado.
        at.emitir("RX", ">")
        cuerpo = texto.encode("ascii")
        if at.puerto.write(cuerpo) != len(cuerpo):
            raise FalloPrueba("No se completó la escritura del texto.")
    except RechazoSMS:
        raise  # El error terminal ya cerró la entrada de datos.
    except (FalloPrueba, OSError, KeyboardInterrupt):
        # ESC cancela un prompt tardío o un texto parcial antes de solicitar el envío.
        try:
            at.puerto.write(b"\x1b")
            at.emitir("CANCELACION", "ESC de cancelación antes del envío.")
        except OSError:
            pass
        raise

    at.emitir("ENVIO_SMS", "Solicitud de envío con un único Ctrl-Z.", texto_mock=texto)
    try:
        if at.puerto.write(b"\x1a") != 1:
            raise FalloPrueba("Escritura de Ctrl-Z incompleta.")
        limite = time.monotonic() + espera_envio
        referencia = None
        while True:
            linea = siguiente(at, limite)
            if linea == "OK":
                at.emitir("RX", linea)
                if referencia is None:
                    raise FalloPrueba("Llegó OK sin referencia de envío.")
                at.disponible = True
                return referencia
            resultado = re.fullmatch(r'\+CMGS:\s*(\d{1,3})(?:\s*,\s*"?[0-9a-fA-F]+"?)?', linea)
            if resultado:
                valor = int(resultado[1])
                if referencia is not None or valor > 255:
                    raise FalloPrueba("Referencia CMGS duplicada o fuera del intervalo 0–255.")
                referencia = valor
                at.emitir("RX", f"+CMGS: {valor}")
    except RechazoSMS:
        raise
    except (FalloPrueba, OSError, KeyboardInterrupt) as error:
        raise EnvioIncierto(f"Envío incierto después de Ctrl-Z. {error} Se cierra el puerto sin repetirlo.") from error


def opciones_texto(at):
    """Conserva la sintaxis que devuelve la placa para poder restaurar sus tres ajustes."""
    formatos = {"CMGF": r"[01]", "CSCS": r'"[A-Za-z0-9_-]+"',
                "CSMP": r'\d+\s*,\s*(?:\d+|"[0-9A-Fa-f/,+: -]+")\s*,\s*\d+\s*,\s*\d+'}
    valores = {}
    for opcion, formato in formatos.items():
        fila = at.dato(f"AT+{opcion}?", rf"\+{opcion}:\s*{formato}")
        valores[opcion] = fila.partition(":")[2].strip().replace(" ", "")
    return valores


def coincide_tecnologia(red, sistema, operador):
    """Contrasta la tecnología de CPSI con el modo solicitado y el AcT de COPS."""
    if red in ("actual", "auto"):
        return True
    tipos_acceso = {"gsm": ("0", "1", "3"), "lte": ("7",)}
    return (sistema[0].lower() == red and sistema[1].lower() == "online" and
            len(operador) >= 4 and operador[3] in tipos_acceso[red])


def esperar_servicio_sms(at, segundos, red="actual"):
    """Espera registro en la tecnología solicitada. Un cambio de CNMP puede llevar tiempo."""
    registrados = {1, 5, 6, 7, 9, 10}
    limite = time.monotonic() + segundos
    while time.monotonic() < limite:
        plazo = min(10, limite - time.monotonic())
        cs = int(campos(at.dato("AT+CREG?", REGISTRO.replace("CEREG", "CREG"), segundos=plazo))[1])
        if time.monotonic() >= limite:
            break
        eps = registro(at, min(10, limite - time.monotonic()))
        estados = {"gsm": {cs}, "lte": {eps}}.get(red, {cs, eps})
        if estados & registrados:
            sistema, operador = radio(at)
            if coincide_tecnologia(red, sistema, operador):
                at.emitir("REGISTRO", f"Servicio celular antes de CMGS. CREG={cs}, CEREG={eps}, red {sistema[0]}.",
                          cs=cs, eps=eps, solicitada=red, observada=sistema[0])
                return
        if estados == {3}:
            raise FalloPrueba("La red rechazó el registro solicitado. El SMS no se solicitó.")
        time.sleep(max(0, min(5, limite - time.monotonic())))
    raise FalloPrueba(f"Sin registro celular compatible con la selección {red} en {segundos} s.")


def enviar_desde_modem(at, destino, texto, *, espera_registro=90, red="actual"):
    identificar(at, recuperar=False)
    with usar_red(at, red):
        return enviar_con_formato(at, destino, texto, espera_registro, red)


def enviar_con_formato(at, destino, texto, espera_registro, red):
    anteriores = opciones_texto(at)
    alfabeto = anteriores["CSCS"] if anteriores["CSCS"] in ('"GSM"', '"IRA"') else '"GSM"'
    deseadas = {"CMGF": "1", "CSCS": alfabeto, "CSMP": "17,167,0,0"}
    restaurar = []
    try:
        for nombre, nuevo in deseadas.items():
            if nuevo != anteriores[nombre]:
                at.orden(f"AT+{nombre}={nuevo}")
                restaurar.append(nombre)
        if opciones_texto(at) != deseadas:
            raise FalloPrueba("El módem no confirmó el formato de un SMS GSM-7 sin informe de entrega.")
        esperar_servicio_sms(at, espera_registro, red)
        referencia = enviar_una_vez(at, destino, texto)
        at.emitir("SMS_ACEPTADO", f"La red aceptó el SMS. Referencia {referencia}.", referencia=referencia)
    finally:
        # Un fallo al restaurar preferencias nunca invalida una referencia de red ya recibida.
        while restaurar and at.disponible:
            nombre = restaurar[-1]
            try:
                at.orden(f"AT+{nombre}={anteriores[nombre]}")
            except (FalloPrueba, OSError, KeyboardInterrupt):
                break
            restaurar.pop()
        if restaurar:
            at.emitir("RESTAURACION_PENDIENTE", f"Revisar los ajustes {', '.join(restaurar)} en una sesión nueva.")
    return referencia


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destino", help="número en formato internacional E.164, requerido al enviar")
    modos = parser.add_mutually_exclusive_group()
    modos.add_argument("--enviar", action="store_true", help="transmite un SMS. Por defecto sólo muestra el texto")
    modos.add_argument("--consultar-red", action="store_true", help="lee las tecnologías admitidas, la preferencia y la red observada")
    parser.add_argument("--red", choices=["actual", *MODOS], default="actual",
                        help="preferencia temporal durante el envío (predeterminado: actual)")
    parser.add_argument("--secuencia", type=int, default=1, help="número de muestra simulado que identifica el ensayo")
    parser.add_argument("--espera-registro", type=int, default=90, metavar="SEG", help="plazo de registro celular de 1 a 300 s")
    parser.add_argument("--puerto", help="puerto AT del módem, por ejemplo COM6")
    parser.add_argument("--bitacoras", type=Path, default=Path(__file__).resolve().parent / "bitacoras")
    args = parser.parse_args()
    if not 1 <= args.espera_registro <= 300:
        parser.error("--espera-registro requiere un entero entre 1 y 300")
    try:
        texto = TelemetriaMock(secuencia=args.secuencia).a_sms()
        if args.destino is not None:
            validar(args.destino, texto)
    except ValueError as error:
        parser.error(str(error))
    if not (args.enviar or args.consultar_red):
        print(f"Vista previa, red {args.red}, {len(texto)} septetos GSM-7 en un SMS.\n{texto}")
        return 0
    if args.enviar and args.destino is None:
        parser.error("--enviar requiere --destino con el número autorizado")

    with Bitacora(args.bitacoras, "red" if args.consultar_red else "sms") as log:
        codigo = 0
        abierto = False
        referencia = None
        try:
            nombre = seleccionar(puertos(), args.puerto)
            with puerto_at(nombre) as puerto:
                abierto = True
                log.emitir("APERTURA", f"{nombre} a 115200, 8N1.")
                sincronizar(puerto)
                at = TerminalAT(puerto, log.emitir)
                if args.consultar_red:
                    identificar_modem(at)
                    consultar_preferencia(at)
                    radio(at)
                    resultado = "Consulta de generación completada."
                else:
                    referencia = enviar_desde_modem(at, args.destino, texto, espera_registro=args.espera_registro,
                                                   red=args.red)
                    resultado = f"SMS aceptado por la red, referencia {referencia}. Recepción pendiente de confirmar."
        except (FalloPrueba, OSError, KeyboardInterrupt) as error:
            if referencia is not None:
                resultado = f"SMS aceptado por la red, referencia {referencia}. Falló el cierre del puerto."
            else:
                codigo = 3 if isinstance(error, EnvioIncierto) else 2
                resultado = str(error) or "El operador interrumpió la ejecución."
        if abierto:
            log.emitir("CIERRE", "Puerto serie cerrado.")
        log.emitir("RESULTADO", resultado, codigo_salida=codigo)
        print(f"Bitácora: {log.ruta.resolve()}")
    return codigo


if __name__ == "__main__":
    raise SystemExit(main())
