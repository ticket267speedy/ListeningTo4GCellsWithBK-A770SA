"""Vista previa y envío de un único SMS de telemetría simulada desde el BK-A7670SA-MASA."""

from datetime import datetime
import re
import time

from modem_brco import campos, identificar, radio, registro, REGISTRO
from red_celular import usar_red
from terminal_at import FalloPrueba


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


def referencia_cmgs(linea):
    """Lee MR y el SCTS opcional de TS 27.005 §3.5.1; conserva la variante hexadecimal."""
    resultado = re.fullmatch(r'\+CMGS:\s*([0-9]{1,3})(?:\s*,\s*(?:"([^"]+)"|([0-9a-fA-F]+)))?', linea)
    if resultado is None or int(resultado[1]) > 255:
        raise FalloPrueba("Respuesta CMGS malformada o referencia fuera del intervalo 0–255.")
    adicional = resultado[2] or resultado[3]
    if adicional and not re.fullmatch(r"[0-9a-fA-F]+", adicional):
        # SCTS es "yy/MM/dd,hh:mm:ss±zz"; zz expresa cuartos de hora.
        sello = re.fullmatch(r"([0-9]{2})/([0-9]{2})/([0-9]{2}),([0-9]{2}):([0-9]{2}):([0-9]{2})[+-][0-9]{2}", adicional)
        if sello is None:
            raise FalloPrueba("La marca de tiempo SCTS de CMGS está malformada.")
        try:
            anio, mes, dia, hora, minuto, segundo = map(int, sello.groups())
            datetime(2000 + anio, mes, dia, hora, minuto, segundo)
        except ValueError as error:
            raise FalloPrueba("La marca de tiempo SCTS de CMGS contiene una fecha u hora inválida.") from error
    return int(resultado[1])


def enviar_una_vez(at, destino, texto, *, espera_prompt=10, espera_envio=60):
    """Transacción CMGS en modo texto. Una invocación puede escribir un único Ctrl-Z."""
    validar(destino, texto)
    return enviar_cmgs(at, f'AT+CMGS="{destino}"', texto.encode("ascii"),
                       cabecera_publica='AT+CMGS="[destino omitido]"', campos_envio={"texto_mock": texto},
                       espera_prompt=espera_prompt, espera_envio=espera_envio)


def enviar_cmgs(at, comando, cuerpo, *, cabecera_publica, campos_envio=None, espera_prompt=10, espera_envio=60):
    """Transacción compartida por texto histórico y PDU del panel; nunca reintenta."""
    if not at.disponible:
        raise FalloPrueba("Se requiere una sesión AT sincronizada.")
    at.disponible = False
    cabecera = (comando + "\r").encode("ascii")
    at.emitir("TX", cabecera_publica)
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

    at.emitir("ENVIO_SMS", "Solicitud de envío con un único Ctrl-Z.", **(campos_envio or {}))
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
            if linea.startswith("+CMGS:"):
                valor = referencia_cmgs(linea)
                if referencia is not None:
                    raise FalloPrueba("Referencia CMGS duplicada.")
                referencia = valor
                at.emitir("RX", linea)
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
    """Exige una tecnología en servicio y contrasta CPSI, operador y AcT de COPS."""
    if len(sistema) < 2 or len(operador) < 4 or not operador[2].strip():
        return False
    observada = sistema[0].lower()
    tipos_acceso = {"gsm": ("0", "1", "3"), "lte": ("7",)}
    return (sistema[1].lower() == "online" and operador[3] in tipos_acceso.get(observada, ())
            and (red in ("actual", "auto") or red == observada))


def clasificar_servicio_sms(seleccion_radio, estado_radio, operador, registro_gsm, registro_lte):
    """Devuelve disponible, pendiente o rechazado para una observación de radio y registro."""
    if not coincide_tecnologia(seleccion_radio, estado_radio, operador):
        return "pendiente"
    tecnologia_lte = estado_radio[0].lower() == "lte"
    registro_observado = registro_lte if tecnologia_lte else registro_gsm
    if registro_observado == 3:
        return "rechazado"
    if registro_observado in (1, 5):
        return "disponible"
    # Manual A76XX V1.09, §§4.2.1 y 5.2.2: el registro «sólo SMS» 6/7 se
    # informa en CREG para E-UTRAN. Aquí EPS aún puede estar en 0, 2 o 4.
    if tecnologia_lte and registro_gsm in (6, 7) and registro_lte in (0, 2, 4):
        return "disponible"
    return "pendiente"


def esperar_servicio_sms(at, segundos, red="actual"):
    """Espera registro en la tecnología solicitada. Un cambio de CNMP puede llevar tiempo."""
    limite = time.monotonic() + segundos
    while time.monotonic() < limite:
        plazo = min(10, limite - time.monotonic())
        registro_gsm = int(campos(at.dato("AT+CREG?", REGISTRO.replace("CEREG", "CREG"), segundos=plazo))[1])
        if time.monotonic() >= limite:
            break
        registro_lte = registro(at, min(10, limite - time.monotonic()))
        # Con modo fijo ya conocemos el dominio de un rechazo. En modo libre
        # el rechazo de ambos dominios también permite terminar sin más consultas.
        registro_solicitado = {"gsm": registro_gsm, "lte": registro_lte}.get(red)
        if registro_gsm == registro_lte == 3 or registro_solicitado == 3:
            estado_servicio = "rechazado"
        else:
            sistema, operador = radio(at, limite=limite)
            estado_servicio = clasificar_servicio_sms(red, sistema, operador, registro_gsm, registro_lte)
            if estado_servicio == "disponible":
                at.emitir("REGISTRO", f"Servicio celular antes de CMGS. CREG={registro_gsm}, CEREG={registro_lte}, red {sistema[0]}.",
                          cs=registro_gsm, eps=registro_lte, solicitada=red, observada=sistema[0])
                return
        if estado_servicio == "rechazado":
            raise FalloPrueba("La red rechazó el registro solicitado. El SMS no se solicitó.")
        time.sleep(max(0, min(5, limite - time.monotonic())))
    raise FalloPrueba(f"Sin registro celular compatible con la selección {red} en {segundos} s.")


def enviar_desde_modem(at, destino, texto, *, espera_registro=90, red="actual", espera_prompt=10, espera_envio=60):
    identificar(at, recuperar=False)
    with usar_red(at, red):
        return enviar_con_formato(at, destino, texto, espera_registro, red, espera_prompt, espera_envio)


def enviar_con_formato(at, destino, texto, espera_registro, red, espera_prompt=10, espera_envio=60):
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
        referencia = enviar_una_vez(at, destino, texto, espera_prompt=espera_prompt, espera_envio=espera_envio)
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


def main(argumentos=None):
    # Entrada histórica. Comparte configuración y vista previa con ensayo.py.
    from ensayo import main as ejecutar_ensayo
    return ejecutar_ensayo(argumentos, solo_sms=True)


if __name__ == "__main__":
    raise SystemExit(main())
