"""Una prueba IP desde el módem sobre el portador móvil observado."""

import time

from modem_brco import (REGISTRO, activos, adjunto, campos, configurar_perfil, direccion, identificar,
                        perfil, peticion_http, ping, radio, validar_http)
from opciones_ensayo import perfil_solicitado
from red_celular import modo_actual, usar_red
from terminal_at import FalloPrueba


def red_registrada(at, seleccion, limite):
    sistema, operador = radio(at, limite=limite)
    tecnologia = sistema[0].lower()
    if tecnologia not in ("gsm", "lte") or sistema[1].lower() != "online":
        return None
    if seleccion in ("gsm", "lte") and seleccion != tecnologia:
        return None
    acceso = ("7",) if tecnologia == "lte" else ("0", "1", "3")
    if len(operador) < 4 or not operador[2] or operador[3] not in acceso:
        return None
    # CGREG es el registro de paquetes GPRS/EDGE. CEREG observa EPS en LTE.
    nombre = "CEREG" if tecnologia == "lte" else "CGREG"
    plazo = min(10, limite - time.monotonic())
    if plazo <= 0:
        raise FalloPrueba("Terminó la ventana de registro de paquetes.")
    estado = int(campos(at.dato(f"AT+{nombre}?", REGISTRO.replace("CEREG", nombre), segundos=plazo))[1])
    if estado in (1, 5):
        return tecnologia
    if estado not in (0, 2, 4):
        raise FalloPrueba(f"{nombre}={estado}. La red rechazó o limitó el servicio de datos.")
    return None


def esperar_paquetes(at, seleccion, segundos):
    limite = time.monotonic() + segundos
    while time.monotonic() < limite:
        tecnologia = red_registrada(at, seleccion, limite)
        if tecnologia:
            return tecnologia
        time.sleep(max(0, min(5, limite - time.monotonic())))
    raise FalloPrueba(f"Sin registro de paquetes para la selección {seleccion} en {segundos} s.")


def comprobar_contexto(at, *, activar_gsm=False):
    if not adjunto(at):
        raise FalloPrueba("La red no confirmó el attach de paquetes.")
    conectados = activos(at)
    if "1" not in conectados and activar_gsm:
        # El modo exclusivo 13 evita que la placa pase a LTE antes de CGACT=1,1.
        # El manual prohíbe esta activación manual del CID 1 en LTE.
        if modo_actual(at) != 13:
            raise FalloPrueba("Se requiere modo GSM exclusivo para activar manualmente el CID 1.")
        at.orden("AT+CGACT=1,1", segundos=10)
        conectados = activos(at)
    if "1" not in conectados:
        raise FalloPrueba("CID 1 inactivo. Para una activación manual en GPRS/EDGE elige RED='gsm'.")
    return conectados, direccion(at)


def ejecutar_datos(at, o):
    identificar(at, recuperar=False)
    with usar_red(at, o.red):
        previo = perfil(at)
        objetivo = perfil_solicitado(o)
        if objetivo is not None:
            apn, auth = objetivo
            configurar_perfil(at, previo, False, apn, auth)
        elif previo[0] not in ("IP", "IPV4V6"):
            raise FalloPrueba("El perfil actual del CID 1 no incluye IPv4.")
        tecnologia = esperar_paquetes(at, o.red, o.espera_registro)
        at.registro_paquetes = "CEREG" if tecnologia == "lte" else "CGREG"
        try:
            iniciales, ip = comprobar_contexto(at, activar_gsm=o.red == tecnologia == "gsm")
            if o.servicio == "ping":
                ping(at, o.destino_ping, o.bytes_ping, o.tiempo_ping_ms)
                detalle = f"Un eco ICMP de {o.bytes_ping} bytes recibido"
            else:
                estado, longitud = peticion_http(at, o.url_http, o.conexion_http, o.recepcion_http)
                detalle = f"GET HTTP {estado} con {longitud} bytes"
            if red_registrada(at, tecnologia, time.monotonic() + 30) != tecnologia:
                raise FalloPrueba("Cambió la tecnología o el registro de paquetes durante el ensayo.")
            finales, _ = comprobar_contexto(at)
            if o.servicio == "http":
                validar_http(estado, longitud, o.estado_http)
            otros = sorted((set(iniciales) | set(finales)) - {"1"})
            familia = "LTE (4G)" if tecnologia == "lte" else "GPRS/EDGE (2G)"
            at.emitir("DATOS", f"{detalle} sobre {familia}.", tecnologia=tecnologia, ipv4_cid1=ip,
                      otros_cid_activos=otros)
            aclaracion = f" Otros CID activos: {', '.join(otros)}. La orden no identifica el CID del tráfico." if otros else ""
            return f"{detalle} sobre {familia}.{aclaracion}"
        finally:
            # La restauración voluntaria de CNMP puede anunciar pérdida del registro anterior.
            at.registro_paquetes = None
