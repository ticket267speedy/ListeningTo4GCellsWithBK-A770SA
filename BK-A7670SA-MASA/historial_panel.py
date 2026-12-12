"""Consulta paginada de bitácoras admitidas; no abre el USB ni modifica archivos."""

from pathlib import Path
from uuid import UUID


CAMPOS_RESUMEN = ("id", "service", "red", "status", "detail", "started", "finished", "log", "observationCount",
                 "smsRequested", "smsAccepted")
ESTADOS_FINALES = {"passed", "failed", "uncertain"}


def validar_id(valor):
    if not isinstance(valor, str):
        raise ValueError("Identificador de ensayo inválido.")
    try:
        valido = str(UUID(valor)) == valor
    except ValueError:
        valido = False
    if not valido:
        raise ValueError("Identificador de ensayo inválido.")
    return valor


def archivos(carpeta):
    """Sólo archivos directamente dentro de la carpeta de bitácoras del panel."""
    carpeta = Path(carpeta)
    return sorted((ruta for ruta in carpeta.glob("*.jsonl") if ruta.is_file() and not ruta.is_symlink()), reverse=True)


def admisible(fila, id_activo):
    if not isinstance(fila, dict) or fila.get("id") == id_activo:
        return False
    try:
        validar_id(fila.get("id"))
    except ValueError:
        return False
    return fila.get("status") in ESTADOS_FINALES and bool(fila.get("finished"))


def listar_historial(carpeta, lector, pagina, tamano, id_activo=None):
    """Página de resúmenes sobre todos los archivos, sin el límite del monitor reciente.

    El llamador debe mantener coherente id_activo durante la consulta o verificarlo
    de nuevo al entregar la respuesta. Las sesiones activas se consultan por /state.
    """
    if type(pagina) is not int or pagina < 1:
        raise ValueError("La página debe ser un entero mayor o igual que 1.")
    if type(tamano) is not int or not 1 <= tamano <= 50:
        raise ValueError("El tamaño de página debe ser un entero entre 1 y 50.")
    if id_activo is not None:
        validar_id(id_activo)
    inicio = (pagina - 1) * tamano
    filas = []
    total = exitosos = 0
    for ruta in archivos(carpeta):
        fila = lector(ruta)
        if not admisible(fila, id_activo):
            continue
        if inicio <= total < inicio + tamano:
            filas.append({campo: fila[campo] for campo in CAMPOS_RESUMEN if campo in fila})
        total += 1
        exitosos += fila["status"] == "passed"
    return {"page": pagina, "size": tamano, "total": total, "successfulTotal": exitosos, "rows": filas}


def obtener_ensayo(carpeta, lector, id_ensayo, id_activo=None):
    """Obtiene por UUID, nunca interpreta una ruta aportada por el navegador."""
    validar_id(id_ensayo)
    if id_activo is not None:
        validar_id(id_activo)
    if id_ensayo != id_activo:
        for ruta in archivos(carpeta):
            if not ruta.name.endswith(f"_{id_ensayo}.jsonl"):
                continue
            fila = lector(ruta)
            if admisible(fila, id_activo) and fila["id"] == id_ensayo:
                return fila
    raise FileNotFoundError("No se encontró un ensayo finalizado con ese identificador.")
