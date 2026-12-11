"""Sesión de observación continua y parada cooperativa entre lecturas AT."""


def integrar_monitor(pages, page):
    ensayo = next(p for p in pages if p.number == "14")
    ensayo.nodes["P12"].text = "Observar celdas continuamente [16]"
    p = page("16", "Observar celdas continuamente",
             "Entrada: placa admitida, plazo y orden de parada. Salida: últimas celdas y resultado de sesión.",
             "Una bitácora por sesión; cambiar de página no detiene la observación.")
    p.n("M01", "Observar celdas continuamente", 80, 230, "entry", 500, 100)
    p.n("M02", "Conservar plazo final y contador de lecturas\nMantener la sesión de la placa ya admitida", 80, 410, "process", 500, 150)
    p.n("JM_REPETIR", "", 325, 645, "junction", 10, 10)
    p.n("MC_ENTRADA", "M", 1040, 450, "connector", 60, 60)
    p.n("M03", "¿Se solicitó detener\no venció el plazo\nde observación?", 80, 780, "decision", 500, 260)
    p.n("M04", "Observar celdas actuales [15]", 80, 1150, "sub", 500, 130)
    p.n("M05", "Registrar la fotografía y su hora\nActualizar la tabla y el contador de lecturas", 80, 1400, "io", 500, 150)
    p.n("M06", "¿Canal disponible\npara otra observación?", 80, 1650, "decision", 500, 220)
    p.n("M07", "Esperar hasta 5 s después de la lectura\nLa orden de detener interrumpe esta espera", 80, 1980, "wait", 500, 150)
    p.n("MC_SALIDA", "M", 300, 2260, "connector", 60, 60)
    p.n("M08", "Conservar motivo de finalización\nCon lecturas: observación finalizada\nSin lecturas: no declarar éxito", 850, 1150, "process", 600, 170)
    p.n("M09", "Conservar la fotografía parcial y su aviso\nFinalizar sin solicitar otra consulta", 850, 1980, "process", 600, 150)
    p.n("M10", "Conservar causa del fallo y lecturas previas\nAsignar resultado: observación interrumpida", 80, 2600, "error", 500, 150)
    p.n("JM_FALLO", "", 15, 1210, "junction", 10, 10)
    p.n("JM_FINAL1", "", 1545, 1230, "junction", 10, 10)
    p.n("JM_FINAL2", "", 1545, 2050, "junction", 10, 10)
    p.n("JM_SALIDA", "", 325, 2875, "junction", 10, 10)
    p.n("RET_16", "RETORNAR\nResultado de la sesión", 80, 2980, "return", 500, 110)
    p.n("M11", "CONTROL DE LA SESIÓN\n"
        "Cada fotografía utiliza consultas secuenciales; nunca hay dos órdenes AT pendientes.\n"
        "La pausa de 5 s comienza después de terminar la fotografía; no es un muestreo exacto cada 5 s.\n"
        "Detener conserva la lectura pendiente y luego cierra; no cancela a mitad una respuesta AT.\n"
        "El plazo normal máximo es 15 min, acotado además por el supervisor del panel.\n"
        "Un rechazo explícito de CNETCI puede producir una última fotografía parcial y canal bloqueado.\n"
        "El historial y la navegación son consultas independientes; no reinician ni detienen esta sesión.\n"
        "Finalizar ensayo [13] cierra el puerto y guarda el resultado después del retorno.",
        80, 3230, "note", 1440, 270)
    p.chain("M01", "M02", "JM_REPETIR", "M03")
    p.e("MC_ENTRADA", "JM_REPETIR", label="Continuar desde M", into="r", points=[(1070, 650)], label_at=(780, 626))
    p.e("M03", "M04", label="No")
    p.e("M03", "M08", label="Sí", out="r", points=[(1150, 910)], label_at=(830, 886))
    p.chain("M04", "M05", "M06")
    p.e("M04", "JM_FALLO", label="Fallo", out="l", into="r", error=True, label_at=(45, 1190))
    p.e("JM_FALLO", "M10", points=[(20, 2510), (330, 2510)], error=True)
    p.e("M06", "M07", label="Sí")
    p.e("M06", "M09", label="No", out="r", points=[(1150, 1760)], label_at=(830, 1736))
    p.e("M07", "MC_SALIDA")
    p.e("M08", "JM_FINAL1", out="r", into="l")
    p.e("M09", "JM_FINAL2", out="r", into="l")
    p.e("JM_FINAL1", "JM_FINAL2")
    p.e("JM_FINAL2", "JM_SALIDA", into="r", points=[(1550, 2880)])
    p.e("M10", "JM_SALIDA")
    p.e("JM_SALIDA", "RET_16")
