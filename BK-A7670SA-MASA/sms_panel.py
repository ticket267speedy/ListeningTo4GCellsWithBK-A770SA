"""Transporte PDU del panel: una aceptación lógica después de todas las partes."""

from modem_brco import identificar
from red_celular import usar_red
from sms_encoding import codificar_sms
from sms_mock import enviar_cmgs, esperar_servicio_sms
from terminal_at import FalloPrueba


def formato_pdu(at):
    return at.dato("AT+CMGF?", r"\+CMGF:\s*[01]").partition(":")[2].strip()


def enviar_desde_modem(at, destino, texto, *, referencia_concatenacion=0, espera_registro=90,
                       red="actual", espera_prompt=10, espera_envio=60):
    # Preparación pura: nada del contenido escrito puede convertirse en una orden AT.
    partes = codificar_sms(destino, texto, referencia=referencia_concatenacion)
    identificar(at, recuperar=False)
    with usar_red(at, red):
        anterior = formato_pdu(at)
        restaurar = anterior != "0"
        referencias = []
        try:
            if restaurar:
                at.orden("AT+CMGF=0")
            if formato_pdu(at) != "0":
                raise FalloPrueba("El módem no confirmó el modo PDU para SMS.")
            esperar_servicio_sms(at, espera_registro, red)
            for parte in partes:
                campos = {"smsPartIndex": parte.indice, "smsParts": parte.total}
                at.emitir("SMS_PARTE_PROGRESO", f"Parte {parte.indice} de {parte.total}: preparando el envío.", **campos)
                comando = f"AT+CMGS={parte.longitud_tpdu}"
                referencia = enviar_cmgs(at, comando, parte.hexadecimal.encode("ascii"),
                                         cabecera_publica=comando, campos_envio=campos,
                                         espera_prompt=espera_prompt, espera_envio=espera_envio)
                referencias.append(referencia)
                at.emitir("SMS_PARTE_ACEPTADA", f"Parte {parte.indice} de {parte.total}: aceptada por la red. "
                          f"Referencia {referencia}.", referencia=referencia, **campos)
            at.emitir("SMS_ACEPTADO", f"La red aceptó el mensaje completo ({len(partes)} parte(s)). "
                      "Recepción pendiente de confirmar.", referencias=referencias, smsParts=len(partes))
        finally:
            if restaurar and at.disponible:
                try:
                    at.orden(f"AT+CMGF={anterior}")
                    if formato_pdu(at) != anterior:
                        raise FalloPrueba("El módem no confirmó la restauración de CMGF.")
                    restaurar = False
                except (FalloPrueba, OSError, KeyboardInterrupt):
                    pass
            if restaurar:
                at.emitir("RESTAURACION_PENDIENTE", "Revisar el ajuste CMGF en una sesión nueva.")
    return tuple(referencias)
