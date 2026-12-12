"""Una prueba IP desde el módem sobre el portador móvil observado."""

import time

from modem_brco import (REGISTRO, activos, adjunto, campos, configurar_perfil, direccion, identificar,
                        perfil, peticion_http, ping, radio, validar_http)
from opciones_ensayo import perfil_solicitado
from red_celular import modo_actual, usar_red
from terminal_at import FalloPrueba


# Campos de CPSI documentados en A76XX AT Command Manual V1.09, sección 4.2.9.
MODOS_SISTEMA = {"no service", "gsm", "wcdma", "lte"}
MODOS_OPERACION = {"unknown", "online", "offline", "factory test mode", "reset", "low power mode", "flight mode"}
ESTADOS_REGISTRO = {
    0: "Sin registro y sin búsqueda de red en curso.",
    1: "Registrado en la red propia.",
    2: "Sin registro; el módem está buscando una red.",
    3: "La red rechazó el registro en esta lectura.",
    4: "El módem informa un estado de registro desconocido.",
    5: "Registrado en otra red mediante roaming.",
}


class PreparacionPendiente(FalloPrueba):
    """Una lectura AT válida todavía no confirma el portador inicial."""

    def __init__(self, mensaje, fase="registro"):
        super().__init__(mensaje)
        self.fase = fase


def plazo_restante(limite):
    if limite is None:
        return 10
    restante = limite - time.monotonic()
    if restante <= 0:
        raise FalloPrueba("Terminó la ventana de preparación del registro y contexto IP.")
    return min(10, restante)


def consultar_registro_paquetes(at, nombre, limite):
    # Sólo consulta: no cambia el modo de notificaciones CEREG/CGREG.
    estado = int(campos(at.dato(f"AT+{nombre}?", REGISTRO.replace("CEREG", nombre),
                               segundos=plazo_restante(limite)))[1])
    descripcion = ESTADOS_REGISTRO.get(estado, "Este estado no confirma el registro de datos requerido por el ensayo.")
    at.emitir("REGISTRO", f"{nombre}={estado}. {descripcion}", dominio=nombre, estado=estado)
    return estado


def red_registrada(at, seleccion, limite, *, permitir_pendiente=False):
    sistema, operador = radio(at, limite=limite)
    if (len(sistema) < 2 or sistema[0].lower() not in MODOS_SISTEMA
            or sistema[1].lower() not in MODOS_OPERACION):
        at.disponible = False
        raise FalloPrueba("CPSI no contiene una tecnología y un estado reconocibles.")
    if (operador[0] not in ("0", "1", "2", "3", "4")
            or (len(operador) > 1 and operador[1] not in ("", "0", "1", "2"))
            or (len(operador) > 3 and operador[3] and not operador[3].isdigit())):
        at.disponible = False
        raise FalloPrueba("COPS contiene un modo, formato o acceso malformado.")
    tecnologia = sistema[0].lower()
    pendiente = None
    if tecnologia not in ("gsm", "lte") or sistema[1].lower() != "online":
        pendiente = "La radio todavía no confirma GSM o LTE en línea."
    elif seleccion in ("gsm", "lte") and seleccion != tecnologia:
        pendiente = f"La radio informa {tecnologia}; se espera la selección {seleccion}."
    else:
        acceso = ("7",) if tecnologia == "lte" else ("0", "1", "3")
        if len(operador) < 4 or not operador[2] or operador[3] not in acceso:
            pendiente = f"El operador todavía no confirma un acceso compatible con {tecnologia}."
    if pendiente:
        if permitir_pendiente:
            # NO SERVICE no permite deducir si la red está buscando o rechazó
            # el registro. Observa el dominio solicitado, o el de la radio;
            # sin una tecnología identificada, consulta ambos dentro del plazo.
            referencia = seleccion if seleccion in ("gsm", "lte") else tecnologia
            if referencia == "lte":
                nombres = ("CEREG",)
            elif referencia in ("gsm", "wcdma"):
                nombres = ("CGREG",)
            else:
                nombres = ("CEREG", "CGREG")
            estados = [f"{nombre}={consultar_registro_paquetes(at, nombre, limite)}" for nombre in nombres]
            # Un registro positivo aislado no reemplaza CPSI/COPS compatibles.
            raise PreparacionPendiente(f"{pendiente} Registro consultado: {', '.join(estados)}.")
        return None
    # CGREG es el registro de paquetes GPRS/EDGE. CEREG observa EPS en LTE.
    nombre = "CEREG" if tecnologia == "lte" else "CGREG"
    estado = consultar_registro_paquetes(at, nombre, limite)
    if estado in (1, 5):
        return tecnologia
    if permitir_pendiente:
        # El estado 3 describe el rechazo actual, no cuánto tiempo durará.
        raise PreparacionPendiente(f"{nombre}={estado}. Sin registro de paquetes compatible todavía.")
    if estado not in (0, 2, 4):
        raise FalloPrueba(f"{nombre}={estado}. La red rechazó o limitó el servicio de datos.")
    return None


def esperar_paquetes(at, seleccion, segundos):
    limite = time.monotonic() + segundos
    ultimo = "Sin registro de paquetes compatible."
    while time.monotonic() < limite:
        try:
            return red_registrada(at, seleccion, limite, permitir_pendiente=True)
        except PreparacionPendiente as error:
            ultimo = str(error)
            at.emitir("ESPERA", ultimo)
        time.sleep(max(0, min(5, limite - time.monotonic())))
    raise FalloPrueba(f"Sin registro de paquetes para la selección {seleccion} en {segundos} s. {ultimo}")


def activar_contexto_gsm(at, limite=None):
    # El modo exclusivo 13 evita que la placa pase a LTE antes de CGACT=1,1.
    # El manual prohíbe esta activación manual del CID 1 en LTE.
    if modo_actual(at, segundos=plazo_restante(limite)) != 13:
        raise FalloPrueba("Se requiere modo GSM exclusivo para activar manualmente el CID 1.")
    at.orden("AT+CGACT=1,1", segundos=plazo_restante(limite))


def comprobar_contexto(at, *, activar_gsm=False, limite=None, permitir_pendiente=False):
    def pendiente(mensaje, fase):
        if permitir_pendiente:
            raise PreparacionPendiente(mensaje, fase)
        raise FalloPrueba(mensaje)

    if not adjunto(at, segundos=plazo_restante(limite)):
        pendiente("La red no confirmó el attach de paquetes.", "attach")
    conectados = activos(at, segundos=plazo_restante(limite))
    if "1" not in conectados and activar_gsm:
        activar_contexto_gsm(at, limite)
        conectados = activos(at, segundos=plazo_restante(limite))
    if "1" not in conectados:
        pendiente("CID 1 inactivo. Para una activación manual en GPRS/EDGE elige RED='gsm'.", "cid1")
    ip = direccion(at, segundos=plazo_restante(limite), permitir_pendiente=permitir_pendiente)
    if ip is None:
        pendiente("El CID 1 carece de una IPv4 utilizable para la prueba de datos.", "ipv4")
    return conectados, ip


def preparar_datos(at, seleccion, segundos):
    """Registro, attach y contexto inicial consumen una sola ventana de espera."""
    limite = time.monotonic() + segundos
    activacion_gsm = False
    ultimo = "Sin registro de paquetes compatible."
    while time.monotonic() < limite:
        tecnologia = None
        try:
            tecnologia = red_registrada(at, seleccion, limite, permitir_pendiente=True)
            iniciales, ip = comprobar_contexto(at, limite=limite, permitir_pendiente=True)
            # El registro leído antes de esperar el contexto puede haber cambiado.
            # La consulta nueva debe confirmar la misma tecnología antes del tráfico.
            red_registrada(at, tecnologia, limite, permitir_pendiente=True)
            plazo_restante(limite)
            return tecnologia, iniciales, ip
        except PreparacionPendiente as error:
            ultimo = str(error)
            at.emitir("ESPERA", ultimo, fase=error.fase)
            if error.fase == "cid1" and seleccion == tecnologia == "gsm" and not activacion_gsm:
                activar_contexto_gsm(at, limite)
                activacion_gsm = True
        # Sólo estados válidos pendientes llegan aquí; un error AT sale sin reintento.
        time.sleep(max(0, min(5, limite - time.monotonic())))
    raise FalloPrueba(f"Sin registro y contexto IP preparados para {seleccion} en {segundos} s. {ultimo}")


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
        tecnologia, iniciales, ip = preparar_datos(at, o.red, o.espera_registro)
        at.registro_paquetes = "CEREG" if tecnologia == "lte" else "CGREG"
        try:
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
