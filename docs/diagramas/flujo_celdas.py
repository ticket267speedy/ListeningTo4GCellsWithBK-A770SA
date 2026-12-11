"""Observación de la radio actual sin elegir operador ni alterar su selección.

Las respuestas sin servicio o sin vecinas son resultados observados. La pérdida
de sincronización conserva un fallo y nunca habilita una consulta posterior.
"""


def integrar_celdas(pages, page):
    p = page(
        "15", "Observar celdas actuales",
        "Entrada: módulo identificado y bitácora iniciada. Salida: observación o causa del fallo.",
        "Una consulta del estado presente; no es un barrido de redes ni una prueba de autenticidad.",
    )
    p.n("O01", "Observar celdas actuales", 80, 230, "entry", 500, 100)
    p.n("O02", "Consultar el sistema y la celda actuales\nEsperar la respuesta hasta 10 s", 80, 410, "process", 500, 150)
    p.n("O03", "Interpretar tecnología e identidad reportadas\nConservar como desconocido cada dato inválido", 80, 650, "process", 500, 150)
    p.n("O04", "¿El módulo informa\nNO SERVICE?", 80, 900, "decision", 500, 220)
    p.n("O05", "Conservar que no hay celda actual\nAsignar observación válida con lista vacía", 800, 1220, "process", 600, 150)
    p.n("O06", "Consultar el operador actual hasta 10 s\nAsociar su nombre sólo a la celda actual", 80, 1220, "process", 500, 150)
    p.n("O07", "¿La tecnología actual\nes LTE?", 80, 1470, "decision", 500, 220)
    p.n("O14", "Conservar celda GSM o WCDMA\nIdentificar LAC y Cell ID, sin TAI ni ECI\nAsignar observación válida sin consulta LTE", 800, 1790, "process", 600, 170)
    p.n("O08", "Consultar información adicional de celdas\nEsperar la respuesta hasta 10 s", 80, 1790, "process", 500, 170)
    p.n("O09", "¿Consulta rechazada\ncon ERROR o CME ERROR\nexplícito?", 80, 2060, "decision", 500, 260)
    p.n("O10", "Conservar la celda actual y su operador\nAñadir aviso: vecinas no disponibles\nAsignar observación parcial válida", 800, 2430, "process", 600, 170)
    p.n("O11", "Interpretar celdas reportadas y sus roles\nOmitir sólo la celda actual ya identificada\nNo copiar el operador actual a las vecinas", 80, 2430, "process", 500, 170)
    p.n("O12", "Conservar celda actual y celdas adicionales\nAdvertir que la lista puede ser incompleta\nAsignar observación completada", 80, 2710, "process", 500, 170)
    p.n("O13", "Conservar causa y respuestas disponibles\nNo realizar más consultas al módulo\nAsignar resultado: observación fallida", 80, 3080, "error", 500, 180)
    p.n("JO_SALIDA", "", 325, 3435, "junction", 10, 10)
    p.n("RET_15", "RETORNAR\nResultado de la subrutina", 80, 3540, "return", 500, 110)
    p.n(
        "O15", "ALCANCE DE LAS CONSULTAS\n"
        "CPSI? obtiene el estado actual. Si informa NO SERVICE, no se consultan COPS? ni CNETCI?.\n"
        "COPS? informa el operador actual; CNETCI? es opcional y sólo se consulta cuando CPSI indica LTE.\n"
        "Sólo ERROR o CME ERROR explícito en CNETCI permite conservar una observación parcial.\n"
        "Timeout, reinicio, desconexión o CPSI no interpretable conservan el fallo y terminan la observación.\n"
        "No se ejecuta COPS=? ni se elige operador, tecnología, perfil de datos o destino de transmisión.",
        80, 3780, "note", 1320, 230,
    )
    p.n(
        "O16", "INTERPRETACIÓN Y LÍMITES\n"
        "En LTE: TAI identifica el área (PLMN + TAC), ECI identifica la celda y PCI es su identidad física.\n"
        "Se omite una celda actual repetida sólo si PLMN, TAC y ECI son conocidos e iguales a los de CPSI.\n"
        "GSM y WCDMA conservan LAC y Cell ID; no se presentan bajo títulos reservados para LTE.\n"
        "Las medidas conservan su código y consulta de origen; no se inventan unidades ni valores ausentes.\n"
        "La lista no demuestra cobertura completa. La autenticidad de las estaciones no está determinada.",
        80, 4080, "note", 1320, 230,
    )

    p.chain("O01", "O02", "O03", "O04")
    p.e("O04", "O06", label="No")
    p.e("O04", "O05", label="Sí", out="r", points=[(1100, 1010)], label_at=(800, 989))
    p.e("O06", "O07")
    p.e("O07", "O08", label="Sí")
    p.e("O07", "O14", label="No", out="r", points=[(1100, 1580)], label_at=(800, 1559))
    p.e("O08", "O09")
    p.e("O09", "O11", label="No")
    p.e("O09", "O10", label="Sí", out="r", points=[(1100, 2190)], label_at=(800, 2169))
    p.e("O11", "O12")

    # El colector exterior de fallos queda a la izquierda de toda la secuencia.
    previous = None
    for index, source in enumerate(("O02", "O03", "O06", "O08"), 1):
        node = p.nodes[source]
        center = node.y + node.h / 2
        ident = f"JO_F{index}"
        p.n(ident, "", 15, center - 5, "junction", 10, 10)
        p.e(source, ident, label="Fallo", out="l", into="r", error=True, label_at=(45, center - 23))
        if previous:
            p.e(previous, ident, error=True)
        previous = ident
    p.e(previous, "O13", points=[(20, 2980), (330, 2980)], error=True)

    # Los resultados válidos pasan por fuera de las consultas pendientes.
    previous = None
    for index, source in enumerate(("O05", "O14", "O10", "O12"), 1):
        node = p.nodes[source]
        center = node.y + node.h / 2
        ident = f"JO_R{index}"
        p.n(ident, "", 1485, center - 5, "junction", 10, 10)
        p.e(source, ident, out="r", into="l")
        if previous:
            p.e(previous, ident)
        previous = ident
    p.e(previous, "JO_SALIDA", into="r", points=[(1490, 3440)])
    p.e("O13", "JO_SALIDA")
    p.e("JO_SALIDA", "RET_15")


def actualizar_indice(pages):
    """Formar el índice después de integrar también la hoja del panel."""
    legend = next(p for p in pages if p.number == "00")
    legend.nodes["L08"].text = "ÍNDICE DE PROCEDIMIENTOS\n" + "\n".join(
        f"{p.number} {p.title}" for p in sorted(pages, key=lambda p: p.number) if p.number != "00"
    )
    legend.source = "Ensayos y observación celular con SIM BRCO."
