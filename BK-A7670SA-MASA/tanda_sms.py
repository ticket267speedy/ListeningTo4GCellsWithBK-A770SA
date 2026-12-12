"""Contenido del panel y una tanda acotada sobre la misma sesión AT admitida."""

import re
import time

from sms_mock import enviar_desde_modem
from telemetria_mock import TelemetriaMock
from terminal_at import FalloPrueba


PAUSA_SMS = 2


def formar_muestra(o):
    """Cada ensayo es independiente; el texto escrito se envía sin prefijos."""
    if not isinstance(o.texto_demo, str) or not re.fullmatch(r"[A-Za-z0-9 .=-]{1,160}", o.texto_demo):
        raise ValueError("TEXTO_DEMO requiere entre 1 y 160 caracteres: letras ASCII, números, espacios o los signos = . -.")
    telemetria = TelemetriaMock(rpm=o.rpm, temperatura_c=o.temperatura_c,
                               bateria_v=o.bateria_v, velocidad_kmh=o.velocidad_kmh)
    muestra = telemetria.a_sms(incluir_secuencia=False)
    return o.texto_demo if o.tipo_demo == "texto" else muestra


def resumen_sms(aceptados, solicitados):
    return (f"SMS aceptados por la red: {aceptados} de {solicitados}. "
            "Recepción pendiente de confirmar.")


def enviar_tanda(at, o, *, advertencias=()):
    """Una transacción probada por mensaje; ningún fallo autoriza un reintento."""
    for indice in range(1, o.cantidad_sms + 1):
        if not at.disponible:
            raise FalloPrueba("La tanda se detuvo porque la sesión AT ya no está sincronizada.")
        at.emitir("SMS_PROGRESO", f"SMS {indice} de {o.cantidad_sms}: preparando el envío.",
                  smsRequested=o.cantidad_sms, smsAccepted=indice - 1, smsIndex=indice)
        enviar_desde_modem(at, o.destino_sms, o.muestra, red=o.red,
                          espera_registro=o.espera_registro, espera_prompt=o.espera_prompt_sms,
                          espera_envio=o.espera_envio_sms)
        at.emitir("SMS_PROGRESO", f"SMS {indice} de {o.cantidad_sms}: aceptado por la red. Recepción pendiente.",
                  smsRequested=o.cantidad_sms, smsAccepted=indice, smsIndex=indice)
        if indice < o.cantidad_sms:
            if advertencias:
                raise FalloPrueba("La tanda se detuvo porque quedaron ajustes del módem pendientes de restaurar.")
            if not at.disponible:
                raise FalloPrueba("La tanda se detuvo porque la sesión AT ya no está sincronizada.")
            time.sleep(PAUSA_SMS)
    return resumen_sms(o.cantidad_sms, o.cantidad_sms)
