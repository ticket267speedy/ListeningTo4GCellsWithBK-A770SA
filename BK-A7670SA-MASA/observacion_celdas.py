"""Observación puntual de la radio propia, sin elegir operador ni transmitir una muestra.

Referencias: A76XX AT Command Manual V1.09 (CPSI, COPS) y CNETCI
Application Note V1.01. Las medidas conservan el código y la consulta de origen:
su escala no es intercambiable entre CPSI y CNETCI. No se autentican estaciones.
"""

import csv
import re

from terminal_at import FalloPrueba


def entero(valor, maximo, *, hexadecimal=False):
    """Un identificador ausente, negativo o fuera del rango no se inventa."""
    try:
        texto = str(valor).strip()
        base = 16 if hexadecimal or texto.lower().startswith("0x") else 10
        numero = int(texto, base)
        return numero if 0 <= numero <= maximo else None
    except (ValueError, TypeError):
        return None


def plmn(valor):
    """Conserva los ceros iniciales y distingue un MNC de dos o tres dígitos."""
    valor = str(valor).strip()
    if re.fullmatch(r"\d{3}-\d{2,3}", valor) and not valor.startswith("000-"):
        return valor
    return None


def celda(rol, tecnologia, red=None):
    return dict(role=rol, operator=None, technology=tecnologia, plmn=plmn(red),
                tac=None, tai=None, eci=None, pci=None, earfcn=None, rsrp=None, rsrq=None)


def completar_tai(fila):
    # TAI pertenece al área de seguimiento. No es la identidad global de una celda.
    if fila["technology"] == "LTE" and fila["plmn"] and fila["tac"] is not None:
        fila["tai"] = f'{fila["plmn"]}:{fila["tac"]}'
    return fila


def medida(valor, origen, campo):
    """No asigna unidades a códigos crudos ni presenta 255 como una medida válida."""
    # CNETCI documenta un índice cuantizado; CPSI conserva su código crudo 0–254.
    maximo = {"rsrp": 97, "rsrq": 34}[campo] if origen == "CNETCI" else 254
    numero = entero(valor, maximo)
    return f"{numero} ({origen})" if numero is not None else None


def interpretar_cpsi(linea):
    campos = next(csv.reader([linea.split(":", 1)[1]], skipinitialspace=True))
    campos = [campo.strip() for campo in campos]
    tecnologia = campos[0].upper()
    if tecnologia == "NO SERVICE":
        return None
    if tecnologia not in ("LTE", "GSM", "WCDMA"):
        raise FalloPrueba("CPSI devolvió una tecnología no reconocida; se conserva la respuesta en la bitácora.")
    if len(campos) < 5:
        raise FalloPrueba("CPSI no devolvió una identidad de celda completa.")
    fila = celda("Actual · CPSI", tecnologia, campos[2])
    fila["operationMode"] = campos[1]
    if tecnologia == "LTE":
        if len(campos) < 14:
            raise FalloPrueba("CPSI devolvió una observación LTE incompleta.")
        fila.update(tac=entero(campos[3], 65535, hexadecimal=True),
                    eci=entero(campos[4], 268435455), pci=entero(campos[5], 503),
                    earfcn=entero(campos[7], 262143),
                    rsrq=medida(campos[10], "CPSI", "rsrq"), rsrp=medida(campos[11], "CPSI", "rsrp"))
    else:
        # GSM/UMTS usan LAC y Cell ID. No se colocan bajo títulos LTE (TAC/ECI).
        fila.update(lac=entero(campos[3], 65535, hexadecimal=True),
                    cellId=entero(campos[4], 65535 if tecnologia == "GSM" else 268435455))
    return completar_tai(fila)


def interpretar_cops(linea):
    campos = next(csv.reader([linea.split(":", 1)[1]], skipinitialspace=True))
    if len(campos) < 3 or campos[1].strip() not in ("0", "1"):
        return None  # Formato numérico no es un nombre de operador.
    nombre = campos[2].strip()
    return nombre or None


def interpretar_cnetci(lineas):
    """Admite los prefijos V1.01 y mantiene vacíos los datos que no se decodificaron."""
    roles = {"CNETCISRVINFO": "Actual · CNETCI", "CNETCIINTRAINFO": "Vecina · misma frecuencia",
             "CNETCINONINFO": "Vecina · otra frecuencia", "GSMCIINFO": "Vecina · GSM"}
    filas = []
    for linea in lineas:
        prefijo, contenido = linea.split(":", 1)
        nombre = prefijo.strip().lstrip("+").upper()
        if nombre not in roles:
            continue
        datos = {k.lower(): v.strip() for k, v in re.findall(r"([\w-]+)\s*:\s*([^,]+)", contenido)}
        if not datos:
            continue
        es_gsm = nombre == "GSMCIINFO"
        fila = celda(roles[nombre], "GSM" if es_gsm else "LTE", datos.get("mcc-mnc"))
        if es_gsm:
            fila.update(lac=entero(datos.get("lac"), 65535), cellId=entero(datos.get("cellid"), 65535))
        else:
            fila.update(tac=entero(datos.get("tac"), 65535),
                        eci=entero(datos.get("cellid"), 268435455),
                        pci=entero(datos.get("pci"), 503), earfcn=entero(datos.get("earfcn"), 262143),
                        rsrp=medida(datos.get("rsrp"), "CNETCI", "rsrp"),
                        rsrq=medida(datos.get("rsrq"), "CNETCI", "rsrq"))
        filas.append(completar_tai(fila))
    return filas


def observar_celdas(at):
    """Tres consultas acotadas; nunca reintenta ni continúa tras perder sincronización.

    Se conserva el modo CNETCI vigente. Es una fotografía de lo que el firmware
    reporta, no un barrido exhaustivo ni una lista de operadores seleccionables.
    Un rechazo explícito de CNETCI permite entregar la observación CPSI parcial;
    un timeout, reinicio o desconexión sigue siendo un fallo real del ensayo.
    """
    actual = interpretar_cpsi(at.dato("AT+CPSI?", r"\+CPSI:.*", segundos=10))
    if actual is None:
        return {"detail": "El módem informa NO SERVICE; no hay una celda actual identificada.", "cells": []}
    if actual["operationMode"].casefold() != "online":
        return {"detail": f'Radio {actual["technology"]} en estado {actual["operationMode"]}. '
                          "No se presenta esa información como una celda actual identificada.", "cells": []}
    actual["operator"] = interpretar_cops(at.dato("AT+COPS?", r"\+COPS:.*", segundos=10))
    identidad = ("plmn", "tac", "eci") if actual["technology"] == "LTE" else ("plmn", "lac", "cellId")
    identificada = all(actual.get(campo) is not None for campo in identidad)
    filas = [actual] if identificada else []
    if actual["technology"] != "LTE":
        if not identificada:
            return {"detail": f'Radio {actual["technology"]} en estado {actual["operationMode"]}, '
                              "pero la identidad de celda no está disponible: falta un PLMN o identificador válido. "
                              "La respuesta original se conserva en los eventos.", "cells": []}
        return {"detail": f'Celda {actual["technology"]} observada: LAC {actual.get("lac")}, '
                          f'Cell ID {actual.get("cellId")}. TAI y ECI no aplican a esta observación.', "cells": filas}
    patron = r"\+(?:CNETCISRVINFO|CNETCIINTRAINFO|CNETCINONINFO|GSMCIINFO|CNETCI):.*"
    try:
        respuestas = at.orden("AT+CNETCI?", patron, segundos=10)
    except FalloPrueba as error:
        # No se rehabilita TerminalAT: después de ERROR también se cierra la sesión.
        if not re.fullmatch(r"AT\+CNETCI\? terminó en (?:ERROR|\+CME ERROR:.*)\.", str(error)):
            raise
        detalle_actual = "Celda actual observada. " if identificada else "CPSI no identifica una celda actual válida. "
        return {"detail": detalle_actual + "El módem rechazó CNETCI; vecinas no disponibles. "
                          "Autenticidad no determinada.", "cells": filas}
    adicionales = interpretar_cnetci(respuestas)
    for fila in adicionales:
        # No se atribuye el operador actual a vecinas, ni siquiera por coincidir el PLMN.
        # Dos celdas 'Actual' pueden corresponder a instantes distintos de las consultas.
        identidad = ("plmn", "tac", "eci")
        if fila["role"].startswith("Actual") and all(
                actual[campo] is not None and fila[campo] == actual[campo] for campo in identidad):
            continue  # La misma celda ya está documentada por CPSI con todos sus campos.
        filas.append(fila)
    vecinas = sum(fila["role"].startswith("Vecina") for fila in filas)
    detalle_actual = "" if identificada else "CPSI no proporcionó una identidad válida de la celda actual. "
    return {"detail": f"Observación LTE completada: {vecinas} vecinas reportadas. "
                      + detalle_actual + "La lista puede ser incompleta; autenticidad no determinada.", "cells": filas}
