"""Inventario de puertos COM y del bus USB de Windows. No abre los puertos."""

import os
from pathlib import Path
import re
import subprocess

from serial.tools import list_ports


def puertos():
    """Expone sólo campos que identifican el puerto y su función, sin número de serie."""
    resultado = []
    for p in sorted(list_ports.comports()):
        descripcion = p.description or ""
        funcion = p.interface or ""
        fabricante = p.manufacturer or ""
        nombre = " ".join((descripcion, funcion, fabricante))
        simcom = p.vid == 0x1E0E or re.search(r"simcom|simtech|a7670", nombre, re.I)
        es_at = bool(simcom and re.search(r"\bAT\b", descripcion + " " + funcion, re.I))
        resultado.append(dict(puerto=p.device, descripcion=descripcion, funcion=funcion,
                              vid_pid=f"{p.vid:04X}:{p.pid:04X}" if p.vid is not None and p.pid is not None else "",
                              candidato_at=es_at))
    return resultado


def interfaces_usb():
    """Lee PnPUtil del sistema. Conserva sólo VID/PID/MI y descripción, nunca la instancia."""
    if os.name != "nt":
        return None
    utilidad = Path(os.environ["SystemRoot"]) / "System32" / "pnputil.exe"
    salida = subprocess.run([str(utilidad), "/enum-devices", "/connected", "/bus", "USB"],
                            capture_output=True, check=True, timeout=12)
    # PnPUtil de Windows 11 usa la página de códigos ANSI al redirigir la salida.
    bloques = re.split(r"\n\s*\n", salida.stdout.decode("mbcs", errors="replace").replace("\r", ""))
    resultado = []
    for bloque in bloques:
        datos = bloque.splitlines()
        if not datos:
            continue
        interfaz = re.search(r"USB\\([\w&-]+)\\", datos[0], re.I)
        if interfaz:
            descripcion = datos[1].partition(":")[2].strip() if len(datos) > 1 else ""
            resultado.append(dict(interfaz=interfaz[1], descripcion=descripcion))
    return resultado
