"""Selección temporal de radio en el A7670SA. Las órdenes CNMP guardan el modo en el módem."""

from contextlib import contextmanager

from terminal_at import FalloPrueba


MODOS = {"auto": 2, "gsm": 13, "lte": 38}


def modo_actual(at, *, segundos=10):
    fila = at.dato("AT+CNMP?", r"\+CNMP:\s*\d{1,3}", segundos=segundos)
    return int(fila.partition(":")[2])


def consultar_preferencia(at):
    """Lee la lista del propio firmware y el modo preferido que está guardado."""
    fila = at.dato("AT+CNMP=?", r"\+CNMP:\s*\(\s*\d{1,3}(?:\s*,\s*\d{1,3})*\s*\)")
    lista = fila.partition("(")[2].partition(")")[0]
    admitidos = {int(codigo) for codigo in lista.split(",")}
    actual = modo_actual(at)
    nombres = [nombre for nombre, codigo in MODOS.items() if codigo in admitidos]
    at.emitir("PREFERENCIA", f"Opciones del programa disponibles: {', '.join(nombres)}. CNMP actual: {actual}.",
              modos_firmware=sorted(admitidos), opciones=nombres, actual=actual)
    return admitidos, actual


def establecer(at, codigo):
    at.orden(f"AT+CNMP={codigo}", segundos=10)
    if modo_actual(at) != codigo:
        raise FalloPrueba(f"La lectura de CNMP no confirmó el modo {codigo}.")


@contextmanager
def usar_red(at, red):
    """Conserva la preferencia de entrada y la restablece al terminar el ensayo."""
    if red == "actual":
        yield
        return
    admitidos, anterior = consultar_preferencia(at)
    solicitado = MODOS[red]
    if solicitado not in admitidos or anterior not in admitidos:
        raise FalloPrueba(f"El módem no anuncia la selección {solicitado} o su restauración a {anterior}.")
    if solicitado == anterior:
        yield
        return

    restaurado = False
    try:
        establecer(at, solicitado)
        yield
    finally:
        # Una respuesta tardía a CMGS impide enviar otra orden en la misma sesión.
        if at.disponible:
            try:
                establecer(at, anterior)
                restaurado = True
            except (FalloPrueba, OSError, KeyboardInterrupt):
                pass
        if restaurado:
            at.emitir("RADIO_RESTAURADA", f"CNMP={anterior} verificado por lectura.", anterior=anterior)
        else:
            at.emitir("RESTAURACION_PENDIENTE", f"No se pudo confirmar la restauración de la preferencia de radio anterior (CNMP={anterior}).",
                      anterior=anterior, solicitado=solicitado)
