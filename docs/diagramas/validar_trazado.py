"""Comprobaciones geométricas de las rutas compartidas por draw.io y PNG.

No usa el módem. Una unión sólo es válida si existe un punto explícito;
los conectores emparejados representan continuaciones sin línea ascendente.
"""
from itertools import combinations


def validate_subroutines(pages):
    """Comprueba el contrato gráfico de entrada, acciones y retorno al llamador.

    Los círculos de continuidad forman aristas virtuales para esta comprobación;
    nunca se cuentan como retornos. Se comprueba que existe una ruta de salida,
    no que cualquier ejecución termine: los plazos los define el procedimiento.
    """
    issues, summaries = [], []
    for page in pages:
        if page.number in ("00", "01"):
            continue

        def report(message):
            issues.append(f"{page.number}: {message}")

        nodes = {ident: n for ident, n in page.nodes.items() if n.kind != "note"}
        next_nodes = {ident: set() for ident in nodes}
        previous_nodes = {ident: set() for ident in nodes}
        for edge in page.edges:
            if edge.source in nodes and edge.target in nodes:
                next_nodes[edge.source].add(edge.target)
                previous_nodes[edge.target].add(edge.source)
        connectors = {}
        for node in nodes.values():
            if node.kind == "connector":
                connectors.setdefault(node.text, []).append(node.ident)
        for name, pair in connectors.items():
            sources = [ident for ident in pair if next_nodes[ident]]
            targets = [ident for ident in pair if previous_nodes[ident]]
            if len(pair) == 2 and len(sources) == len(targets) == 1:
                next_nodes[targets[0]].add(sources[0])
                previous_nodes[sources[0]].add(targets[0])

        entries = [n for n in nodes.values() if n.kind == "entry"]
        returns = [n for n in nodes.values() if n.kind == "return"]
        if len(entries) != 1:
            report("la subrutina necesita una entrada única con su nombre")
        for entry in entries:
            if entry.text.strip().casefold() != page.title.casefold():
                report(f"{entry.ident}: la entrada debe contener sólo el nombre de la subrutina")
            if previous_nodes[entry.ident] or len(next_nodes[entry.ident]) != 1:
                report(f"{entry.ident}: entrada con conexiones incorrectas")
        if len(returns) != 1:
            report("la subrutina necesita exactamente un terminador RETORNAR común")
        for node in nodes.values():
            if node.kind == "return":
                parts = node.text.splitlines()
                if len(parts) < 2 or parts[0].strip() != "RETORNAR":
                    report(f"{node.ident}: indicar RETORNAR y el resultado entregado")
                if next_nodes[node.ident] or not previous_nodes[node.ident]:
                    report(f"{node.ident}: el retorno recibe el flujo y no tiene salida local")
            elif not next_nodes[node.ident]:
                report(f"{node.ident}: salida sin un bloque RETORNAR")
            if node.kind == "term":
                report(f"{node.ident}: distinguir entrada de subrutina y retorno explícito")
            if node.kind == "error":
                lower = node.text.casefold()
                if not any(word in lower for word in ("conservar", "guardar", "registrar", "asignar")):
                    report(f"{node.ident}: describir el estado o la causa que se conserva")
                if "retornar" in lower or "devolver" in lower:
                    report(f"{node.ident}: separar la acción de fallo de su terminador")

        def reachable(seeds, graph):
            seen, pending = set(), list(seeds)
            while pending:
                ident = pending.pop()
                if ident in seen:
                    continue
                seen.add(ident)
                pending.extend(graph[ident] - seen)
            return seen

        from_entry = reachable([n.ident for n in entries], next_nodes)
        to_return = reachable([n.ident for n in returns], previous_nodes)
        for ident in nodes:
            if ident not in from_entry:
                report(f"{ident}: bloque no alcanzable desde la entrada")
            if ident not in to_return:
                report(f"{ident}: no existe una ruta hacia RETORNAR")
        summaries.append({
            "page": page.number, "name": page.title,
            "entry": entries[0].ident if len(entries) == 1 else None,
            "returns": [{"id": n.ident, "result": n.text.split("\n", 1)[-1]} for n in returns],
            "all_nodes_reachable": len(from_entry) == len(nodes),
            "all_nodes_have_return_path": len(to_return) == len(nodes),
        })
    return {"count": len(summaries), "pages": summaries, "issues": sorted(set(issues))}


def _inside(point, node, margin=0):
    x, y = point
    return (node.x-margin < x < node.x+node.w+margin and
            node.y-margin < y < node.y+node.h+margin)


def _through(a, b, node):
    """Intersección con el interior del rectángulo que contiene el símbolo."""
    if a[0] == b[0]:
        return (node.x < a[0] < node.x+node.w and
                max(min(a[1], b[1]), node.y) < min(max(a[1], b[1]), node.y+node.h))
    return (node.y < a[1] < node.y+node.h and
            max(min(a[0], b[0]), node.x) < min(max(a[0], b[0]), node.x+node.w))


def _intersection(a, b, c, d):
    vertical_ab, vertical_cd = a[0] == b[0], c[0] == d[0]
    if vertical_ab == vertical_cd:
        fixed, variable = (0, 1) if vertical_ab else (1, 0)
        if a[fixed] != c[fixed]:
            return None
        low = max(min(a[variable], b[variable]), min(c[variable], d[variable]))
        high = min(max(a[variable], b[variable]), max(c[variable], d[variable]))
        if low > high:
            return None
        if low < high:
            return ("overlap", low, high)
        return (a[0], low) if vertical_ab else (low, a[1])
    if not vertical_ab:
        a, b, c, d = c, d, a, b
    point = (a[0], c[1])
    if (min(a[1], b[1]) <= point[1] <= max(a[1], b[1]) and
            min(c[0], d[0]) <= point[0] <= max(c[0], d[0])):
        return point
    return None


def validate(pages, route):
    issues = []
    total_segments = 0
    for page in pages:
        def report(message):
            issues.append(f"{page.number}: {message}")

        for first, second in combinations(page.nodes.values(), 2):
            if (max(first.x, second.x) < min(first.x+first.w, second.x+second.w) and
                    max(first.y, second.y) < min(first.y+first.h, second.y+second.h)):
                report(f"bloques superpuestos {first.ident}/{second.ident}")
        segments = []
        for index, edge in enumerate(page.edges):
            name = f"{edge.source}->{edge.target}"
            if edge.source not in page.nodes or edge.target not in page.nodes:
                report(f"referencia inexistente {name}")
                continue
            target = page.nodes[edge.target]
            points = route(page, edge)
            if target.kind != "junction":
                expected = (target.x+target.w/2, target.y)
                if edge.into != "t" or points[-1] != expected:
                    report(f"entrada fuera del centro superior {name}")
                previous = next((p for p in reversed(points[:-1]) if p != points[-1]), points[-1])
                if previous[0] != expected[0] or previous[1] >= expected[1]:
                    report(f"flecha final no descendente {name}")
            for a, b in zip(points, points[1:]):
                if a == b:
                    continue
                total_segments += 1
                if a[0] != b[0] and a[1] != b[1]:
                    report(f"tramo diagonal {name}: {a}/{b}")
                if b[1] < a[1]:
                    report(f"tramo ascendente {name}: {a}/{b}")
                for node in page.nodes.values():
                    if node.ident not in (edge.source, edge.target) and _through(a, b, node):
                        report(f"{name} atraviesa {node.ident}")
                segments.append((index, a, b, edge))
        for (i, a, b, e1), (j, c, d, e2) in combinations(segments, 2):
            if i == j:
                continue
            common = {e1.source, e1.target} & {e2.source, e2.target}
            if not common and (a[0] == b[0]) == (c[0] == d[0]):
                fixed, along = (0, 1) if a[0] == b[0] else (1, 0)
                distance = abs(a[fixed]-c[fixed])
                overlap = min(max(a[along], b[along]), max(c[along], d[along])) - max(min(a[along], b[along]), min(c[along], d[along]))
                if 0 < distance < 60 and overlap > 30:
                    report(f"rutas paralelas demasiado cercanas ({distance:g} px): {e1.source}->{e1.target} / {e2.source}->{e2.target}")
            hit = _intersection(a, b, c, d)
            if hit is None:
                continue
            pair = f"{e1.source}->{e1.target} / {e2.source}->{e2.target}"
            if hit[0] == "overlap":
                report(f"tramos superpuestos {pair}")
                continue
            if any(_inside(hit, page.nodes[ident], margin=1) for ident in common):
                continue
            report(f"cruce sin unión explícita {pair}: {hit}")
        connectors = {}
        for node in page.nodes.values():
            if node.kind == "connector":
                connectors.setdefault(node.text, []).append(node)
        for name, nodes in connectors.items():
            if not page.edges:
                # La leyenda muestra símbolos aislados, no un procedimiento.
                continue
            if len(nodes) != 2:
                report(f"conector {name} sin pareja única")
                continue
            incoming = [e for e in page.edges if e.target in {n.ident for n in nodes}]
            outgoing = [e for e in page.edges if e.source in {n.ident for n in nodes}]
            if len(incoming) != 1 or len(outgoing) != 1:
                report(f"conector {name} debe tener una llegada y una salida")
    return {
        "pages": len(pages),
        "nodes": sum(len(p.nodes) for p in pages),
        "edges": sum(len(p.edges) for p in pages),
        "orthogonal_segments": total_segments,
        "issues": sorted(set(issues)),
    }
