"""Índice del procedimiento para draw.io, consulta local en HTML y lectura en GitHub."""

from html import escape
from pathlib import Path


DESCRIPCIONES = {
    "01": "Atiende las órdenes del operador y vuelve a espera cuando termina cada ensayo.",
    "02": "Valida el servicio, la red, los parámetros y los plazos elegidos.",
    "03": "Abre el puerto AT, identifica la placa e inicia la bitácora del ensayo admitido.",
    "04": "Comprueba las tecnologías admitidas y aplica la preferencia de radio elegida.",
    "05": "Prepara el formato SMS, prueba el envío e intenta restaurar los ajustes anteriores.",
    "06": "Ejecuta un ping o un GET y comprueba la conexión móvil antes y después del tráfico.",
    "07": "Contrasta tecnología, operador y registro hasta confirmar el servicio o agotar el plazo.",
    "08": "Solicita un único envío y distingue aceptación, rechazo y confirmación incierta.",
    "09": "Comprueba el APN y la autenticación del perfil y aplica los cambios solicitados.",
    "10": "Comprueba la conexión al servicio de paquetes, el contexto activo y su dirección IPv4.",
    "11": "Envía un eco ICMP y verifica el destino, el tamaño de la respuesta y el tiempo de ida y vuelta.",
    "12": "Solicita un GET HTTP y comprueba el estado y la longitud de la respuesta.",
    "13": "Cierra la sesión y registra el resultado y los ajustes que quedan por restaurar.",
    "14": "Coordina la admisión de la placa, el servicio elegido y el cierre de un ensayo.",
    "15": "Lee la celda y el operador actuales, y las celdas vecinas disponibles en LTE.",
    "16": "Repite las lecturas en una sola sesión hasta la orden de parada, el límite de tiempo o un fallo.",
}


def _flujos(pages):
    flujos = sorted((p for p in pages if p.number != "00"), key=lambda p: p.number)
    if [p.number for p in flujos] != sorted(DESCRIPCIONES):
        raise ValueError("El índice requiere las hojas 01 a 16, cada una con su propio número.")
    return flujos


def crear_indice(pages, page):
    """Sustituye la portada con un directorio de enlaces a las hojas existentes."""
    flujos = _flujos(pages)
    pages[:] = flujos
    indice = page("00", "Índice de flujos", "OHM Formula Racing · BK-A7670SA-MASA",
                  "Selecciona una función para abrir su diagrama.")
    pages[:] = [indice, *flujos]
    for i, flujo in enumerate(flujos):
        ident = f"I{flujo.number}"
        indice.n(ident, f"{flujo.title}\n{DESCRIPCIONES[flujo.number]}",
                 44, 226 + i * 88, "index", 1070, 80)
        indice.nodes[ident].link = f"data:page/id,ohm-{flujo.number}"
    return indice


ESTILO = """
:root { color-scheme: light; font: 100%/1.5 system-ui, sans-serif; color: #13243c; background: white; }
* { box-sizing: border-box; }
body { margin: 0; border-top: 5px solid #bc293c; }
main { width: min(100% - 2rem, 57rem); margin: 0 auto; padding: 2.5rem 0; }
h1 { font-size: clamp(1.8rem, 5vw, 2.8rem); line-height: 1.14; margin: .5rem 0; }
p { margin: .5rem 0 1rem; }
a { color: #184f7a; text-underline-offset: .16em; }
a:focus-visible { outline: 3px solid #994114; outline-offset: 3px; }
nav { display: flex; gap: .6rem 1.4rem; flex-wrap: wrap; margin: 1rem 0; }
ol { list-style: none; padding: 0; margin: 1.6rem 0; border-top: 1px solid #ccd4df; }
li { border-bottom: 1px solid #ccd4df; }
li a { display: grid; grid-template-columns: 2.3rem 1fr; gap: .5rem; padding: .8rem .3rem; text-decoration: none; }
li a:hover { background: #f0f5f9; }
li a:hover strong { text-decoration: underline; }
li strong { display: block; }
.num { font: 600 .9rem/1.65 ui-monospace, monospace; color: #56657a; }
.resumen { display: block; color: #344660; font-size: .93rem; }
.hoja { width: min(100% - 2rem, 85rem); }
figure { margin: 1.3rem 0; }
img { display: block; width: 100%; height: auto; }
"""


def _pagina(titulo, contenido, clase=""):
    return f"""<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(titulo)} · OHM Formula Racing</title>
<style>{ESTILO}</style>
</head>
<body><main class="{clase}">
{contenido}
</main></body>
</html>
"""


def escribir_indice_web(pages, here, image_name):
    """Escribe el índice, una vista por flujo y una tabla con enlaces nativos a los PNG."""
    here = Path(here)
    hojas = here / "hojas"
    hojas.mkdir(parents=True, exist_ok=True)
    entradas = []
    tabla = ["# Índice de flujos", "", "Abre el diagrama de la función que quieras consultar.",
             "[Descargar el documento editable en draw.io](testing_brco.drawio).", "",
             "| Hoja | Función | Descripción |", "| --- | --- | --- |"]
    for p in _flujos(pages):
        numero = p.number
        titulo = escape(p.title)
        descripcion = escape(DESCRIPCIONES[numero])
        png = f"imagenes/{image_name(p)}"
        entradas.append(f'<li><a href="hojas/{numero}.html"><span class="num">{numero}</span>'
                        f'<span><strong>{titulo}</strong><span class="resumen">{descripcion}</span></span></a></li>')
        tabla.append(f"| {numero} | [{p.title}]({png}) | {DESCRIPCIONES[numero]} |")
        enlace_png = escape("../" + png, quote=True)
        contenido = f"""<nav aria-label="Navegación"><a href="../indice.html">Volver al índice</a></nav>
<h1>{numero} · {titulo}</h1>
<p>{descripcion}</p>
<nav aria-label="Archivos del diagrama"><a href="{enlace_png}">Abrir imagen a tamaño completo</a>
<a href="../testing_brco.drawio" download>Descargar documento editable</a></nav>
<figure><img src="{enlace_png}" alt="Diagrama de la hoja {numero}. {titulo}. {descripcion}"></figure>
<a href="../indice.html">Volver al índice</a>"""
        (hojas / f"{numero}.html").write_text(_pagina(p.title, contenido, "hoja"), encoding="utf-8")

    contenido = """<h1>Índice de flujos</h1>
<p>Procedimiento de ensayo celular de la BK-A7670SA-MASA.</p>
<nav aria-label="Documentación"><a href="testing_brco.drawio" download>Descargar documento editable</a>
<a href="guia_testing_brco.md">Guía del procedimiento</a></nav>
<ol>""" + "\n".join(entradas) + "</ol>"
    (here / "indice.html").write_text(_pagina("Índice de flujos", contenido), encoding="utf-8")
    (here / "indice.md").write_text("\n".join(tabla) + "\n", encoding="utf-8")
