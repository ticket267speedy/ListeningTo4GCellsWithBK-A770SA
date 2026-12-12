"""Diagnóstico y prueba LTE con el contexto predeterminado de la SIM BRCO."""

import csv
from dataclasses import dataclass, field
import ipaddress
import re
import time

from terminal_at import ErrorATTransitorio, FalloPrueba

APN = "m2m.business"
REGISTRO = r"\+CEREG:\s*[0-5]\s*,\s*(?:[0-9]|10|11)(?:\s*,.*)?"
CONTEXTO = r"\+CGDCONT:\s*\d+\s*,.*"
AUTENTICACION = r"\+CGAUTH:\s*\d+\s*,\s*\d+(?:\s*,.*)?"
ACTIVACION = r"\+CGACT:\s*\d+\s*,\s*[01]"
ADJUNTO = r"\+CGATT:\s*[01]"
URL_COMPROBACION = "http://connectivitycheck.gstatic.com/generate_204"
APN_MOVISTAR = "movistar.pe"
# Política del ensayo: CFUN, su verificación y la preparación SIM comparten
# esta ventana. No es un tiempo máximo garantizado por el fabricante.
PLAZO_PREPARACION_RADIO_SIM = 45
INTERVALO_CONSULTA_SIM = 1
ESTADO_SIM = r"\+CPIN:\s*[A-Z][A-Z0-9 -]*"
# CME 14 es «SIM busy». Es un terminal explícito de CPIN?, no una ausencia
# de respuesta. Sólo esta consulta autoriza volver a observar ese estado.
ERRORES_SIM_OCUPADA = (r"\+CME ERROR:\s*(?:14|SIM busy)",)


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


def funcion_radio(at, segundos=10):
    return campos(at.dato("AT+CFUN?", r"\+CFUN:\s*\d+", segundos=segundos))[0]


def tiempo_preparacion_restante(limite, maximo=10):
    """Acota cada transacción por el mismo plazo, sin renovar la ventana."""
    restante = limite - time.monotonic()
    if restante <= 0:
        raise FalloPrueba("Se agotó la ventana de preparación de radio y SIM sin confirmar READY.")
    return min(maximo, restante)


def esperar_sim_lista(at, limite):
    """Consulta el estado; un aviso espontáneo nunca sustituye a CPIN? y OK.

    CPIN usa el mismo formato para respuesta y aviso. dato() exige una única
    coincidencia y rechaza duplicados; el protocolo no permite atribuir una
    línea aislada a su origen cuando ambos coinciden durante la consulta.
    """
    anterior = None
    while True:
        try:
            sim = campos(at.dato("AT+CPIN?", ESTADO_SIM,
                                segundos=tiempo_preparacion_restante(limite),
                                errores_transitorios=ERRORES_SIM_OCUPADA))[0]
        except ErrorATTransitorio:
            # El lector ya consumió el terminal SIM busy. No se toca el
            # buffer ni disponible; se conserva el mismo plazo de preparación.
            sim = "SIM BUSY"
        if sim == "READY":
            at.emitir("SIM", "La consulta confirmó que la SIM está lista.", estado=sim)
            return
        if sim not in ("NOT READY", "SIM NOT READY", "SIM BUSY"):
            raise FalloPrueba(f"La SIM informa {sim}. Se requiere READY para continuar; no se enviará ningún PIN ni PUK.")
        if sim != anterior:
            detalle = "SIM ocupada" if sim == "SIM BUSY" else f"SIM {sim}"
            at.emitir("ESPERA", f"{detalle}; se consultará de nuevo dentro de la misma ventana de preparación.",
                      estado=sim, intervalo_segundos=INTERVALO_CONSULTA_SIM)
            anterior = sim
        # La pausa también consume el plazo. Sólo se repiten consultas de
        # estado; nunca se reenvía CFUN ni se desbloquea una sesión AT fallida.
        restante = limite - time.monotonic()
        if restante > 0:
            time.sleep(min(INTERVALO_CONSULTA_SIM, restante))


def habilitar_radio(at):
    limite = time.monotonic() + PLAZO_PREPARACION_RADIO_SIM
    at.emitir("ESPERA", "Se habilita la radio una vez y se comprueba la preparación de la SIM.",
              plazo_segundos=PLAZO_PREPARACION_RADIO_SIM)
    # CFUN termina con OK. CPIN READY puede aparecer como URC, incluso en
    # otra interfaz: no es requisito de esta orden. Se omite el parámetro reset.
    at.orden("AT+CFUN=1", segundos=tiempo_preparacion_restante(limite, PLAZO_PREPARACION_RADIO_SIM))
    if funcion_radio(at, segundos=tiempo_preparacion_restante(limite)) != "1":
        raise FalloPrueba("El módem no confirmó la vuelta a funcionalidad completa.")
    esperar_sim_lista(at, limite)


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
    else:
        # Con la radio ya activa, permite que una SIM transitoria se prepare
        # sin cambiar CFUN. La recuperación anterior ya comprobó la SIM.
        esperar_sim_lista(at, time.monotonic() + PLAZO_PREPARACION_RADIO_SIM)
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


def activos(at, *, segundos=10):
    # Captura también las filas inválidas: filtrarlas por su contenido podría
    # convertir una respuesta corrupta en «ningún contexto activo».
    filas = at.orden("AT+CGACT?", r"\+CGACT\b.*", segundos=segundos)
    estados = {}
    if not filas:
        at.disponible = False
        raise FalloPrueba("AT+CGACT? no devolvió estados de contexto reconocibles.")
    for fila in filas:
        coincidencia = re.fullmatch(r"\+CGACT:\s*(\d+)\s*,\s*([01])", fila, re.I)
        if coincidencia is None or not 1 <= int(coincidencia[1]) <= 15:
            at.disponible = False
            raise FalloPrueba("AT+CGACT? devolvió un estado de contexto malformado.")
        cid = str(int(coincidencia[1]))
        if cid in estados:
            at.disponible = False
            raise FalloPrueba(f"AT+CGACT? repitió el CID {cid}; la respuesta es ambigua.")
        estados[cid] = coincidencia[2]
    return [cid for cid, estado in estados.items() if estado == "1"]


def adjunto(at, *, segundos=10):
    return campos(at.dato("AT+CGATT?", ADJUNTO, segundos=segundos))[0] == "1"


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


def direccion(at, *, segundos=10, permitir_pendiente=False):
    fila = at.dato("AT+CGPADDR=1", r"\+CGPADDR\b.*", segundos=segundos)
    try:
        if not re.match(r"\+CGPADDR:", fila, re.I):
            raise ValueError("Falta el separador de campos")
        valores = [valor.strip() for valor in next(csv.reader([fila.partition(":")[2]],
                                                              skipinitialspace=True, strict=True))]
        if not 1 <= len(valores) <= 3 or valores[0] != "1":
            raise ValueError("CID o número de campos inválido")
        direcciones = []
        for valor in valores[1:]:
            if not valor:
                continue  # SIMCom permite omitir la dirección aún no disponible.
            if re.fullmatch(r"[0-9A-Fa-f:.]+", valor) is None:
                raise ValueError("Formato de dirección inválido")
            direcciones.append(ipaddress.ip_address(valor))
    except (ValueError, csv.Error) as error:
        at.disponible = False
        raise FalloPrueba("AT+CGPADDR=1 devolvió una dirección o estructura malformada.") from error
    # Se valida toda la fila antes de usar una dirección: una IPv4 válida no
    # debe ocultar un segundo campo corrupto. IPv6 no prueba conectividad IPv4.
    for ip in direcciones:
        if ip.version != 4:
            continue
        if not (ip.is_unspecified or ip.is_loopback or ip.is_multicast or ip.is_link_local or int(ip) == 0xFFFFFFFF):
            return str(ip)
    if permitir_pendiente:
        return None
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
