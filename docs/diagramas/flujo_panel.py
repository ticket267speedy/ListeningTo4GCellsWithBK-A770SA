"""Ciclo de atención del banco local y ensayo individual como subrutina.

La espera representa atención de solicitudes, no sondeo continuo del puerto.
El círculo B regresa al estado de espera, sin repetir el ensayo anterior.
"""


def integrar_panel(pages, page):
    principal = page(
        "01", "Operar banco de pruebas",
        "Entrada: órdenes del operador. Salida: resultados consultables sin cerrar el banco.",
        "El servicio local permanece activo; cada ejecución requiere una orden nueva.",
    )
    principal.n("V01", "INICIAR BANCO DE PRUEBAS", 80, 230, "term", 500, 100)
    principal.n("V02", "Cargar preferencias y habilitar el panel\nVista previa, puertos e historial", 80, 410, "process", 500, 130)
    principal.n("JV_ESPERA", "", 325, 615, "junction", 10, 10)
    principal.n("VB_ENTRADA", "B", 1070, 450, "connector", 60, 60)
    principal.n("V03", "Esperar solicitud de ejecución del operador\nLa espera no abre el puerto ni transmite", 80, 710, "wait", 500, 150)
    principal.n("V04", "¿Vista previa vigente\ny banco disponible?", 80, 960, "decision", 500, 220)
    principal.n("V05", "Reservar el banco para una sola ejecución\nConservar parámetros e identificador", 80, 1270, "process", 500, 150)
    principal.n("V06", "Realizar un ensayo [14]", 80, 1520, "sub", 500, 130)
    principal.n("V07", "Liberar el banco al terminar el proceso\nConservar el resultado recibido", 80, 1760, "process", 500, 130)
    principal.n("V08", "¿Se admitió la placa\ny comenzó el ensayo?", 80, 2000, "decision", 500, 220)
    principal.n("V09", "Mostrar resultado y evidencia del ensayo\nIncorporar su registro al historial", 80, 2310, "process", 500, 150)
    principal.n("V10", "Mostrar motivo de rechazo o conexión fallida\nNo crear registro ni historial de ensayo", 900, 2310, "error", 600, 150)
    principal.n("JV_RECHAZO", "", 1555, 2105, "junction", 10, 10)
    principal.n("JV_ESPERAR_OTRA", "", 325, 2595, "junction", 10, 10)
    principal.n("VB_SALIDA", "B", 300, 2700, "connector", 60, 60)
    principal.n(
        "V11", "CICLO DE ATENCIÓN\n"
        "El conector B vuelve a esperar otra orden; nunca repite una transmisión.\n"
        "Editar, previsualizar y consultar el historial no ejecuta un ensayo físico.\n"
        "Sin apertura e identificación de la placa no se crea un registro de ensayo.\n"
        "Un resultado incierto conserva esa condición y no provoca un reenvío.\n"
        "Cerrar una pestaña no equivale a cancelar el ensayo que ya está en curso.\n"
        "Navegar al historial y volver a pruebas conserva el ensayo en segundo plano.\n"
        "El ciclo dura mientras el servicio local está encendido.",
        80, 2880, "note", 1320, 270,
    )
    principal.chain("V01", "V02", "JV_ESPERA", "V03", "V04")
    principal.e("VB_ENTRADA", "JV_ESPERA", label="Continuar desde B", into="r", points=[(1100, 620)], label_at=(740, 596))
    principal.e("V04", "V05", label="Sí")
    principal.e("V04", "JV_RECHAZO", label="No", out="r", points=[(1560, 1070)], error=True, label_at=(1060, 1048))
    principal.chain("V05", "V06", "V07", "V08")
    principal.e("V08", "V09", label="Sí")
    principal.e("V08", "JV_RECHAZO", label="No", out="r", into="l", error=True)
    principal.e("JV_RECHAZO", "V10", points=[(1560, 2240), (1200, 2240)], error=True)
    principal.chain("V09", "JV_ESPERAR_OTRA", "VB_SALIDA")
    principal.e("V10", "JV_ESPERAR_OTRA", into="r", points=[(1200, 2600)], error=True)

    legend = next(p for p in pages if p.number == "00")
    legend.nodes["L01"].text = "INICIO\nPuesta en marcha del banco"
    legend.nodes["L08"].text = legend.nodes["L08"].text.replace("01 Realizar ensayo", "01 Operar banco de pruebas") + "\n14 Realizar un ensayo"
    legend.nodes["L10"].text = (
        "ALCANCE\nEl panel permanece en espera entre ensayos; cada orden ejecuta uno.\n"
        "La vista previa y la consulta de puertos no transmiten datos celulares.\n"
        "Sin una placa admitida se muestra el error y no se registra un ensayo.\n"
        "Un resultado SMS incierto nunca autoriza un reenvío automático.\n"
        "Restaurar ajustes no cambia una transmisión ya confirmada.\n"
        "El APN permanece guardado; no es un ajuste temporal.\n"
        "Los comandos y su relación con el código están en la referencia técnica."
    )
    pages.sort(key=lambda p: p.number)
