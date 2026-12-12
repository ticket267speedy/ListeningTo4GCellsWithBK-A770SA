"""Puente local de ensayos USB. Una petición JSON por proceso, eventos JSON por stdout."""

from contextlib import ExitStack, redirect_stdout
from datetime import datetime
import json
import os
from pathlib import Path
import re
import sys
import threading
import time
from uuid import UUID

import config
from ensayo import operar, vista_previa
from evidencia import Bitacora, proteger
from modem_brco import identificar_modem
from opciones_ensayo import ErrorCampo, Opciones, validar_opciones
from sms_mock import EnvioIncierto
from sms_encoding import analizar_texto
from tanda_sms import enviar_tanda, formar_muestra, resumen_sms
from terminal_at import FalloPrueba, TerminalAT


PRIVADOS = ("destino_sms", "usuario_apn", "clave_apn")
BAUDIOS_USB = 115200
BAUDIOS_PANEL = (9600, 19200, 38400, 57600, BAUDIOS_USB, 230400, 460800, 921600)
CAMPOS = """puerto baudios servicio red espera_registro tipo_demo cantidad_sms rpm temperatura_c bateria_v
velocidad_kmh texto_demo destino_sms espera_prompt_sms espera_envio_sms perfil_datos apn_personalizado
autenticacion usuario_apn clave_apn destino_ping bytes_ping tiempo_ping_ms url_http estado_http
conexion_http recepcion_http""".split()
ESTADOS = {0: "passed", 2: "failed", 3: "uncertain"}
PAUSA_OBSERVACION = 5


def duracion_monitor():
    # La última fotografía puede tardar tres consultas de hasta 10 s, además del cierre.
    supervisor = int(os.environ.get("PANEL_TIMEOUT_SECONDS", "1200"))
    return min(900, max(1, supervisor - 35))


def escuchar_detencion(entrada, id_ensayo, detener):
    """Sólo la orden de esta sesión o el cierre de la tubería terminan el monitor."""
    try:
        for linea in entrada:
            try:
                orden = json.loads(linea)
            except (ValueError, UnicodeError):
                continue
            if orden == {"action": "stop", "id": id_ensayo}:
                break
    finally:
        detener.set()


def observar_sesion(at, log, detener, fin):
    from observacion_celdas import observar_celdas
    cantidad = 0
    ultimas = []
    while not detener.is_set() and time.monotonic() < fin:
        lectura = observar_celdas(at)
        ultimas = lectura["cells"]
        cantidad += 1
        log.emitir("CELDAS", lectura["detail"], cells=ultimas, observada=ahora())
        if not at.disponible:
            return f"Observación finalizada después de {cantidad} lectura(s). " + lectura["detail"], ultimas
        detener.wait(max(0, min(PAUSA_OBSERVACION, fin - time.monotonic())))
    motivo = "Observación detenida" if detener.is_set() else "Límite de observación alcanzado"
    if cantidad == 0:
        raise FalloPrueba(motivo + " antes de completar la primera lectura.")
    return f"{motivo}. Lecturas registradas: {cantidad}.", ultimas


def valores_iniciales():
    valores = {clave: getattr(config, clave.upper()) for clave in CAMPOS if clave != "cantidad_sms"}
    valores["cantidad_sms"] = 1
    if valores["red"] not in ("gsm", "lte"):
        valores["red"] = "lte"
    if valores["tipo_demo"] == "contador":
        valores["tipo_demo"] = "telemetria"
    valores.update(dict.fromkeys(PRIVADOS, ""))
    return valores


def opciones(valores, ejecutar=False):
    if not isinstance(valores, dict) or set(valores) - set(CAMPOS):
        raise ValueError("Hay parámetros desconocidos en el ensayo.")
    o = Opciones(**(valores_iniciales() | valores), bitacoras=config.BITACORAS, consultar_red=False, ejecutar=ejecutar)
    if o.servicio == "celdas" and "red" not in valores:
        o.red = "actual"
    if type(o.cantidad_sms) is not int or not 1 <= o.cantidad_sms <= 5:
        raise ErrorCampo("cantidad_sms", "Selecciona entre 1 y 5 SMS.")
    usa_apn_privado = o.servicio in ("ping", "http") and o.perfil_datos == "personalizado"
    if not usa_apn_privado and o.autenticacion in ("pap", "chap") and not (o.usuario_apn or o.clave_apn):
        # Los secretos del archivo local se omiten en el formulario. Este servicio no los necesita.
        o.autenticacion = "ninguna"
    validar_opciones(o, servicios=("sms", "ping", "http", "celdas"),
                     tipos_demo=("telemetria", "texto"),
                     construir_muestra=formar_muestra if o.servicio == "sms" else lambda _: "")
    if o.baudios not in BAUDIOS_PANEL:
        raise ErrorCampo("baudios", "Selecciona una velocidad del puerto ofrecida por el panel.")
    if o.servicio == "celdas" and o.red != "actual":
        raise ErrorCampo("red", "La observación de celdas conserva la red de la placa.")
    return o


def publicar(objeto):
    print(json.dumps(objeto, ensure_ascii=True, allow_nan=False), file=sys.__stdout__, flush=True)


def ahora():
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


def identificador(valor):
    if not isinstance(valor, str) or str(UUID(valor)) != valor:
        raise ValueError("Identificador de ensayo inválido.")
    return valor


def carpeta_panel():
    return Path(__file__).resolve().parent / config.BITACORAS / "panel"


def solicitud_pendiente(pendiente, evento, detalle):
    """Comparte la interpretación de confirmaciones entre sesión viva y recuperación."""
    if evento == "ENVIO_SMS":
        return "SMS"
    if evento in ("SMS_ACEPTADO", "SMS_PARTE_ACEPTADA"):
        return None
    if evento == "TX" and detalle.startswith(("AT+CPING=", "AT+HTTPACTION=")):
        return "ping" if detalle.startswith("AT+CPING=") else "GET"
    if evento == "RX" and pendiente:
        rechazo = detalle in ("ERROR", "NO CARRIER", "NO ANSWER", "BUSY", "ABORTED")
        if rechazo or detalle.startswith(("+CMS ERROR:", "+CME ERROR:")):
            return None
        if pendiente == "ping" and re.fullmatch(r"\+CPING:\s*3\s*,.*", detalle):
            return None
        if pendiente == "GET" and re.fullmatch(r"\+HTTPACTION:\s*0\s*,\s*\d{3}\s*,\s*\d+", detalle):
            return None
    return pendiente


class RegistroPanel(Bitacora):
    """Conserva las confirmaciones físicas incluso si falla el cierre del puerto."""

    def __init__(self, carpeta, id_ensayo, opciones):
        super().__init__(carpeta, id_ensayo)
        self.secretos = tuple(getattr(opciones, clave) for clave in PRIVADOS if getattr(opciones, clave))
        self.aceptacion = None
        self.sms_solicitados = opciones.cantidad_sms if opciones.servicio == "sms" else 0
        self.sms_aceptados = 0
        self.sms_indice = 0
        self.pendiente = None
        self.advertencias = []

    def emitir(self, evento, detalle, **campos):
        self.pendiente = solicitud_pendiente(self.pendiente, evento, detalle)
        if evento in ("SMS_PROGRESO", "ENVIO_SMS", "SMS_ACEPTADO"):
            self.sms_solicitados = self.sms_solicitados or 1
        if evento == "SMS_PROGRESO":
            self.sms_indice = campos["smsIndex"]
        if evento == "SMS_ACEPTADO":
            self.sms_aceptados += 1
        if self.sms_solicitados and evento in ("APERTURA", "SMS_PROGRESO", "ENVIO_SMS", "SMS_ACEPTADO", "RESULTADO"):
            campos.update(smsRequested=self.sms_solicitados, smsAccepted=self.sms_aceptados)
            if self.sms_indice:
                campos["smsIndex"] = self.sms_indice
        detalle = proteger(detalle)
        for secreto in self.secretos:
            detalle = detalle.replace(secreto, "[omitido]")
        if evento == "SMS_ACEPTADO":
            self.aceptacion = detalle
            self.pendiente = None
        if evento == "RESTAURACION_PENDIENTE":
            self.advertencias.append(detalle)
        super().emitir(evento, detalle, **campos)
        entrada = {"event": evento, "time": campos.get("observada") or ahora(), "detail": detalle}
        entrada.update({clave: campos[clave] for clave in ("smsRequested", "smsAccepted", "smsIndex") if clave in campos})
        if evento == "APERTURA":
            entrada["log"] = self.ruta.name
        if evento == "CELDAS":
            entrada["cells"] = proteger(campos["cells"])
        publicar(entrada)

    def terminar(self, codigo, detalle):
        completa = self.sms_solicitados and self.sms_aceptados == self.sms_solicitados
        if codigo and completa:
            codigo, detalle = 0, self.aceptacion + " " + detalle
        elif (codigo == 2 or codigo == 0 and self.sms_solicitados and not completa) and self.pendiente:
            codigo = 3
            detalle += f" La solicitud de {self.pendiente} pudo salir sin confirmación."
        elif codigo == 0 and self.sms_solicitados and not completa:
            codigo = 2
        if self.sms_solicitados:
            resumen = resumen_sms(self.sms_aceptados, self.sms_solicitados)
            if resumen not in detalle:
                detalle = resumen + " " + detalle
        if self.advertencias:
            detalle += " " + " ".join(self.advertencias)
        for secreto in self.secretos:
            detalle = detalle.replace(secreto, "[omitido]")
        detalle = proteger(detalle)
        self.emitir("RESULTADO", detalle, codigo_salida=codigo)
        resultado = {"status": ESTADOS[codigo], "detail": detalle, "log": self.ruta.name}
        if self.sms_solicitados:
            resultado.update(smsRequested=self.sms_solicitados, smsAccepted=self.sms_aceptados)
        return resultado


class ConexionRechazada(Exception):
    """Fallo de admisión anterior al comienzo del ensayo."""


def ocultar_datos_privados(detalle, opciones):
    """Protege también mensajes de excepciones anteriores a crear la bitácora."""
    for campo in PRIVADOS:
        secreto = getattr(opciones, campo, "")
        if secreto:
            detalle = detalle.replace(secreto, "[omitido]")
    detalle = re.sub(r'(?i)(AT\+CPIN=)[^\r\n]*', r'\1[omitido]', detalle)
    detalle = re.sub(r'\+\d{7,15}\b', '[destino omitido]', detalle)
    return proteger(detalle)


def describir_fallo(error, etapa, opciones):
    """Conserva el diagnóstico de E/S, sin publicar destinos ni credenciales."""
    if isinstance(error, EnvioIncierto) and isinstance(error.__cause__, (OSError, KeyboardInterrupt)):
        detalle = ("Envío incierto después de Ctrl-Z. " + describir_fallo(error.__cause__, etapa, opciones)
                   + " Se cierra el puerto sin repetir el envío.")
    elif isinstance(error, KeyboardInterrupt):
        detalle = f"Ejecución interrumpida por el operador durante {etapa}."
    elif isinstance(error, OSError):
        detalle = (f"Fallo de entrada/salida durante {etapa} ({type(error).__name__}): "
                   + (str(error) or "El sistema no proporcionó más detalle."))
    else:
        detalle = str(error)
    return ocultar_datos_privados(detalle, opciones)


def prueba_fisica(o, id_ensayo, *, detener=None):
    from configurador import puerto_at, seleccionar, sincronizar
    from inventario_usb import puertos

    # La bitácora permanece abierta hasta después de cerrar el puerto. La comprobación
    # del equipo y el ensayo comparten exactamente el mismo handle de pySerial.
    log = None
    previos = []
    codigo = 0
    celdas = None
    fallo_principal = None
    etapa_principal = None
    ultima_orden = None
    cierre_fallido = False
    etapa = "la selección del puerto AT"
    es_monitor = o.servicio == "celdas"
    if es_monitor:
        detener = detener if detener is not None else threading.Event()
        fin = time.monotonic() + duracion_monitor()
    with ExitStack() as recursos:
        try:
            if es_monitor and detener.is_set():
                raise ConexionRechazada("Observación detenida antes de abrir el puerto.")
            nombre = seleccionar(puertos(), o.puerto)
            etapa = "la apertura del puerto AT"
            with puerto_at(nombre, o.baudios) as puerto:
                try:
                    def emitir(evento, detalle, **campos):
                        nonlocal ultima_orden
                        if evento == "TX":
                            ultima_orden = detalle
                        if log is None:
                            previos.append((evento, detalle, campos))
                        else:
                            log.emitir(evento, detalle, **campos)

                    etapa = "la sincronización del puerto AT"
                    sincronizar(puerto)
                    at = TerminalAT(puerto, emitir)
                    etapa = "la identificación de la placa"
                    identificar_modem(at)
                    if es_monitor and detener.is_set():
                        raise ConexionRechazada("Observación detenida antes de iniciar el ensayo.")
                    etapa = "la creación de la bitácora"
                    log = recursos.enter_context(RegistroPanel(carpeta_panel(), id_ensayo, o))
                    log.emitir("APERTURA", f"Placa SIMCom A7670 identificada en {nombre} a {o.baudios} bit/s.",
                               id_ensayo=id_ensayo, servicio=o.servicio, red=o.red)
                    for evento, detalle, campos in previos:
                        log.emitir(evento, detalle, **campos)
                    etapa = "la ejecución del ensayo"
                    if es_monitor:
                        detalle, celdas = observar_sesion(at, log, detener, fin)
                    elif o.servicio == "sms":
                        detalle = enviar_tanda(at, o, advertencias=log.advertencias)
                    else:
                        detalle, _ = operar(at, o)
                except (FalloPrueba, OSError, KeyboardInterrupt, ConexionRechazada) as error:
                    # __exit__ puede fallar también; conserva primero la causa del ensayo.
                    fallo_principal, etapa_principal = error, etapa
                    raise
                finally:
                    etapa = "el cierre del puerto"
        except (FalloPrueba, OSError, KeyboardInterrupt, ConexionRechazada) as error:
            original = fallo_principal if fallo_principal is not None else error
            detalle = describir_fallo(original, etapa_principal or etapa, o)
            cierre_fallido = etapa == "el cierre del puerto" and error is not fallo_principal
            if error is not original:
                detalle += " Además, " + describir_fallo(error, "el cierre del puerto", o)
            if ultima_orden:
                detalle += " Última orden enviada: " + ocultar_datos_privados(ultima_orden, o) + "."
            if log is None:
                detalle = detalle.replace("Consulta --list-ports.", "Conecta la placa y pulsa Buscar puertos.")
                raise ConexionRechazada("No se pudo iniciar el ensayo. " + detalle) from error
            codigo = 3 if isinstance(original, EnvioIncierto) else 2
        log.emitir("CIERRE", "No se pudo confirmar el cierre del puerto serie." if cierre_fallido
                   else "Fin de la sesión del puerto serie.")
        resultado = log.terminar(codigo, detalle)
        if celdas is not None:
            resultado["cells"] = celdas
        return resultado


def leer_ensayo(ruta, *, completo=False):
    """Lee el detalle completo o un resumen acotado; tolera una última línea interrumpida."""
    fila = None
    eventos = []
    aceptacion = None
    pendiente = None
    solicitados = aceptados = 0
    with ruta.open(encoding="utf-8", errors="replace") as archivo:
        for linea in archivo:
            try:
                p = json.loads(linea)
                evento, hora, detalle = p["evento"], p["hora"], p["detalle"]
                if evento == "APERTURA":
                    fila = dict(id=p["id_ensayo"], service=p["servicio"], red=p["red"], started=hora,
                                log=ruta.name, events=eventos)
                    if p["servicio"] == "sms":
                        solicitados = p.get("smsRequested", 1)
                        if type(solicitados) is not int or not 1 <= solicitados <= 5:
                            solicitados = 1
                if fila is None:
                    continue
                entrada = dict(event=evento, time=hora, detail=detalle)
                entrada.update({clave: p[clave] for clave in ("smsRequested", "smsAccepted", "smsIndex") if clave in p})
                if p.get("transitorio") is True:
                    entrada["transient"] = True
                eventos.append(entrada)
                if not completo and len(eventos) > 250:
                    del eventos[0]
                if evento == "SMS_ACEPTADO":
                    aceptacion = detalle
                    aceptados += 1
                if evento in ("ENVIO_SMS", "SMS_ACEPTADO"):
                    solicitados = solicitados or 1  # Compatibilidad con bitácoras anteriores.
                pendiente = solicitud_pendiente(pendiente, evento, detalle)
                if solicitados:
                    fila.update(smsRequested=solicitados, smsAccepted=aceptados)
                if evento == "RESULTADO":
                    fila.update(status=ESTADOS[p["codigo_salida"]], detail=detalle, finished=hora)
                if evento == "CELDAS" and isinstance(p.get("cells"), list):
                    fila["cells"] = p["cells"]
                    fila["observedAt"] = p.get("observada") or hora
                    fila["observationCount"] = fila.get("observationCount", 0) + 1
                    recientes = fila.setdefault("observations", [])
                    recientes.append(dict(time=fila["observedAt"], detail=detalle, cells=p["cells"]))
                    if not completo and len(recientes) > 20:
                        del recientes[0]
            except (ValueError, KeyError, TypeError):
                continue
    if fila and "finished" not in fila:
        completa = solicitados and aceptados == solicitados
        estado = "passed" if completa else "uncertain" if pendiente else "failed"
        detalle = ((resumen_sms(aceptados, solicitados) if solicitados else "Se interrumpió la sesión.")
                   + " Falta el registro final de cierre.")
        if pendiente:
            detalle += f" La solicitud de {pendiente} pudo salir sin confirmación."
        if completa and aceptacion:
            detalle += " " + aceptacion
        fila.update(status=estado, detail=detalle, finished=eventos[-1]["time"])
    return fila


def historial():
    filas = []
    for ruta in sorted(carpeta_panel().glob("*.jsonl"), reverse=True):
        fila = leer_ensayo(ruta)
        if fila:
            filas.append(fila)
            if len(filas) == 20:
                break
    return {"history": filas}


def completar_log(peticion):
    # El supervisor llama después de terminar el hijo del ensayo. Una segunda llamada es inocua.
    id_ensayo = identificador(peticion["id"])
    codigo = {estado: valor for valor, estado in ESTADOS.items()}[peticion["status"]]
    ruta = next(carpeta_panel().glob(f"*_{id_ensayo}.jsonl"), None)
    if ruta is None:
        raise OSError("Falta el archivo del ensayo iniciado.")
    fila = leer_ensayo(ruta)
    if fila and not any(e["event"] == "RESULTADO" for e in fila["events"]):
        with ruta.open("rb+") as archivo:
            registro = dict(hora=ahora(), evento="RESULTADO", detalle=proteger(peticion["detail"]), codigo_salida=codigo)
            if "smsRequested" in fila:
                # La evidencia durable decide si la tanda terminó o quedó parcial.
                registro.update(smsRequested=fila["smsRequested"], smsAccepted=fila["smsAccepted"],
                                codigo_salida={estado: valor for valor, estado in ESTADOS.items()}[fila["status"]])
                if (peticion["status"] != fila["status"] or peticion.get("smsAccepted") != fila["smsAccepted"]
                        or peticion.get("smsRequested") != fila["smsRequested"]):
                    registro["detalle"] = fila["detail"]
                resumen = resumen_sms(fila["smsAccepted"], fila["smsRequested"])
                if resumen not in registro["detalle"]:
                    registro["detalle"] = resumen + " " + registro["detalle"]
            archivo.seek(-1, os.SEEK_END)
            if archivo.read(1) != b"\n":
                archivo.write(b"\n")
            archivo.write((json.dumps(registro, ensure_ascii=False) + "\n").encode("utf-8"))
    final = leer_ensayo(ruta)
    return {clave: final[clave] for clave in ("status", "detail", "log", "smsRequested", "smsAccepted")
            if clave in final}


def atender(peticion, *, detener=None):
    accion = peticion["action"]
    if "mode" in peticion:
        raise ValueError("Parámetro de ensayo desconocido.")
    if accion == "defaults":
        iniciales = valores_iniciales()
        if type(iniciales["baudios"]) is not int or iniciales["baudios"] not in BAUDIOS_PANEL:
            admitidas = ", ".join(map(str, BAUDIOS_PANEL))
            raise ValueError(f"Corrige BAUDIOS en config.py. Las velocidades del panel son {admitidas}.")
        return {"options": iniciales, "baudRates": list(BAUDIOS_PANEL)}
    if accion == "ports":
        from inventario_usb import puertos
        return {"ports": puertos()}
    if accion == "history":
        return historial()
    if accion in ("history_page", "history_detail"):
        from historial_panel import listar_historial, obtener_ensayo
        activo = peticion.get("activeId")
        if accion == "history_page":
            return listar_historial(carpeta_panel(), leer_ensayo, peticion["page"], peticion["size"], activo)
        return obtener_ensayo(carpeta_panel(), lambda ruta: leer_ensayo(ruta, completo=True),
                              identificador(peticion["id"]), activo)
    if accion == "finish":
        return completar_log(peticion)
    if accion not in ("preview", "run"):
        raise ValueError("Acción de ensayo desconocida.")
    o = opciones(peticion["options"], ejecutar=accion == "run")
    if accion == "preview":
        listo = o.servicio != "sms" or bool(o.destino_sms)
        previa = vista_previa(o) if o.servicio != "celdas" else (
            f"Monitor de celdas en el puerto {o.puerto or 'automático'}, {o.baudios} baud. "
            f"Pausa de {PAUSA_OBSERVACION} s después de cada lectura. Se inician lecturas durante un máximo "
            f"de {duracion_monitor()} s. Al detener, se completa la lectura pendiente (hasta 30 s).")
        if o.servicio == "sms":
            plan = analizar_texto(o.muestra)
            tanda = "1 mensaje SMS." if o.cantidad_sms == 1 else f"{o.cantidad_sms} mensajes SMS con el mismo contenido."
            if len(plan.partes) > 1:
                tanda += f" Cada mensaje ocupa {len(plan.partes)} partes SMS. Total: {o.cantidad_sms * len(plan.partes)} partes."
            previa = f"{tanda}\n{len(o.muestra)} caracteres.\n\n{o.muestra}"
        resultado = {"preview": previa, "executable": listo,
                "reason": "" if listo else "Introduce el número autorizado para ejecutar este SMS.",
                "options": {clave: getattr(o, clave) for clave in CAMPOS if clave not in PRIVADOS}}
        if o.servicio == "sms":
            resultado.update(plan.resumen())
        return resultado
    return prueba_fisica(o, identificador(peticion["id"]), detener=detener)


def main():
    try:
        # Un lector sin búfer evita consumir anticipadamente el stop junto a la primera línea.
        entrada = open(sys.stdin.fileno(), "rb", buffering=0, closefd=False)
        peticion = json.loads(entrada.readline())
        if not isinstance(peticion, dict):
            raise ValueError("Se requiere una orden JSON.")
        detener = None
        valores = peticion.get("options")
        if peticion.get("action") == "run" and isinstance(valores, dict) and valores.get("servicio") == "celdas":
            detener = threading.Event()
            threading.Thread(target=escuchar_detencion, args=(entrada, peticion.get("id"), detener), daemon=True).start()
        with open(os.devnull, "w") as silencio, redirect_stdout(silencio):
            publicar({"result": atender(peticion, detener=detener)})
    except FileNotFoundError:
        publicar({"error": "Ensayo no encontrado.", "code": 404})
    except (SystemExit, ModuleNotFoundError):
        publicar({"error": "Instala pySerial en el intérprete usado por el panel.", "code": 503})
    except ConexionRechazada as error:
        publicar({"error": str(error), "code": 422})
    except (KeyError, ValueError, TypeError, OverflowError) as error:
        detalle = str(error) if isinstance(error, ValueError) and not isinstance(error, json.JSONDecodeError) else ""
        respuesta = {"error": detalle or "Parámetros del ensayo inválidos.", "code": 400}
        if getattr(error, "campo", None) in CAMPOS:
            respuesta["field"] = error.campo
        publicar(respuesta)
    except Exception:
        publicar({"error": "El controlador terminó sin un resultado verificable.", "code": 502})


if __name__ == "__main__":
    main()
