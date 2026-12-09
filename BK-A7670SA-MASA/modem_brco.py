"""Diagnóstico y prueba LTE con el contexto predeterminado de la SIM BRCO."""

import csv
from dataclasses import dataclass, field
import ipaddress
import time

from terminal_at import FalloPrueba

APN = "m2m.business"
REGISTRO = r"\+CEREG:\s*[0-5]\s*,\s*(?:[0-9]|10|11)(?:\s*,.*)?"
CONTEXTO = r"\+CGDCONT:\s*\d+\s*,.*"
AUTENTICACION = r"\+CGAUTH:\s*\d+\s*,\s*\d+(?:\s*,.*)?"
ACTIVACION = r"\+CGACT:\s*\d+\s*,\s*[01]"
ADJUNTO = r"\+CGATT:\s*[01]"
URL_COMPROBACION = "http://connectivitycheck.gstatic.com/generate_204"
APN_MOVISTAR = "movistar.pe"


@dataclass(frozen=True)
class Autenticacion:
    """Convención de lectura de CGAUTH: modo, usuario y contraseña."""
    modo: str | None
    usuario: str = field(default="", repr=False)
    clave: str = field(default="", repr=False)

    def comando(self):
        # En la orden de escritura SIMCom invierte el orden de usuario y contraseña.
        orden = f"AT+CGAUTH=1,{self.modo}"
        if self.modo == "0":
            return orden
        orden += f',"{self.clave}"'
        return f'{orden},"{self.usuario}"' if self.usuario else orden


SIN_AUTH = Autenticacion("0")
# Parámetros públicos del operador para el servicio de Internet de Movistar Perú.
PAP_MOVISTAR = Autenticacion("1", usuario="movistar@datos", clave="movistar")


def campos(linea):
    """Los campos AT separados por comas pueden incluir texto entre comillas."""
    return [v.strip() for v in next(csv.reader([linea.partition(":")[2]], skipinitialspace=True))]


def por_contexto(filas):
    resultado = {}
    for fila in filas:
        cid, *valores = campos(fila)
        resultado[cid] = valores
    return resultado


def funcion_radio(at):
    return campos(at.dato("AT+CFUN?", r"\+CFUN:\s*\d+"))[0]


def habilitar_radio(at):
    # El módem avisa que la SIM está lista después del OK. El segundo parámetro
    # de CFUN (reset) se omite, igual que en la nota de aplicación de SIMCom.
    at.orden("AT+CFUN=1", r"\+CPIN:\s*.*", segundos=45, fin_urc=r"\+CPIN:\s*READY")
    if funcion_radio(at) != "1":
        raise FalloPrueba("El módem no confirmó la vuelta a funcionalidad completa.")


def identificar_modem(at):
    at.orden("AT")
    at.dato("AT+CGMI", r"(?:\+CGMI:\s*)?(?:SIMCOM|SIMTECH|INCORPORATED)[\w .-]*")
    at.dato("AT+CGMM", r"(?:\+CGMM:\s*)?(?:SIMCOM[_ -]*)?A7670[\w .-]*")
    at.dato("AT+CGMR", r"(?:\+CGMR:\s*|Revision:\s*)?[\w.-]*\d[\w .-]*")


def identificar(at, recuperar):
    identificar_modem(at)
    funcion = funcion_radio(at)
    recuperada = funcion == "0" and recuperar
    if recuperada:
        habilitar_radio(at)
    elif funcion != "1":
        raise FalloPrueba(f"CFUN={funcion}. Para recuperar desde CFUN=0 usa --probar --reactivar-radio.")
    sim = campos(at.dato("AT+CPIN?", r"\+CPIN:\s*[A-Z][A-Z0-9 -]*"))[0]
    if sim != "READY":
        raise FalloPrueba(f"La SIM informa {sim}. Se requiere READY para continuar.")
    return recuperada


def radio(at, limite=None):
    def leer(orden, patron, maximo=10):
        plazo = maximo if limite is None else min(maximo, limite - time.monotonic())
        if plazo <= 0:
            raise FalloPrueba("Terminó la ventana de observación de la radio.")
        return campos(at.dato(orden, patron, segundos=plazo))

    senal = leer("AT+CSQ", r"\+CSQ:\s*\d+\s*,\s*\d+")
    sistema = leer("AT+CPSI?", r"\+CPSI:\s*[^,]+,.*")
    operador = leer("AT+COPS?", r"\+COPS:\s*\d+(?:\s*,.*)?", 15)
    at.emitir("RADIO", f"{sistema[0]} / {sistema[1]}. Operador: {operador[2] if len(operador) > 2 else 'sin identificar'}.",
              sistema=sistema[0], modo=sistema[1], rssi_csq=senal[0], ber=senal[1],
              operador=operador[2] if len(operador) > 2 else None)
    return sistema, operador


def registro(at, segundos=10):
    # Una consulta contiene <n>,<stat>. Una URC corta contiene sólo <stat>.
    return int(campos(at.dato("AT+CEREG?", REGISTRO, segundos=segundos))[1])


def perfil(at):
    contextos = por_contexto(at.orden("AT+CGDCONT?", CONTEXTO))
    auth = por_contexto(at.orden("AT+CGAUTH?", AUTENTICACION))
    definicion = contextos.get("1", [])
    tipo = definicion[0] if definicion else None
    apn = definicion[1] if len(definicion) >= 2 else None
    modo, *credenciales = auth.get("1", [None])
    autenticacion = SIN_AUTH if modo == "0" else Autenticacion(modo, *credenciales[:2])
    at.emitir("PERFIL", f"CID 1. Tipo {tipo}, APN {apn!r}, autenticación {modo}.",
              tipo=tipo, apn=apn, autenticacion=modo)
    return tipo, apn, autenticacion


def activos(at):
    estados = por_contexto(at.orden("AT+CGACT?", ACTIVACION))
    return [cid for cid, estado in estados.items() if estado == ["1"]]


def adjunto(at):
    return campos(at.dato("AT+CGATT?", ADJUNTO))[0] == "1"


def configurar_perfil(at, previo, reactivar, apn_solicitado, auth_solicitada=SIN_AUTH):
    """Sigue la secuencia de APN manual de SIMCom, con un solo ciclo de radio."""
    tipo, apn, auth = previo
    apn_valido = tipo in ("IP", "IPV4V6") and apn is not None and apn.lower() == apn_solicitado.lower()
    if apn_valido and auth == auth_solicitada and not reactivar:
        return
    if not apn_valido or reactivar:
        at.emitir("CONFIG", f"Se suspende la radio una vez para iniciar el registro automático con el APN {apn_solicitado!r}.",
                  apn_solicitado=apn_solicitado)
        at.orden("AT+CFUN=0", segundos=20)
        try:
            if funcion_radio(at) != "0":
                raise FalloPrueba("No se confirmó el modo de funcionalidad mínima.")
            if not apn_valido:
                at.orden(f'AT+CGDCONT=1,"IP","{apn_solicitado}"')
            habilitar_radio(at)
        except (FalloPrueba, OSError) as error:
            raise FalloPrueba(f"{error} Revisa CFUN después de cerrar la sesión.") from error
    # Nota de aplicación SIMCom 6.2: la autenticación se escribe con RF y SIM activas.
    if auth != auth_solicitada:
        at.orden(auth_solicitada.comando())
    tipo, apn, auth = perfil(at)
    if tipo not in ("IP", "IPV4V6") or apn is None or apn.lower() != apn_solicitado.lower() or auth != auth_solicitada:
        raise FalloPrueba("La lectura posterior del CID 1 difiere de la configuración solicitada.")


def esperar_registro(at, espera):
    limite = time.monotonic() + espera
    while time.monotonic() < limite:
        estado = registro(at, min(10, limite - time.monotonic()))
        if estado in (1, 5):
            at.emitir("REGISTRO", "Red propia." if estado == 1 else "Roaming.", estado=estado)
            return
        if estado not in (0, 2, 4):
            raise FalloPrueba(f"CEREG={estado}. Registro rechazado o limitado por la red.")
        time.sleep(max(0, min(5, limite - time.monotonic())))
    raise FalloPrueba(f"Sin registro EPS de datos en {espera} s.")


def validar_radio(at):
    sistema, operador = radio(at)
    if sistema[0].upper() != "LTE" or sistema[1].lower() != "online":
        raise FalloPrueba(f"Tecnología observada: {sistema[0]} / {sistema[1]}. Falta confirmar LTE en línea.")
    if len(operador) < 3 or not operador[2]:
        raise FalloPrueba("COPS no identifica al operador de servicio.")
    if len(operador) > 3 and operador[3] and operador[3] != "7":
        raise FalloPrueba(f"COPS informa AcT={operador[3]}. Se esperaba E-UTRAN (7).")


def direccion(at):
    fila = at.dato("AT+CGPADDR=1", r"\+CGPADDR:\s*1(?:\s*,.*)?")
    for valor in campos(fila)[1:]:
        try:
            ip = ipaddress.IPv4Address(valor)
        except ipaddress.AddressValueError:
            continue
        if not (ip.is_unspecified or ip.is_loopback or ip.is_multicast or ip.is_link_local or int(ip) == 0xFFFFFFFF):
            return str(ip)
    raise FalloPrueba("El CID 1 carece de una IPv4 utilizable para la prueba de datos.")


def portador_lte(at):
    """Comprueba el registro, la tecnología y el contexto en el momento de la lectura."""
    if registro(at) not in (1, 5):
        raise FalloPrueba("El módem carece de registro EPS en red propia o en roaming.")
    validar_radio(at)
    conectados = activos(at)
    if "1" not in conectados or not adjunto(at):
        raise FalloPrueba("El CID 1 o el attach de paquetes están inactivos.")
    return conectados, direccion(at)


def peticion_http(at, url=URL_COMPROBACION, conexion=20, recepcion=20):
    """Una transacción GET desde el módem. Devuelve el estado y los bytes anunciados por HTTPACTION."""
    at.orden("AT+HTTPINIT", segundos=120)
    try:
        at.orden(f'AT+HTTPPARA="URL","{url}"', segundos=120)
        at.orden(f'AT+HTTPPARA="CONNECTTO",{conexion}', segundos=120)
        at.orden(f'AT+HTTPPARA="RECVTO",{recepcion}', segundos=120)
        inicio = time.monotonic()
        # HTTPACTION devuelve primero OK. Su aviso posterior contiene el resultado del GET.
        respuesta = r"\+HTTPACTION:\s*0\s*,\s*\d{3}\s*,\s*\d+"
        # Además del máximo nominal de la orden, contempla ambas fases configuradas y el aviso final.
        limite_get = max(120, conexion + recepcion + 10)
        fila = at.dato("AT+HTTPACTION=0", respuesta, fin_urc=respuesta, segundos=limite_get)
        duracion_ms = round((time.monotonic() - inicio) * 1000)
        _, estado, longitud = map(int, campos(fila))
        at.emitir("HTTP", f"GET. Código {estado}, cuerpo de {longitud} bytes, operación de {duracion_ms} ms.",
                  estado=estado, bytes_cuerpo=longitud, duracion_operacion_ms=duracion_ms)
    finally:
        # Después de un timeout o corte, una respuesta tardía podría confirmar otra orden.
        if at.disponible:
            at.orden("AT+HTTPTERM", segundos=120)
    return estado, longitud


def validar_http(estado, longitud, esperado):
    if estado >= 600:
        raise FalloPrueba(f"El cliente HTTP de SIMCom informó el error {estado}. Falta respuesta del servidor.")
    if estado != esperado or (estado == 204 and longitud != 0):
        raise FalloPrueba(f"El GET recibió HTTP {estado} con {longitud} bytes. Se esperaba HTTP {esperado}.")


def probar_http(at, *, movistar=False, espera=90):
    """Conserva la prueba LTE del configurador original."""
    identificar(at, recuperar=False)
    previo = perfil(at)
    if movistar:
        if registro(at) == 3:
            raise FalloPrueba("La red rechazó el registro. Se detiene la configuración.")
        configurar_perfil(at, previo, False, APN_MOVISTAR, PAP_MOVISTAR)
        esperar_registro(at, espera)
    at.proteger_sesion_lte = True
    iniciales, _ = portador_lte(at)
    estado, longitud = peticion_http(at)
    finales, _ = portador_lte(at)
    validar_http(estado, longitud, 204)
    otros = sorted((set(iniciales) | set(finales)) - {"1"})
    detalle = f" Otros CID activos: {', '.join(otros)}. HTTPACTION no informa el CID utilizado." if otros else ""
    return f"Datos LTE confirmados con HTTP 204 y cuerpo vacío.{detalle}"


def ping(at, destino, tamano=32, tiempo_ms=10000):
    # Un paquete. El primer OK acepta la orden, el tipo 3 da las estadísticas.
    comando = f'AT+CPING="{destino}",1,1,{tamano},1000,{tiempo_ms},64'
    filas = at.orden(comando, r"\+CPING:\s*[123](?:\s*,.*)?", segundos=tiempo_ms / 1000 + 15,
                    fin_urc=r"\+CPING:\s*3\s*,.*")
    respuestas = [campos(f) for f in filas]
    resumen = next(r for r in respuestas if r[0] == "3")
    eco = next((r for r in respuestas if r[0] == "1" and len(r) == 5 and r[1] == str(destino)), None)
    if resumen[1:4] != ["1", "1", "0"] or eco is None or eco[2] != str(tamano):
        raise FalloPrueba(f"ICMP a {destino} sin un eco confirmado. Estadísticas enviadas/recibidas/perdidas: {resumen[1:4]}.")
    at.emitir("PING", f"Eco de {destino}. Enviado 1, recibido 1, RTT {eco[3]} ms.",
              destino=str(destino), enviados=1, recibidos=1, rtt_ms=eco[3])


def ejecutar(at, *, prueba, espera, destino, reactivar_radio=False, apn_solicitado=APN, auth_solicitada=SIN_AUTH):
    recuperada = identificar(at, reactivar_radio)
    if not prueba:
        if recuperada:
            at.dato("AT+CGAUTH=?", r"\+CGAUTH:\s*\([0-9,-]+\),\s*\([0-9,-]+\)(?:,\s*\d+)*")
        # Consulta de sólo lectura. El motivo es histórico y puede no ser la causa del estado actual.
        at.dato("AT+CEER", r"\+CEER:\s*.*")
    radio(at)
    estado_inicial = registro(at)
    previo = perfil(at)
    estaba_adjunto = adjunto(at)
    conectados = activos(at)
    if not prueba:
        if "1" in conectados:
            direccion(at)
        # Los registros de voz/GPRS y las preferencias ayudan a interpretar CEREG=0.
        # CBC es una sola muestra de la alimentación interna del módulo.
        at.dato("AT+CREG?", REGISTRO.replace("CEREG", "CREG"))
        at.dato("AT+CGREG?", REGISTRO.replace("CEREG", "CGREG"))
        at.dato("AT+CNMP?", r"\+CNMP:\s*\d+")
        at.dato("AT+CNBP?", r"\+CNBP:\s*0X[0-9A-F]+(?:\s*,\s*0X[0-9A-F]+)*")
        at.dato("AT+CBC", r"\+CBC:\s*\d+(?:\.\d+)?\s*V?")
        return f"Diagnóstico completado. CEREG={estado_inicial}, attach={int(estaba_adjunto)}, CID activos={conectados}. Tráfico sin probar."
    if estado_inicial == 3:
        raise FalloPrueba("La red rechazó el registro (CEREG=3). Se detiene el intento.")
    configurar_perfil(at, previo, reactivar_radio and not recuperada, apn_solicitado, auth_solicitada)
    # Con el APN ya definido, se observa el registro automático antes de leer el attach.
    esperar_registro(at, espera)
    at.proteger_sesion_lte = True
    conectados, ip = portador_lte(at)
    ping(at, destino)
    finales, _ = portador_lte(at)
    otros = sorted(set(conectados + finales) - {"1"})
    at.emitir("DATOS", f"Tráfico ICMP sobre LTE. IPv4 del CID 1: {ip}.", otros_cid_activos=otros)
    if otros:
        return f"Eco LTE confirmado. Había otros CID activos ({', '.join(otros)}). CPING no identifica el contexto que transportó el eco."
    return f"Datos LTE confirmados por un eco ICMP con el CID 1 activo y APN configurado {apn_solicitado!r}."
