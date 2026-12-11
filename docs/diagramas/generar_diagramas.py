"""Documentación draw.io editable del ensayo USB; este generador nunca abre el módem.

python docs/diagramas/generar_diagramas.py --preview
Requiere Pillow para dimensionar el texto; --preview exporta también las imágenes.
"""
from __future__ import annotations
import argparse
from dataclasses import dataclass, field
from pathlib import Path
import hashlib
import json
import math
import re
import unicodedata
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
BASE_REVISION = "e944e27c768729b7ec74893363180203cf5628af"
VERSION = "Procedimiento funcional v6"
DATE = "2026-12-11"
FONT_SIZE = 20
LINE_HEIGHT = 27
COLORS = {
    "process": ("#EAF2FB", "#3972A6"), "sub": ("#E5F3EF", "#287C68"),
    "decision": ("#FFF2CD", "#AD781B"), "wait": ("#FFF5DD", "#B28230"),
    "term": ("#16364B", "#16364B"), "error": ("#FCE9E7", "#AF4540"),
    "entry": ("#16364B", "#16364B"), "return": ("#16364B", "#16364B"),
    "note": ("#F0F3F6", "#9BA9B6"), "io": ("#EAF2FB", "#3972A6"),
    "junction": ("#536777", "#536777"), "connector": ("#FFFFFF", "#536777"),
    "index": ("#FFFFFF", "#DDE4EB"),
}
ANCHORS = {"t": (.5, 0), "b": (.5, 1), "l": (0, .5), "r": (1, .5)}

@dataclass
class Node:
    ident: str
    text: str
    x: int
    y: int
    kind: str = "process"
    w: int = 420
    h: int = 120
    link: str | None = None

@dataclass
class Edge:
    source: str
    target: str
    label: str = ""
    out: str = "b"
    into: str = "t"
    points: list = field(default_factory=list)
    error: bool = False
    label_at: tuple | None = None

class Page:
    def __init__(self, number, title, source, subtitle=""):
        self.number, self.title, self.source, self.subtitle = number, title, source, subtitle
        self.nodes = {}
        self.edges = []

    def n(self, ident, text, x, y, kind="process", w=420, h=None):
        assert ident not in self.nodes
        h = h or (220 if kind == "decision" else 100 if kind in ("term", "entry", "return") else 130)
        self.nodes[ident] = Node(ident, text, x, y, kind, w, h)

    def e(self, source, target, label="", out="b", into="t", points=(), error=False, label_at=None):
        self.edges.append(Edge(source, target, label, out, into, list(points), error, label_at))

    def chain(self, *ids):
        for a, b in zip(ids, ids[1:]):
            self.e(a, b)

    @property
    def size(self):
        right = max([n.x+n.w for n in self.nodes.values()] +
                    [x for e in self.edges for x,y in e.points])
        return (math.ceil(max(1100, right+100)),
                math.ceil(max(n.y+n.h for n in self.nodes.values())+100))

PAGES = []
def page(number, title, source, subtitle=""):
    p = Page(number, title, source, subtitle)
    PAGES.append(p)
    return p

def style(n):
    if n.kind == "index":
        return ("text;html=0;whiteSpace=wrap;align=left;verticalAlign=middle;"
                "fontFamily=Arial;fontSize=20;fontColor=#245C88;spacingLeft=16;")
    fill, stroke = COLORS[n.kind]
    base = (f"whiteSpace=wrap;html=0;fillColor={fill};strokeColor={stroke};"
            f"strokeWidth=2;fontFamily=Arial;fontSize={17 if n.kind == 'note' else FONT_SIZE};"
            "align=center;verticalAlign=middle;spacing=8;")
    if n.kind == "decision":
        base += "rhombus;perimeter=rhombusPerimeter;"
    elif n.kind == "sub":
        base += "shape=process;size=0.05;"
    elif n.kind in ("term", "entry", "return"):
        base += "rounded=1;arcSize=50;fontColor=#FFFFFF;"
    elif n.kind == "io":
        base += "shape=parallelogram;perimeter=parallelogramPerimeter;fixedSize=1;size=16;"
    elif n.kind == "note":
        base += "rounded=1;arcSize=8;align=left;spacingLeft=18;fontColor=#34495B;"
    elif n.kind in ("junction", "connector"):
        base += "ellipse;perimeter=ellipsePerimeter;"
    return base


def node_text(n):
    if n.kind == "junction":
        return ""
    if n.kind == "connector":
        return n.text
    if n.kind == "index":
        return f"{n.ident[1:]}  {n.text}"
    return f"{n.ident}\n{n.text}"


def fit_blocks(pages):
    """Ajusta cada caja a su texto manteniendo los centros de conexión del diseño."""
    from PIL import ImageFont
    font = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", FONT_SIZE)
    box_kinds = {"process", "sub", "wait", "io", "error", "entry", "return", "term"}
    for p in pages:
        for n in p.nodes.values():
            if n.kind not in box_kinds:
                continue
            padding = 64 if n.kind in ("sub", "io") else 48
            maximum = min(n.w, 480)
            lines = []
            for paragraph in n.text.splitlines():
                current = ""
                for word in paragraph.split():
                    candidate = (current + " " + word).strip()
                    if current and font.getlength(candidate) > maximum-padding:
                        lines.append(current)
                        current = word
                    else:
                        current = candidate
                lines.append(current)
            n.text = "\n".join(lines)
            widest = max(font.getlength(line) for line in [n.ident, *lines])
            width = min(maximum, max(260, math.ceil((widest+padding)/10)*10))
            height = math.ceil(((len(lines)+1)*LINE_HEIGHT+24)/10)*10
            n.x += (n.w-width)/2
            n.y += (n.h-height)/2
            n.w, n.h = width, height


def image_name(p):
    ascii_title = unicodedata.normalize("NFKD", p.title).encode("ascii", "ignore").decode()
    return p.number + "_" + re.sub(r"[^a-z0-9]+", "_", ascii_title.lower()).strip("_") + ".png"


def label_position(p, e):
    """La etiqueta queda en la salida de la rama, lejos de la confluencia."""
    if e.label_at is not None:
        return e.label_at
    points = route(p, e)
    for start, end in zip(points, points[1:]):
        length = math.dist(start, end)
        if length < 24:
            continue
        if start[1] == end[1]:
            # Separar el rótulo de la línea: no ocultar un cruce bajo texto.
            return ((start[0] + end[0]) / 2, start[1] - 16)
        return (start[0] + max(30, len(e.label)*4.5 + 15), (start[1] + end[1]) / 2)
    return points[0]


def path_midpoint(points):
    lengths = [math.dist(a, b) for a, b in zip(points, points[1:])]
    remaining = sum(lengths) / 2
    for a, b, length in zip(points, points[1:], lengths):
        if length and remaining <= length:
            part = remaining / length
            return (a[0] + part * (b[0] - a[0]), a[1] + part * (b[1] - a[1]))
        remaining -= length
    return points[-1]

def route(p, e):
    def point(ident, side):
        n = p.nodes[ident]
        a, b = ANCHORS[side]
        return n.x+a*n.w, n.y+b*n.h
    start, end = point(e.source, e.out), point(e.target, e.into)
    if e.points:
        raw = [start, *e.points, end]
        result = [start]
        for i, target in enumerate(raw[1:], 1):
            prev = result[-1]
            if prev[0] != target[0] and prev[1] != target[1]:
                if i == len(raw)-1:
                    corner = (prev[0],target[1]) if e.into in ("l","r") else (target[0],prev[1])
                else:
                    corner = (target[0],prev[1]) if e.out in ("l","r") else (prev[0],target[1])
                result.append(corner)
            result.append(target)
        return result
    if start[0] == end[0] or start[1] == end[1]:
        return [start, end]
    if e.out in ("t", "b") and e.into in ("t", "b"):
        mid = (start[1]+end[1])/2
        return [start, (start[0],mid), (end[0],mid), end]
    if e.out in ("l", "r") and e.into in ("l", "r"):
        mid = (start[0]+end[0])/2
        return [start, (mid,start[1]), (mid,end[1]), end]
    turn = (start[0],end[1]) if e.out in ("t","b") else (end[0],start[1])
    return [start, turn, end]

def write_drawio():
    mxfile = ET.Element("mxfile", {"host":"app.diagrams.net", "agent":"OHM documentation",
                                 "type":"device", "compressed":"false"})
    for p in PAGES:
        width, height = p.size
        diagram = ET.SubElement(mxfile, "diagram", {"id":f"ohm-{p.number}", "name":f"{p.number} {p.title}"})
        model = ET.SubElement(diagram, "mxGraphModel", {"dx":"1422", "dy":"794", "grid":"1", "gridSize":"10",
            "guides":"1", "tooltips":"1", "connect":"1", "arrows":"1", "fold":"1", "page":"1",
            "pageScale":"1", "pageWidth":str(width), "pageHeight":str(height), "math":"0", "shadow":"0"})
        root = ET.SubElement(model, "root")
        ET.SubElement(root, "mxCell", {"id":"0"})
        ET.SubElement(root, "mxCell", {"id":"1", "parent":"0"})
        for ident, text, y, h, font in [
            ("title", f"{p.number}  {p.title}", 20, 65, 28),
            ("subtitle", p.subtitle, 90, 45, 17),
            ("source", f"{p.source}\n{VERSION} · {DATE}", 140, 65, 15),
        ]:
            cell = ET.SubElement(root, "mxCell", {"id":ident, "value":text, "vertex":"1", "parent":"1",
                "style":f"text;html=0;whiteSpace=wrap;align=left;verticalAlign=middle;fontFamily=Arial;fontSize={font};fontColor=#16364B;"})
            ET.SubElement(cell, "mxGeometry", {"x":"40", "y":str(y), "width":str(width-80), "height":str(h), "as":"geometry"})
        for n in p.nodes.values():
            link = n.link
            reference = re.search(r"\[(\d{2})\]", n.text) if n.kind == "sub" else None
            if reference:
                link = f"data:page/id,ohm-{reference.group(1)}"
            attrs = {"style":style(n), "vertex":"1", "parent":"1"}
            if link:
                wrapper = ET.SubElement(root, "UserObject", {"id":n.ident, "label":node_text(n), "link":link})
                cell = ET.SubElement(wrapper, "mxCell", attrs)
            else:
                cell = ET.SubElement(root, "mxCell", {"id":n.ident, "value":node_text(n), **attrs})
            ET.SubElement(cell, "mxGeometry", {"x":str(n.x), "y":str(n.y), "width":str(n.w), "height":str(n.h), "as":"geometry"})
        if p.number != "00":
            wrapper = ET.SubElement(root, "UserObject", {"id":"back-to-index", "label":"Volver al índice", "link":"data:page/id,ohm-00"})
            cell = ET.SubElement(wrapper, "mxCell", {"vertex":"1", "parent":"1", "style":"text;html=0;align=right;fontSize=17;fontColor=#245C88;"})
            ET.SubElement(cell, "mxGeometry", {"x":str(width-260), "y":"90", "width":"200", "height":"35", "as":"geometry"})
        for i,e in enumerate(p.edges):
            a,b = ANCHORS[e.out], ANCHORS[e.into]
            arrow = "none" if p.nodes[e.target].kind == "junction" and p.nodes[e.source].kind != "connector" else "block"
            edge_style = ("noEdgeStyle=1;rounded=0;html=0;exitPerimeter=0;entryPerimeter=0;"
                f"fontFamily=Arial;fontSize=15;labelBackgroundColor=#FFFFFF;strokeWidth=2;endArrow={arrow};endFill=1;"
                f"strokeColor={'#AF4540' if e.error else '#536777'};"
                f"exitX={a[0]};exitY={a[1]};exitDx=0;exitDy=0;entryX={b[0]};entryY={b[1]};entryDx=0;entryDy=0;")
            cell = ET.SubElement(root,"mxCell", {"id":f"edge-{i}", "value":e.label, "edge":"1", "parent":"1",
                "source":e.source, "target":e.target, "style":edge_style})
            geo = ET.SubElement(cell,"mxGeometry",{"relative":"1","as":"geometry"})
            if e.label:
                lx, ly = label_position(p, e)
                mx, my = path_midpoint(route(p, e))
                ET.SubElement(geo, "mxPoint", {"x":str(lx-mx), "y":str(ly-my), "as":"offset"})
            routed = route(p,e)[1:-1]
            if routed:
                points = ET.SubElement(geo,"Array",{"as":"points"})
                for x,y in routed:
                    ET.SubElement(points,"mxPoint",{"x":str(x),"y":str(y)})
    ET.indent(mxfile)
    dest = HERE / "testing_brco.drawio"
    ET.ElementTree(mxfile).write(dest, encoding="utf-8", xml_declaration=True)
    saved = ET.parse(dest).getroot()
    for diagram in saved.findall("diagram"):
        cells = diagram.findall("./mxGraphModel/root/mxCell")
        ids = [c.get("id") for c in diagram.findall("./mxGraphModel/root/*")]
        assert len(ids) == len(set(ids))
        for c in cells:
            if c.get("edge") == "1":
                assert c.get("source") in ids and c.get("target") in ids
        for obj in diagram.findall("./mxGraphModel/root/UserObject"):
            target = obj.get("link", "").removeprefix("data:page/id,")
            assert target in {f"ohm-{p.number}" for p in PAGES}
    assert len(saved.findall("diagram")) == len(PAGES)
    return dest

def source_manifest():
    sources = sorted((REPO / "BK-A7670SA-MASA").glob("*.py"))
    panel = REPO / "visual-panel"
    for directory in (panel / "src", panel / "web"):
        if directory.exists():
            sources.extend(sorted(f for f in directory.rglob("*") if f.is_file()))
    sources.extend(f for f in (panel / "pom.xml", panel / "package.json", panel / "package-lock.json") if f.exists())
    data = {"base_commit":BASE_REVISION, "version":VERSION, "local_changes":True,
            "documentation_date":DATE, "entry_point":"BK-A7670SA-MASA/ensayo.py",
            "panel_entry_point":"visual-panel/src/main/java/ohm/panel/Panel.java",
            "sha256":{f.relative_to(REPO).as_posix():hashlib.sha256(f.read_bytes()).hexdigest() for f in sources}}
    (HERE / "fuentes_documentadas.json").write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")


def write_gallery():
    lines = ["# Diagramas del banco de pruebas", "",
             "[Elegir un flujo en el índice](indice.md) · [Índice navegable local](indice.html) · [Documento editable](testing_brco.drawio).", "",
             "Cada imagen corresponde a una hoja independiente. Los enlaces interactivos están en el índice HTML y en draw.io.", ""]
    for p in PAGES:
        lines.extend([f"## {p.number} · {p.title}", "", f"![{p.title}](imagenes/{image_name(p)})", ""])
    (HERE / "galeria.md").write_text("\n".join(lines), encoding="utf-8")

def previews():
    from PIL import Image, ImageDraw, ImageFont
    font = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", FONT_SIZE)
    note_font = ImageFont.truetype("C:/Windows/Fonts/arial.ttf",17)
    symbol_font = ImageFont.truetype("C:/Windows/Fonts/seguisym.ttf", FONT_SIZE)
    small = ImageFont.truetype("C:/Windows/Fonts/arial.ttf",15)
    title = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf",28)
    scratch = HERE / "imagenes"
    scratch.mkdir(exist_ok=True)
    thumbs, issues = [], []
    for p in PAGES:
        width,height = p.size
        canvas = Image.new("RGB",(width,height),"white")
        draw = ImageDraw.Draw(canvas)
        draw.text((40,25),f"{p.number}  {p.title}",font=title,fill="#16364B")
        draw.text((40,90),p.subtitle,font=small,fill="#34495B")
        draw.text((40,140),p.source,font=small,fill="#536777")
        draw.text((40,165),f"{VERSION} · {DATE}",font=small,fill="#536777")
        labels = []
        for e in p.edges:
            points = route(p,e)
            color = "#AF4540" if e.error else "#536777"
            draw.line(points,fill=color,width=2)
            end,prev = points[-1],points[-2]
            if end != prev and (p.nodes[e.target].kind != "junction" or p.nodes[e.source].kind == "connector"):
                angle = math.atan2(end[1]-prev[1],end[0]-prev[0])
                draw.polygon([end,(end[0]-13*math.cos(angle-.4),end[1]-13*math.sin(angle-.4)),
                              (end[0]-13*math.cos(angle+.4),end[1]-13*math.sin(angle+.4))],fill=color)
            if e.label:
                lx, ly = label_position(p, e)
                labels.append((lx, ly, e.label, color))
        for n in p.nodes.values():
            x,y,w,h = n.x,n.y,n.w,n.h
            fill,stroke = COLORS[n.kind]
            if n.kind == "index":
                draw.line([(x, y+h), (x+w, y+h)], fill=stroke, width=1)
            elif n.kind in ("junction", "connector"):
                draw.ellipse((x,y,x+w,y+h),fill=fill,outline=stroke,width=2)
            elif n.kind == "decision":
                draw.polygon([(x+w/2,y),(x+w,y+h/2),(x+w/2,y+h),(x,y+h/2)],fill=fill,outline=stroke,width=2)
            elif n.kind == "io":
                draw.polygon([(x+16,y),(x+w,y),(x+w-16,y+h),(x,y+h)],fill=fill,outline=stroke,width=2)
            elif n.kind in ("term","entry","return","note"):
                draw.rounded_rectangle((x,y,x+w,y+h),radius=8 if n.kind=="note" else 30,fill=fill,outline=stroke,width=2)
            else:
                draw.rectangle((x,y,x+w,y+h),fill=fill,outline=stroke,width=2)
                if n.kind == "sub":
                    for sx in (x+16,x+w-16):
                        draw.line([(sx,y),(sx,y+h)],fill=stroke,width=2)
            if n.kind == "junction":
                continue
            lines = node_text(n).splitlines()
            text_font = note_font if n.kind == "note" else font
            line_height = 23 if n.kind == "note" else LINE_HEIGHT
            cy = y+(h-len(lines)*line_height)/2
            for line in lines:
                # Arial no contiene el signo de pertenencia; imitar el fallback del navegador.
                parts = line.split("∈")
                tw = sum(draw.textlength(t,font=text_font) for t in parts)
                tw += (len(parts)-1)*draw.textlength("∈",font=symbol_font)
                allowed = w-32
                if n.kind=="decision":
                    dist = max(abs(cy-y-h/2),abs(cy+line_height-y-h/2))
                    allowed = w*(1-2*dist/h)-10
                if tw>allowed or len(lines)*line_height>h-12:
                    issues.append(f"{p.number}/{n.ident}: {line}")
                tx = x+20 if n.kind in ("note", "index") else x+(w-tw)/2
                ink = "white" if n.kind in ("term", "entry", "return") else "#16364B"
                for index,part in enumerate(parts):
                    if index:
                        draw.text((tx,cy),"∈",font=symbol_font,fill=ink)
                        tx += draw.textlength("∈",font=symbol_font)
                    draw.text((tx,cy),part,font=text_font,fill=ink)
                    tx += draw.textlength(part,font=text_font)
                cy += line_height
        for x,y,label,color in labels:
            box = draw.textbbox((x,y),label,font=small,anchor="mm")
            for n in p.nodes.values():
                if (max(box[0]-3,n.x)<min(box[2]+3,n.x+n.w) and
                        max(box[1]-2,n.y)<min(box[3]+2,n.y+n.h)):
                    issues.append(f"{p.number}: etiqueta {label!r} sobre {n.ident}")
            draw.rectangle((box[0]-3,box[1]-2,box[2]+3,box[3]+2),fill="white")
            draw.text((x,y),label,font=small,fill=color,anchor="mm")
        canvas.save(scratch / image_name(p))
        if p.number=="01":
            canvas.save(HERE / "flujo_principal.png")
        canvas.thumbnail((360,760))
        tile = Image.new("RGB",(380,800),"#EDF1F5")
        tile.paste(canvas,((380-canvas.width)//2,10))
        ImageDraw.Draw(tile).text((10,775),p.number+" "+p.title[:34],font=small,fill="#16364B")
        thumbs.append(tile)
    sheet = Image.new("RGB",(380*4,800*math.ceil(len(thumbs)/4)),"#D9E1E8")
    for i,tile in enumerate(thumbs):
        sheet.paste(tile,((i%4)*380,(i//4)*800))
    sheet.save(scratch / "revision_general.png")
    (scratch / "ajustes_texto.txt").write_text("\n".join(issues),encoding="utf-8")
    print(f"Vistas: {scratch}; avisos de ajuste de texto: {len(issues)}")
    return issues

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preview",action="store_true")
    args = parser.parse_args()
    # Separar las definiciones facilita mantener la documentación sin tocar el script AT.
    from procedimiento_funcional import definir
    definir(page)
    from flujo_celdas import integrar_celdas
    integrar_celdas(PAGES, page)
    from flujo_panel import integrar_panel
    integrar_panel(PAGES, page)
    from flujo_monitor import integrar_monitor
    integrar_monitor(PAGES, page)
    from indice_flujos import crear_indice, escribir_indice_web
    crear_indice(PAGES, page)
    fit_blocks(PAGES)
    from compactar_diagramas import compactar
    compression = compactar(PAGES, route, label_position)
    for p in PAGES:
        for n in p.nodes.values():
            n.x += 40
        for e in p.edges:
            e.points = [(x+40,y) for x,y in e.points]
            if e.label_at is not None:
                e.label_at = (e.label_at[0]+40, e.label_at[1])
            assert e.source in p.nodes and e.target in p.nodes
    from validar_trazado import validate, validate_subroutines
    checks = validate(PAGES, route)
    checks["vertical_compaction"] = compression
    checks["subroutines"] = validate_subroutines(PAGES)
    dest = write_drawio()
    escribir_indice_web(PAGES, HERE, image_name)
    source_manifest()
    if args.preview:
        checks["text_issues"] = previews()
        write_gallery()
    checks["version"] = VERSION
    checks["date"] = DATE
    checks["images"] = [image_name(p) for p in PAGES] if args.preview else []
    checks["passed"] = (not checks["issues"] and not checks.get("text_issues", [])
                        and not checks["subroutines"]["issues"])
    (HERE / "validacion_trazado.json").write_text(json.dumps(checks,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(f"Generado: {dest}")
    print(f"{len(PAGES)} páginas, {sum(len(p.nodes) for p in PAGES)} bloques, {sum(len(p.edges) for p in PAGES)} flechas.")
    print(f"Validación de rutas: {len(checks['issues'])} incidencias.")
    print(f"Entradas y retornos: {len(checks['subroutines']['issues'])} incidencias.")
    if not checks["passed"]:
        raise SystemExit(1)

if __name__ == "__main__":
    main()
