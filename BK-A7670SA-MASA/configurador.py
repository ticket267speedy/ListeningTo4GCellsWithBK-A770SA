"""Punto de entrada para inventariar, diagnosticar o probar el BK-A7670SA-MASA por USB."""

import argparse
import ipaddress
from pathlib import Path
import re
import subprocess
import sys
import time

try:
    import serial
    from inventario_usb import interfaces_usb, puertos
except ModuleNotFoundError as error:
    if error.name != "serial":
        raise
    raise SystemExit("Instala pySerial desde esta carpeta: py -m pip install -r requirements.txt")

from evidencia import Bitacora
from modem_brco import APN, APN_MOVISTAR, PAP_MOVISTAR, SIN_AUTH, ejecutar, identificar, perfil, probar_http
from terminal_at import FalloPrueba, TerminalAT


def argumentos():
    parser = argparse.ArgumentParser(description=__doc__)
    modos = parser.add_mutually_exclusive_group()
    modos.add_argument("--list-ports", "--listar", dest="modo", action="store_const", const="inventario",
                       help="muestra puertos e interfaces USB sin abrirlos (predeterminado)")
    modos.add_argument("--diagnostico", dest="modo", action="store_const", const="diagnostico",
                       help="consulta módem, SIM, red y contexto")
    modos.add_argument("--probar", dest="modo", action="store_const", const="prueba",
                       help="configura el CID 1 BRCO si hace falta y prueba un eco ICMP por LTE")
    modos.add_argument("--probar-http", dest="modo", action="store_const", const="http",
                       help="prueba un GET por LTE usando el perfil activo de la SIM")
    modos.add_argument("--vigilar-usb", type=int, metavar="SEG",
                       help="observa durante 1 a 60 s si aparece o desaparece el puerto AT, sin abrirlo")
    modos.add_argument("--reiniciar", dest="modo", action="store_const", const="reinicio",
                       help="solicita un reinicio completo del módem una sola vez y conserva el APN")
    parser.set_defaults(modo="inventario")
    parser.add_argument("--puerto", "--port", help="puerto AT identificado, p. ej. COM12")
    parser.add_argument("--reactivar-radio", action="store_true",
                        help="en diagnóstico recupera CFUN=0; en prueba inicia una vez el registro automático")
    perfiles = parser.add_mutually_exclusive_group()
    perfiles.add_argument("--apn", help="APN sin autenticación para --probar (BRCO por defecto). --apn= solicita APN vacío")
    perfiles.add_argument("--movistar-pe", action="store_true", help="configura en CID 1 el perfil público de Movistar Perú con PAP")
    parser.add_argument("--espera-registro", type=int, default=90, metavar="SEG",
                        help="plazo de observación del registro (1 a 300 s, predeterminado 90)")
    parser.add_argument("--destino", type=ipaddress.IPv4Address, default=ipaddress.IPv4Address("1.1.1.1"),
                        help="IPv4 de prueba para el único ping (predeterminado 1.1.1.1)")
    parser.add_argument("--bitacoras", type=Path, default=Path(__file__).resolve().parent / "bitacoras",
                        help="carpeta donde guardar los archivos JSONL")
    args = parser.parse_args()
    if args.vigilar_usb is not None:
        if not 1 <= args.vigilar_usb <= 60:
            parser.error("--vigilar-usb requiere un entero entre 1 y 60")
        args.modo = "vigilancia"
    if args.apn is not None and args.modo != "prueba":
        parser.error("--apn se aplica con --probar")
    if args.movistar_pe and args.modo not in ("prueba", "http"):
        parser.error("--movistar-pe se aplica con --probar o --probar-http")
    if args.apn is None:
        args.apn = APN_MOVISTAR if args.movistar_pe else APN
    etiqueta = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    if args.apn and (len(args.apn) > 100 or not re.fullmatch(etiqueta + rf"(?:\.{etiqueta})*", args.apn)):
        parser.error("--apn requiere un nombre de red válido o un valor vacío")
    if args.reactivar_radio and args.modo not in ("prueba", "diagnostico"):
        parser.error("--reactivar-radio requiere --probar o --diagnostico")
    if not 1 <= args.espera_registro <= 300:
        parser.error("--espera-registro requiere un entero entre 1 y 300")
    if args.destino.is_unspecified or args.destino.is_loopback or args.destino.is_multicast or int(args.destino) == 0xFFFFFFFF:
        parser.error("--destino requiere una IPv4 unicast accesible desde el APN")
    return args


def seleccionar(lista, solicitado):
    candidatos = [p["puerto"] for p in lista if p["candidato_at"]]
    if solicitado:
        candidatos = [p for p in candidatos if p.casefold() == solicitado.casefold()]
    if not candidatos:
        raise FalloPrueba("No se detectó un puerto AT SIMCom compatible con la selección. Actualiza el inventario de puertos y revisa la conexión USB de la placa.")
    if len(candidatos) > 1:
        raise FalloPrueba(f"Hay varios puertos AT candidatos: {', '.join(candidatos)}. Selecciona el puerto de la placa que deseas probar.")
    return candidatos[0]


def sincronizar(puerto):
    """Descarta sólo el arranque previo a la primera orden. Exige silencio de 300 ms."""
    puerto.reset_input_buffer()
    inicio = time.monotonic()
    silencio_desde = inicio
    while time.monotonic() - inicio < 3:
        pendientes = puerto.in_waiting
        if pendientes:
            puerto.read(min(pendientes, 1024))
            silencio_desde = time.monotonic()
        elif time.monotonic() - silencio_desde >= 0.3:
            return
        time.sleep(0.02)
    raise FalloPrueba("El puerto no alcanzó una pausa inicial para sincronizar AT.")


def puerto_at(nombre, baudios=115200):
    """Prepara 115200, 8N1 y los tiempos finitos antes de abrir el puerto con «with»."""
    puerto = serial.Serial(port=None, baudrate=baudios, timeout=0.1, write_timeout=2)
    puerto.dtr = False
    puerto.rts = False
    puerto.port = nombre
    return puerto


def inventariar(log):
    lista = puertos()
    log.emitir("COM", f"{len(lista)} puertos COM.", puertos=lista)
    for p in lista:
        log.emitir("PUERTO", f"{p['puerto']}  {p['descripcion']}  VID:PID {p['vid_pid']}  AT: {p['candidato_at']}")
    try:
        usb = interfaces_usb()
        if usb is not None:
            log.emitir("USB", f"{len(usb)} interfaces USB presentes.", interfaces=usb)
            for interfaz in usb:
                if "VID_" in interfaz["interfaz"]:
                    log.emitir("INTERFAZ", f"{interfaz['interfaz']}  {interfaz['descripcion']}")
    except (OSError, subprocess.SubprocessError) as error:
        log.emitir("USB", f"Inventario adicional de PnPUtil no disponible ({type(error).__name__}).")
    return lista


def vigilar_usb(log, segundos, solicitado):
    """Muestrea la presencia del puerto. Un corte más breve que el intervalo puede pasar inadvertido."""
    limite = time.monotonic() + segundos
    anterior = None
    cambios = 0
    muestras = 0
    falto = False
    while True:
        presentes = [p["puerto"] for p in puertos() if p["candidato_at"]
                     and (not solicitado or p["puerto"].casefold() == solicitado.casefold())]
        muestras += 1
        if presentes != anterior:
            log.emitir("PRESENCIA", f"Puertos AT observados: {presentes}.", puertos=presentes)
            cambios += int(anterior is not None)
            anterior = presentes
        if not presentes:
            falto = True
        restante = limite - time.monotonic()
        if restante <= 0:
            break
        time.sleep(min(0.25, restante))
    log.emitir("VIGILANCIA", f"{muestras} muestras en {segundos} s. Cambios observados: {cambios}.",
               muestras=muestras, cambios=cambios, segundos=segundos)
    if falto or cambios:
        raise FalloPrueba("El puerto AT faltó o cambió durante la observación USB.")
    return "Presencia continua del puerto AT en las muestras. Ningún puerto abierto."


def observar_reinicio(log, nombre):
    """Tras cerrar el puerto, observa la desaparición y el regreso del COM hasta 45 s."""
    limite = time.monotonic() + 45
    salio = False
    while time.monotonic() < limite:
        disponible = any(p["puerto"] == nombre and p["candidato_at"] for p in puertos())
        if not disponible and not salio:
            log.emitir("USB", f"{nombre} desapareció después de solicitar el reinicio.")
            salio = True
        if disponible and salio:
            log.emitir("USB", f"Windows volvió a enumerar {nombre}.")
            return True
        time.sleep(0.25)
    return False


def main():
    args = argumentos()
    with Bitacora(args.bitacoras, args.modo) as log:
        log.emitir("INICIO", f"BK-A7670SA-MASA por USB. Modo {args.modo}.",
                   python=sys.version.split()[0], pyserial=serial.VERSION)
        at = None
        abierto = False
        reinicio_solicitado = False
        codigo = 0
        try:
            if args.modo == "vigilancia":
                resultado = vigilar_usb(log, args.vigilar_usb, args.puerto)
            else:
                lista = inventariar(log)
                resultado = "Inventario de lectura completado."
            if args.modo in ("diagnostico", "prueba", "http", "reinicio"):
                nombre = seleccionar(lista, args.puerto)
                with puerto_at(nombre) as puerto:
                    abierto = True
                    log.emitir("APERTURA", f"{nombre} a 115200, 8N1, sin control de flujo.")
                    sincronizar(puerto)
                    at = TerminalAT(puerto, log.emitir)
                    if args.modo == "http":
                        resultado = probar_http(at, movistar=args.movistar_pe, espera=args.espera_registro)
                    elif args.modo == "reinicio":
                        identificar(at, recuperar=False)
                        perfil(at)
                        reinicio_solicitado = True
                        at.orden("AT+CFUN=1,1", segundos=15)
                        resultado = "El módem aceptó el reinicio."
                    else:
                        resultado = ejecutar(at, prueba=args.modo == "prueba",
                                             espera=args.espera_registro, destino=args.destino,
                                             reactivar_radio=args.reactivar_radio, apn_solicitado=args.apn,
                                             auth_solicitada=PAP_MOVISTAR if args.movistar_pe else SIN_AUTH)
        except (FalloPrueba, OSError) as error:
            resultado = str(error)
            codigo = 2
        except KeyboardInterrupt:
            resultado = "Ejecución interrumpida por el operador."
            codigo = 130
        if abierto:
            log.emitir("CIERRE", "Puerto serie cerrado.")
        if reinicio_solicitado and codigo != 130:
            try:
                if observar_reinicio(log, nombre):
                    resultado += f" {nombre} desapareció y regresó."
                else:
                    resultado += f" No se observó la reenumeración completa de {nombre} en 45 s."
            except (OSError, KeyboardInterrupt):
                resultado += " Observación de la reenumeración interrumpida."
                codigo = 2
        log.emitir("RESULTADO", resultado, codigo_salida=codigo, puertos_abiertos=int(abierto),
                   comandos_at=at.total_enviadas if at else 0)
        print(f"Bitácora: {log.ruta.resolve()}")
        return codigo


if __name__ == "__main__":
    raise SystemExit(main())
