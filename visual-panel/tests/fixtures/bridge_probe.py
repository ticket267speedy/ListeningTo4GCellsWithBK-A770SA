"""Puente de pruebas: valida con el puente real y nunca accede a un puerto serie."""

import json
import os
from pathlib import Path
import subprocess
import sys
import time
from datetime import datetime, timezone
from threading import Event, Thread
from uuid import UUID


CELLS = [{"role": "serving", "operator": None, "plmn": "00101", "tac": None,
          "tai": None, "eci": None, "pci": 17, "earfcn": None,
          "rsrp": -94, "rsrq": None, "technology": "LTE"}]


def emit(value):
    print(json.dumps(value), flush=True)


def now():
    return datetime.now(timezone.utc).isoformat()


def protocol_line():
    """Evita bloqueos del cierre y la lectura anticipada de una orden de parada."""
    data = bytearray()
    while True:
        part = os.read(sys.stdin.fileno(), 1)
        if not part or part == b"\n":
            return data.decode("utf-8")
        data.extend(part)


def history_rows(directory, active_id=None):
    rows = []
    if directory.exists():
        for path in directory.glob("*.json"):
            if path.stem == active_id:
                continue
            row = json.loads(path.read_text(encoding="utf-8"))
            if row["status"] == "running":
                row.update(status="uncertain", detail="Sesión interrumpida sin resultado final.")
            rows.append(row)
    rows.sort(key=lambda row: row["started"], reverse=True)
    return rows


def pause_until_timeout():
    until = time.monotonic() + 30
    while time.monotonic() < until:
        with Path(os.environ["PANEL_PROBE_HEARTBEAT"]).open("a", encoding="ascii") as heartbeat:
            heartbeat.write(".")
        time.sleep(0.05)


def main():
    raw = protocol_line()
    request = json.loads(raw)
    action = request.get("action")
    history_dir = Path(os.environ["PANEL_PROBE_HISTORY"])
    if action == "history":
        emit({"result": {"history": history_rows(history_dir)[:20]}})
        return 0
    if action == "history_page":
        page, size = request.get("page"), request.get("size")
        if type(page) is not int or page < 1 or type(size) is not int or not 1 <= size <= 50:
            emit({"error": "Página o tamaño inválidos.", "code": 400})
            return 0
        rows = history_rows(history_dir, request.get("activeId"))
        fields = ("id", "service", "red", "status", "detail", "started", "finished", "log", "observationCount",
                  "smsRequested", "smsAccepted", "smsIndex")
        summaries = [{key: row[key] for key in fields if key in row} for row in rows]
        start = (page - 1) * size
        emit({"result": {"page": page, "size": size, "total": len(rows),
                         "successfulTotal": sum(row["status"] == "passed" for row in rows),
                         "rows": summaries[start:start + size]}})
        return 0
    if action == "history_detail":
        identifier = request.get("id")
        try:
            valid = str(UUID(identifier)) == identifier
        except (ValueError, TypeError, AttributeError):
            valid = False
        if not valid:
            emit({"error": "Identificador inválido.", "code": 400})
            return 0
        row = next((row for row in history_rows(history_dir, request.get("activeId")) if row["id"] == identifier), None)
        emit({"result": row} if row else {"error": "Ensayo no encontrado.", "code": 404})
        return 0
    if action == "finish":
        with Path(os.environ["PANEL_PROBE_LOG"]).open("a", encoding="utf-8") as trace:
            trace.write(json.dumps({"action": "finish", "id": request["id"]}) + "\n")
        path = history_dir / (request["id"] + ".json")
        result = {}
        if path.is_file():
            record = json.loads(path.read_text(encoding="utf-8"))
            record.update(status=request["status"], detail=request["detail"], finished=now())
            if record["service"] == "sms":
                pending = False
                for entry in record["events"]:
                    if entry["event"] == "ENVIO_SMS":
                        pending = True
                    elif entry["event"] == "SMS_ACEPTADO" or entry["event"] == "RX" and entry["detail"].startswith(("+CMS ERROR:", "+CME ERROR:")):
                        pending = False
                complete = record["smsAccepted"] == record["smsRequested"]
                status = "passed" if complete else "uncertain" if pending else "failed"
                if status != request["status"] or record["smsAccepted"] != request.get("smsAccepted"):
                    detail = f"SMS aceptados: {record['smsAccepted']} de {record['smsRequested']}. "
                    detail += "Cierre pendiente de verificar." if complete else (
                        "El SMS en curso pudo salir sin confirmación." if pending else "Tanda incompleta.")
                    record.update(status=status, detail=detail)
            path.write_text(json.dumps(record), encoding="utf-8")
            result = {key: record[key] for key in ("status", "detail", "log", "smsRequested", "smsAccepted", "smsIndex") if key in record}
        emit({"result": result})
        return 0
    if action in ("defaults", "preview"):
        bridge = Path(os.environ["PANEL_TEST_REAL_BRIDGE"])
        completed = subprocess.run([sys.executable, str(bridge)], input=raw, text=True,
                                   capture_output=True, timeout=10)
        sys.stdout.write(completed.stdout)
        sys.stderr.write(completed.stderr)
        return completed.returncode
    if action == "ports":
        emit({"result": {"ports": [{"puerto": "COM_TEST", "candidato_at": True}]}})
        return 0
    if action != "run":
        emit({"error": "Acción de prueba desconocida."})
        return 2

    options = request.get("options", {})
    behavior = options.get("texto_demo", "")
    with Path(os.environ["PANEL_PROBE_LOG"]).open("a", encoding="utf-8") as trace:
        trace.write(json.dumps({"action": action, "id": request.get("id"),
                                "options": options, "pid": os.getpid()}) + "\n")
    monitor = options["servicio"] == "celdas" and behavior.startswith("probe stream")
    stop = Event()
    if monitor:
        def control():
            while True:
                line = protocol_line()
                if not line:
                    return
                command = json.loads(line)
                if command.get("action") == "stop" and command.get("id") == request["id"]:
                    with Path(os.environ["PANEL_PROBE_LOG"]).open("a", encoding="utf-8") as trace:
                        trace.write(json.dumps({"action": "stop", "id": request["id"]}) + "\n")
                    stop.set()

        Thread(target=control, daemon=True).start()
    if behavior in ("probe stream early", "probe stream missing"):
        time.sleep(0.6)
    if behavior in ("probe missing usb", "probe stream missing"):
        emit({"error": "No se encontró el puerto AT de prueba.", "code": 422})
        return 0
    if behavior == "probe admission lost":
        return 0
    if behavior == "probe admission hang":
        pause_until_timeout()
    if behavior == "probe admission wait":
        time.sleep(0.8)
    history_dir.mkdir(parents=True, exist_ok=True)
    record_path = history_dir / (request["id"] + ".json")
    record = {"id": request["id"], "service": options["servicio"], "red": options["red"],
              "status": "running", "detail": "Sesión de prueba admitida.", "started": now(), "events": [],
              "log": record_path.name}
    if options["servicio"] == "celdas":
        record["cells"] = CELLS
    if options["servicio"] == "sms":
        record.update(smsRequested=options.get("cantidad_sms", 1), smsAccepted=0, smsIndex=0)

    def event(name, detail, *, publish=True, **fields):
        entry = {"event": name, "detail": detail, "time": now(), **fields}
        record.update({key: fields[key] for key in ("smsRequested", "smsAccepted", "smsIndex") if key in fields})
        record["events"].append(entry)
        record_path.write_text(json.dumps(record), encoding="utf-8")
        if publish:
            emit(entry)

    event("APERTURA", "Puerto de prueba en memoria.", log=record_path.name,
          **{key: record[key] for key in ("smsRequested", "smsAccepted") if key in record})
    if monitor:
        record.update(observationCount=0, observations=[], cells=[])
        while not stop.is_set():
            count = record["observationCount"] + 1
            cells = [dict(CELLS[0], pci=17 + count % 400)]
            observation = {"time": now(), "detail": f"Lectura de prueba {count}.", "cells": cells}
            record.update(observationCount=count, cells=cells, observedAt=observation["time"])
            record["observations"] = (record["observations"] + [observation])[-20:]
            with (history_dir / (request["id"] + "-observations.jsonl")).open("a", encoding="utf-8") as log:
                log.write(json.dumps(observation) + "\n")
            event("CELDAS", observation["detail"], cells=cells, time=observation["time"])
            if behavior == "probe stream stall":
                pause_until_timeout()
            if behavior == "probe stream limit" and count == 3:
                break
            stop.wait(1.0 if behavior == "probe stream visual" else 0.02)
        # La petición de parada no libera el banco antes de cerrar el hijo.
        time.sleep(0.35)
    if behavior in ("probe lost", "probe zero", "probe hang"):
        event("ENVIO_SMS", "Solicitud del puerto de prueba en memoria.")
        if behavior in ("probe lost", "probe zero"):
            return 2 if behavior == "probe lost" else 0
        pause_until_timeout()
    if behavior == "probe slow":
        time.sleep(0.8)
    if options["servicio"] == "sms" and behavior not in ("probe failed", "probe uncertain"):
        for index in range(1, record["smsRequested"] + 1):
            event("SMS_PROGRESO", f"Enviando SMS {index} de {record['smsRequested']}.",
                  smsRequested=record["smsRequested"], smsAccepted=record["smsAccepted"], smsIndex=index)
            if index == 2 and behavior == "probe batch progress":
                time.sleep(0.6)
            event("ENVIO_SMS", "Solicitud del puerto de prueba en memoria.",
                  publish=not (index == 2 and behavior == "probe batch durable pending"))
            if index == 2:
                if behavior in ("probe batch pending", "probe batch durable pending"):
                    return 2
                if behavior == "probe batch timeout":
                    pause_until_timeout()
                if behavior in ("probe batch rejected", "probe batch cme", "probe batch failed", "probe batch durable rejected"):
                    event("RX", "+CME ERROR: 30" if behavior == "probe batch cme" else "+CMS ERROR: 42",
                          publish=behavior != "probe batch durable rejected")
                    if behavior != "probe batch failed":
                        return 2
                    break
            event("SMS_ACEPTADO", f"SMS aceptado con referencia {index}.",
                  publish=not (index == record["smsRequested"] and behavior == "probe batch durable accepted"),
                  smsRequested=record["smsRequested"], smsAccepted=record["smsAccepted"] + 1, smsIndex=index)
            if index == 1 and behavior == "probe batch partial":
                return 2
        if behavior in ("probe batch complete", "probe batch durable accepted"):
            return 2
    event("CIERRE", "Sesión de prueba cerrada.")
    status = {"probe uncertain": "uncertain", "probe failed": "failed", "probe batch failed": "failed"}.get(behavior, "passed")
    record.update(status=status, detail="Resultado del puente de prueba.", finished=now())
    record_path.write_text(json.dumps(record), encoding="utf-8")
    result = {"status": status, "detail": "Resultado del puente de prueba.", "log": record_path.name}
    result.update({key: record[key] for key in ("smsRequested", "smsAccepted", "smsIndex") if key in record})
    if options["servicio"] == "celdas":
        result["cells"] = record["cells"]
        if monitor:
            result.update({key: record[key] for key in ("observationCount", "observations", "observedAt") if key in record})
    emit({"result": result})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
