"""Acorta espacios vacíos sin escalar símbolos, texto ni separar uniones.

La transformación vertical es monótona. Conserva las bandas ocupadas por
bloques y comprime sólo los huecos; las vías paralelas mantienen 60 px.
"""
from itertools import combinations


def _unir(intervalos):
    unidos = []
    for inicio, fin in sorted(intervalos):
        if unidos and inicio <= unidos[-1][1]:
            unidos[-1][1] = max(fin, unidos[-1][1])
        else:
            unidos.append([inicio, fin])
    return unidos


def _transformacion(intervalos, separacion):
    bandas = _unir(intervalos)
    cortes = []
    for anterior, siguiente in zip(bandas, bandas[1:]):
        inicio, fin = anterior[1], siguiente[0]
        if fin-inicio > separacion:
            cortes.append((inicio, fin, fin-inicio-separacion))

    def trasladar(y):
        reduccion = 0
        for inicio, fin, corte in cortes:
            if y >= fin:
                reduccion += corte
            elif y > inicio:
                reduccion += corte*(y-inicio)/(fin-inicio)
        return round(y-reduccion, 4)

    return trasladar


def compactar(pages, route, label_position, separacion=36):
    """Mantiene el trazado y produce un informe de altura antes y después."""
    informe = []
    for p in pages:
        if not p.edges:
            continue
        antes = p.size[1]
        rutas = [route(p, e) for e in p.edges]
        etiquetas = [label_position(p, e) if e.label else None for e in p.edges]
        protegidos = [(n.y, n.y+n.h) for n in p.nodes.values()]
        horizontales = []
        for i, puntos in enumerate(rutas):
            for a, b in zip(puntos, puntos[1:]):
                if a[1] == b[1] and a[0] != b[0]:
                    horizontales.append((i, min(a[0], b[0]), max(a[0], b[0]), a[1]))
        pares = []
        for (i, x1, x2, y1), (j, x3, x4, y2) in combinations(horizontales, 2):
            e1, e2 = p.edges[i], p.edges[j]
            if i == j or {e1.source, e1.target} & {e2.source, e2.target}:
                continue
            if min(x2, x4)-max(x1, x3) > 30 and abs(y1-y2) >= 60:
                pares.append((min(y1, y2), max(y1, y2)))

        # Reservar espacio sólo en las vías que la compresión acercaría demasiado.
        while True:
            mover = _transformacion(protegidos, separacion)
            reservas = []
            for inicio, fin in pares:
                if mover(fin)-mover(inicio) < 60-0.001:
                    medio = (inicio+fin)/2
                    reservas.append((medio-30, medio+30))
            for puntos in rutas:
                fin = puntos[-1]
                previo = next((q for q in reversed(puntos[:-1]) if q != fin), fin)
                if previo[0] == fin[0] and fin[1] > previo[1]:
                    minimo = min(28, fin[1]-previo[1])
                    if mover(fin[1])-mover(previo[1]) < minimo-0.001:
                        medio = (previo[1]+fin[1])/2
                        reservas.append((medio-minimo/2, medio+minimo/2))
            if not reservas:
                break
            protegidos.extend(reservas)

        for n in p.nodes.values():
            n.y = mover(n.y)
        for e, puntos, etiqueta in zip(p.edges, rutas, etiquetas):
            e.points = [(x, mover(y)) for x, y in puntos[1:-1]]
            if etiqueta:
                x, y = etiqueta
                cercanos = [a[1] for a, b in zip(puntos, puntos[1:])
                            if a[1] == b[1] and min(a[0], b[0]) <= x <= max(a[0], b[0])
                            and abs(y-a[1]) <= 30]
                if cercanos:
                    linea = min(cercanos, key=lambda altura: abs(altura-y))
                    e.label_at = (x, mover(linea)+(y-linea))
                else:
                    e.label_at = (x, mover(y))
        despues = p.size[1]
        informe.append({"page": p.number, "height_before": antes, "height_after": despues,
                        "reduction_percent": round(100*(antes-despues)/antes, 1)})
    return informe
