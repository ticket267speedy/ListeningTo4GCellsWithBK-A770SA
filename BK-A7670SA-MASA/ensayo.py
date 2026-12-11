"""Ejecuta una muestra del servicio editado en config.py. Sin bandera de ejecución sólo imprime la vista previa."""

from urllib.parse import urlsplit

from ensayo_datos import ejecutar_datos
from evidencia import Bitacora
from modem_brco import identificar_modem, radio
from opciones_ensayo import cargar
from red_celular import consultar_preferencia
from sms_mock import EnvioIncierto, enviar_desde_modem
from terminal_at import FalloPrueba, TerminalAT


def vista_previa(o):
    cabecera = f"Servicio {o.servicio}, red {o.red}, puerto {o.puerto or 'automático'}, {o.baudios} bit/s."
    if o.servicio == "sms":
        estado = "configurado, oculto" if o.destino_sms else "vacío"
        return f"{cabecera} Destino SMS {estado}. {len(o.muestra)} septetos.\n{o.muestra}"
    if o.servicio == "ping":
        accion = f"Un eco a {o.destino_ping} con {o.bytes_ping} bytes. Espera de eco {o.tiempo_ping_ms} ms."
    else:
        accion = f"Un GET al servidor {urlsplit(o.url_http).hostname}. Estado esperado {o.estado_http}."
    return f"{cabecera} Perfil de datos {o.perfil_datos}. {accion}"


def operar(at, o):
    """Ejecuta el servicio sobre la sesión AT ya abierta y entrega su resultado y referencia SMS."""
    if o.consultar_red:
        identificar_modem(at)
        consultar_preferencia(at)
        radio(at)
        return "Consulta de generación completada.", None
    if o.servicio == "sms":
        referencia = enviar_desde_modem(at, o.destino_sms, o.muestra, red=o.red,
                                       espera_registro=o.espera_registro, espera_prompt=o.espera_prompt_sms,
                                       espera_envio=o.espera_envio_sms)
        return f"SMS aceptado por la red, referencia {referencia}. Recepción pendiente de confirmar.", referencia
    return ejecutar_datos(at, o), None


def abrir_y_ejecutar(o):
    # La vista previa se puede usar incluso sin pySerial ni controlador USB instalado.
    from configurador import puerto_at, seleccionar, sincronizar
    from inventario_usb import puertos

    with Bitacora(o.bitacoras, "red" if o.consultar_red else o.servicio) as log:
        referencia = None
        abierto = False
        codigo = 0
        try:
            nombre = seleccionar(puertos(), o.puerto)
            with puerto_at(nombre, o.baudios) as puerto:
                abierto = True
                log.emitir("APERTURA", f"{nombre} a {o.baudios} bit/s, 8N1.")
                sincronizar(puerto)
                at = TerminalAT(puerto, log.emitir)
                resultado, referencia = operar(at, o)
        except (FalloPrueba, OSError, KeyboardInterrupt) as error:
            if referencia is not None:
                resultado = f"SMS aceptado por la red, referencia {referencia}. Falló el cierre del puerto."
            else:
                codigo = 3 if isinstance(error, EnvioIncierto) else 2
                resultado = str(error) or "Ejecución interrumpida."
        if abierto:
            log.emitir("CIERRE", "Fin de la sesión del puerto serie.")
        log.emitir("RESULTADO", resultado, codigo_salida=codigo)
        print(f"Bitácora: {log.ruta.resolve()}")
        return codigo


def main(argumentos=None, *, solo_sms=False):
    o = cargar(argumentos, solo_sms=solo_sms)
    if not o.consultar_red:
        print(vista_previa(o))
    if not (o.ejecutar or o.consultar_red):
        print("Vista previa local.")
        return 0
    try:
        return abrir_y_ejecutar(o)
    except OSError as error:
        print(f"No se pudo escribir la bitácora del ensayo ({type(error).__name__}).")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
