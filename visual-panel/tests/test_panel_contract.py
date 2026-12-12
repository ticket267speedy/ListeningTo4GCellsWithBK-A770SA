"""Contrato HTTP del panel con transporte de prueba; no abre hardware ni envía SMS.

Ejecutar después de compilar el JAR: python -m unittest discover -s visual-panel/tests -v
"""

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import queue
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from uuid import uuid4
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from urllib.parse import urlsplit

from fixtures.bridge_probe import CELLS


ROOT = Path(__file__).resolve().parents[2]
PANEL = ROOT / "visual-panel"
TERMINAL = {"passed", "failed", "uncertain"}


class LocalBridgeContract(unittest.TestCase):
    def invoke(self, body, setup=""):
        controller = ROOT / "BK-A7670SA-MASA"
        if not (controller / "panel_bridge.py").is_file():
            self.skipTest("El puente Python todavía no está disponible.")
        script = """
import builtins
import runpy
original_import = builtins.__import__
def guarded_import(name, *args, **kwargs):
    if name == 'serial' or name.startswith('serial.'):
        raise AssertionError('La operación local intentó cargar el transporte serie.')
    return original_import(name, *args, **kwargs)
builtins.__import__ = guarded_import
""" + setup + "\nrunpy.run_path('panel_bridge.py', run_name='__main__')\n"
        completed = subprocess.run([sys.executable, "-B", "-X", "utf8", "-c", script],
                                   cwd=controller, input=json.dumps(body), capture_output=True,
                                   text=True, encoding="utf-8", timeout=5)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        lines = [json.loads(line) for line in completed.stdout.splitlines()]
        self.assertTrue(lines, completed.stderr)
        return lines

    def test_preview_all_services_does_not_even_import_serial(self):
        for service in ("sms", "ping", "http", "celdas"):
            with self.subTest(service=service):
                lines = self.invoke({"action": "preview", "options": {"servicio": service, "destino_sms": "+12025550123"}})
                self.assertTrue(lines[-1]["result"]["executable"])
                self.assertNotIn("mode", lines[-1]["result"])

    def test_defaults_hide_private_values_from_local_configuration(self):
        setup = "import config\nconfig.DESTINO_SMS='+12025550123'\nconfig.USUARIO_APN='privateuser'\nconfig.CLAVE_APN='privatepassword'\n"
        lines = self.invoke({"action": "defaults"}, setup)
        options = lines[-1]["result"]["options"]
        for key in ("destino_sms", "usuario_apn", "clave_apn"):
            self.assertEqual(options[key], "")

    def test_preview_requires_sms_destination_and_does_not_import_serial(self):
        lines = self.invoke({"action": "preview", "options": {"servicio": "sms"}})
        self.assertFalse(lines[-1]["result"]["executable"])

    def test_panel_defaults_and_messages_have_no_sequence(self):
        defaults = self.invoke({"action": "defaults"})[-1]["result"]["options"]
        self.assertEqual(defaults["cantidad_sms"], 1)
        self.assertNotIn("secuencia", defaults)
        for tipo in ("telemetria", "texto"):
            with self.subTest(tipo=tipo):
                result = self.invoke({"action": "preview", "options": {
                    "servicio": "sms", "tipo_demo": tipo, "texto_demo": "Mi prueba", "cantidad_sms": 5}})[-1]["result"]
                self.assertIn("5 mensajes SMS", result["preview"])
                self.assertNotIn("seq=", result["preview"])
                self.assertNotIn("secuencia", result["options"])
                if tipo == "texto":
                    self.assertEqual(result["preview"].splitlines()[-1], "Mi prueba")

    def test_invalid_sms_count_and_legacy_fields_never_import_serial(self):
        invalid = [{"cantidad_sms": value} for value in (0, 6, -1, True, False, 1.5, "2", None)]
        invalid += [{"secuencia": 1}, {"tipo_demo": "contador"}]
        for options in invalid:
            with self.subTest(options=options):
                lines = self.invoke({"action": "run", "id": str(uuid4()), "options": {
                    "servicio": "sms", "destino_sms": "+12025550123", **options}})
                self.assertIn("error", lines[-1])


class PanelContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        jar = PANEL / "target" / "visual-panel.jar"
        java = shutil.which("java")
        if not jar.is_file() or not java:
            raise unittest.SkipTest("Compila visual-panel/target/visual-panel.jar y dispone de Java.")
        settings = subprocess.run([java, "-XshowSettings:properties", "-version"],
                                  capture_output=True, text=True, timeout=5)
        home = re.search(r"^\s*java\.home\s*=\s*(.+)$", settings.stderr, re.MULTILINE)
        if home:
            executable = Path(home.group(1).strip()) / "bin" / ("java.exe" if os.name == "nt" else "java")
            if executable.is_file():
                java = str(executable)
        cls.java = java
        cls.directory = tempfile.TemporaryDirectory(prefix="panel-contract-")
        cls.addClassCleanup(cls.directory.cleanup)
        cls.stage = Path(cls.directory.name)
        cls.jar = cls.stage / "visual-panel.jar"
        shutil.copy2(jar, cls.jar)
        controller = cls.stage / "BK-A7670SA-MASA"
        controller.mkdir()
        shutil.copy2(PANEL / "tests" / "fixtures" / "bridge_probe.py", controller / "panel_bridge.py")
        cls.workdir = cls.stage / "unrelated-working-directory"
        cls.workdir.mkdir()
        cls.trace = cls.stage / "runs.jsonl"
        cls.heartbeat = cls.stage / "heartbeat.txt"
        cls.history_dir = cls.stage / "probe-history"
        cls.env = dict(os.environ, PANEL_PYTHON=sys.executable,
                       PANEL_TEST_REAL_BRIDGE=str(ROOT / "BK-A7670SA-MASA" / "panel_bridge.py"),
                       PANEL_TIMEOUT_SECONDS="2", PANEL_PROBE_LOG=str(cls.trace),
                       PANEL_PROBE_HEARTBEAT=str(cls.heartbeat), PANEL_PROBE_HISTORY=str(cls.history_dir))
        cls.env.pop("PANEL_BRIDGE", None)
        cls.start_server()
        for _ in range(30):
            try:
                code, data = cls.request("GET", "/api/defaults")
                if code == 200:
                    cls.defaults = data["options"]
                    return
            except (URLError, OSError):
                pass
            time.sleep(0.05)
        cls.tearDownClass()
        raise AssertionError("El panel no respondió a defaults.")

    @classmethod
    def start_server(cls):
        cls.base = None
        cls.process = subprocess.Popen([cls.java, "-jar", str(cls.jar), "--port", "0"],
                                       cwd=cls.workdir, env=cls.env,
                                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                       text=True, encoding="utf-8", errors="replace")
        cls.output = []
        lines = queue.Queue()

        def consume():
            for line in cls.process.stdout:
                cls.output.append(line)
                lines.put(line)

        cls.reader = threading.Thread(target=consume, daemon=True)
        cls.reader.start()
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            try:
                line = lines.get(timeout=0.1)
            except queue.Empty:
                if cls.process.poll() is not None:
                    break
                continue
            found = re.search(r"http://(?:127\.0\.0\.1|localhost):\d+", line)
            if found:
                cls.base = found.group(0)
                break
        if not cls.base:
            cls.stop_server()
            raise AssertionError("El panel no anunció su dirección local: " + "".join(cls.output))

    @classmethod
    def stop_server(cls):
        if cls.process.poll() is None:
            cls.process.terminate()
            cls.process.wait(timeout=5)
        cls.reader.join(timeout=1)
        cls.process.stdout.close()

    @classmethod
    def tearDownClass(cls):
        cls.stop_server()
        cls.directory.cleanup()

    @classmethod
    def request(cls, method, path, body=None, raw=None, content_type="application/json", headers=None):
        payload = raw if raw is not None else (json.dumps(body).encode("utf-8") if body is not None else None)
        request = Request(cls.base + path, data=payload, method=method,
                          headers={"Content-Type": content_type, **(headers or {})})
        try:
            response = urlopen(request, timeout=8)
        except HTTPError as error:
            response = error
        with response:
            data = response.read().decode("utf-8")
            try:
                parsed = json.loads(data)
            except json.JSONDecodeError:
                parsed = {"text": data}
            return response.status, parsed

    def calls(self):
        if not self.trace.exists():
            return []
        return [json.loads(line) for line in self.trace.read_text(encoding="utf-8").splitlines()]

    def runs(self):
        return [call for call in self.calls() if call["action"] == "run"]

    def preview(self, **changes):
        options = dict(self.defaults, destino_sms="+12025550123")
        options.update(changes)
        if options["servicio"] == "celdas" and "red" not in changes:
            options["red"] = "actual"
        status, body = self.request("POST", "/api/preview", {"options": options})
        self.assertEqual(status, 200, body)
        self.assertTrue(body.get("executable"), body)
        self.assertIsInstance(body.get("token"), str, body)
        return body["token"]

    def terminal(self, identifier, timeout=8):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            code, state = self.request("GET", "/api/state")
            self.assertEqual(code, 200, state)
            entries = [state.get("active")] + state.get("history", [])
            for entry in entries:
                if entry and entry.get("id") == identifier and entry.get("status") in TERMINAL:
                    return entry
            time.sleep(0.03)
        self.fail(f"El ensayo {identifier} no alcanzó un estado terminal: {state}")

    def start(self, token):
        code, response = self.request("POST", "/api/run", {"token": token})
        self.assertEqual(code, 202, response)

    def rejected(self, identifier, timeout=8):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            code, state = self.request("GET", "/api/state")
            self.assertEqual(code, 200, state)
            error = state.get("lastError")
            if state.get("active") is None and error and error.get("id") == identifier:
                self.assertTrue(error.get("detail"), error)
                self.assertTrue(error.get("time"), error)
                return state
            time.sleep(0.03)
        self.fail(f"La conexión {identifier} no terminó como error de admisión: {state}")

    def observing(self, identifier, minimum=1, timeout=5):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            code, state = self.request("GET", "/api/state")
            self.assertEqual(code, 200, state)
            active = state.get("active")
            if active and active.get("id") == identifier and active.get("observationCount", 0) >= minimum:
                return active
            time.sleep(0.02)
        self.fail(f"El monitor {identifier} no publicó {minimum} observaciones: {state}")

    def stop_monitor(self, identifier):
        code, body = self.request("POST", "/api/stop", {"id": identifier})
        self.assertEqual(code, 200, body)
        self.assertEqual(body, {"id": identifier, "stopRequested": True})

    def test_admission_failures_create_neither_history_nor_logs(self):
        for behavior in ("probe missing usb", "probe admission lost", "probe admission hang"):
            with self.subTest(behavior=behavior):
                before_calls = len(self.runs())
                _, before_state = self.request("GET", "/api/state")
                before_files = set(self.history_dir.glob("*.json"))
                token = self.preview(texto_demo=behavior)
                self.start(token)
                state = self.rejected(token)
                self.assertEqual(state["history"], before_state["history"])
                self.assertEqual(set(self.history_dir.glob("*.json")), before_files)
                if behavior == "probe missing usb":
                    self.assertEqual(state["lastError"]["code"], 422)
                self.assertEqual(self.request("POST", "/api/run", {"token": token})[0], 409)
                self.assertEqual(len(self.runs()) - before_calls, 1)
                self.assertFalse(any(call["action"] == "finish" and call["id"] == token for call in self.calls()))

    def test_defaults_and_all_service_parameters_reach_one_process(self):
        for service in ("sms", "ping", "http", "celdas"):
            with self.subTest(service=service):
                before = len(self.runs())
                options = dict(servicio=service, red="actual" if service == "celdas" else "gsm", baudios=57600, espera_registro=300,
                               espera_prompt_sms=60, espera_envio_sms=120, bytes_ping=188,
                               tiempo_ping_ms=100000, conexion_http=120, recepcion_http=120,
                               destino_ping="8.8.8.8", url_http="http://example.test/check",
                               tipo_demo="texto", texto_demo="probe ready")
                token = self.preview(**options)
                self.start(token)
                result = self.terminal(token)
                self.assertEqual(result["status"], "passed")
                if service == "celdas":
                    self.assertEqual(result["cells"], CELLS)
                calls = self.runs()[before:]
                self.assertEqual(len(calls), 1)
                self.assertEqual(calls[0]["id"], token)
                self.assertNotIn("mode", calls[0])
                for key, value in options.items():
                    self.assertEqual(calls[0]["options"][key], value, key)

    def test_baud_rates_are_discrete_and_invalid_value_starts_no_execution(self):
        before = len(self.runs())
        code, defaults = self.request("GET", "/api/defaults")
        self.assertEqual(code, 200, defaults)
        self.assertEqual(defaults["baudRates"], [9600, 19200, 38400, 57600, 115200, 230400, 460800, 921600])
        self.assertEqual(defaults["options"]["baudios"], 115200)
        code, response = self.request("POST", "/api/preview",
                                      {"options": dict(defaults["options"], baudios=115201)})
        self.assertEqual(code, 400, response)
        self.assertNotIn("token", response)
        self.assertEqual(len(self.runs()), before)

    def test_invalid_parameters_rejected_without_execution(self):
        before = len(self.runs())
        cases = [("servicio", "both"), ("servicio", ["sms", "celdas"]),
                 ("red", "5g"), ("baudios", True), ("baudios", None),
                 ("baudios", 115200.5), ("espera_registro", 0), ("espera_registro", 301),
                 ("cantidad_sms", 0), ("cantidad_sms", 6), ("cantidad_sms", True),
                 ("cantidad_sms", 2.5), ("cantidad_sms", "2"), ("cantidad_sms", None),
                 ("bytes_ping", 189), ("tiempo_ping_ms", 9999), ("conexion_http", 121),
                 ("recepcion_http", 1), ("destino_sms", "+1\rAT+CFUN=0"),
                 ("url_http", "http://user:password@example.test/"),
                 ("url_http", "http://example.test/#fragment")]
        for key, value in cases:
            with self.subTest(key=key, value=value):
                code, body = self.request("POST", "/api/preview",
                                          {"options": dict(self.defaults, **{key: value})})
                self.assertGreaterEqual(code, 400, body)
                self.assertLess(code, 500, body)
        self.assertEqual(len(self.runs()), before)

    def test_sms_preview_accepts_normal_text_and_describes_long_messages(self):
        before = len(self.runs())
        for message, parts in (("Hola Luis :)\n¡Perú y Brasil!", 1), ("x" * 161, 2)):
            with self.subTest(message=message):
                code, body = self.request("POST", "/api/preview", {"options": dict(
                    self.defaults, servicio="sms", tipo_demo="texto", texto_demo=message,
                    destino_sms="+12025550123", cantidad_sms=2)})
                self.assertEqual(code, 200, body)
                self.assertTrue(body["preview"].endswith(message))
                self.assertEqual(body["smsParts"], parts)
                self.assertTrue(body["executable"])
        self.assertEqual(len(self.runs()), before)

    def test_validation_reports_the_field_without_starting_a_trial(self):
        before = len(self.runs())
        for field, value in (("texto_demo", ""), ("texto_demo", "\U0001f600"),
                             ("cantidad_sms", 6), ("destino_sms", "123"), ("espera_registro", 0)):
            with self.subTest(field=field, value=value):
                options = dict(self.defaults, servicio="sms", tipo_demo="texto", texto_demo="Hola Luis :)")
                options[field] = value
                code, body = self.request("POST", "/api/preview", {"options": options})
                self.assertEqual(code, 400, body)
                self.assertEqual(body["field"], field)
                self.assertNotIn("token", body)
        self.assertEqual(len(self.runs()), before)

    def test_bad_json_and_missing_explicit_execution_are_rejected(self):
        before = len(self.runs())
        for raw in (b"{", b"[]", b"null", b"{}{}", b'{"options":{},"options":{}}',
                    b'{"options":{"baudios":NaN}}'):
            with self.subTest(raw=raw):
                code, body = self.request("POST", "/api/preview", raw=raw)
                self.assertGreaterEqual(code, 400, body)
                self.assertLess(code, 500, body)
        for payload in ({}, {"token": "absent"}, {"options": self.defaults}):
            code, body = self.request("POST", "/api/run", payload)
            self.assertGreaterEqual(code, 400, body)
            self.assertLess(code, 500, body)
        code, body = self.request("POST", "/api/preview", {"options": self.defaults, "mode": "unused"})
        self.assertEqual(code, 400, body)
        self.assertEqual(len(self.runs()), before)

    def test_request_size_and_content_type_are_enforced(self):
        before = len(self.runs())
        code, body = self.request("POST", "/api/preview", raw=b'{"padding":"' + b"x" * 17000 + b'"}')
        self.assertEqual(code, 413, body)
        code, body = self.request("POST", "/api/run", {"token": "absent"}, content_type="text/plain")
        self.assertEqual(code, 415, body)
        self.assertEqual(len(self.runs()), before)

    def test_origin_host_form_encoding_and_wrong_method_are_rejected(self):
        before = len(self.runs())
        token = self.preview(texto_demo="probe ready")
        cases = [("POST", {"Origin": "https://example.test"}, "application/json", 403),
                 ("POST", {"Host": "example.test"}, "application/json", 403),
                 ("POST", {}, "application/x-www-form-urlencoded", 415),
                 ("GET", {}, "application/json", 405)]
        for method, headers, content_type, expected in cases:
            with self.subTest(method=method, headers=headers, content_type=content_type):
                code, body = self.request(method, "/api/run", {"token": token},
                                          headers=headers, content_type=content_type)
                self.assertEqual(code, expected, body)
        self.assertEqual(len(self.runs()), before)

    def test_timeout_configuration_rejects_invalid_limits(self):
        for limit in ("0", "3601", "invalid"):
            with self.subTest(limit=limit):
                process = subprocess.run([self.java, "-jar", str(self.jar), "--port", "0"],
                                         cwd=self.workdir, env=dict(self.env, PANEL_TIMEOUT_SECONDS=limit),
                                         capture_output=True, text=True, timeout=15)
                self.assertNotEqual(process.returncode, 0)
                self.assertNotIn("http://127.0.0.1:", process.stdout)
                if limit in ("0", "3601"):
                    self.assertIn("entre 1 y 3600", process.stdout + process.stderr)

    def test_parallel_starts_allow_exactly_one_service(self):
        before = len(self.runs())
        tokens = [self.preview(servicio=service, texto_demo="probe slow") for service in ("sms", "http", "celdas")]
        barrier = threading.Barrier(3)

        def start(token):
            barrier.wait(timeout=3)
            return self.request("POST", "/api/run", {"token": token})

        with ThreadPoolExecutor(max_workers=3) as executor:
            responses = list(executor.map(start, tokens))
        self.assertEqual(sorted(code for code, _ in responses), [202, 409, 409], responses)
        accepted = tokens[next(i for i, (code, _) in enumerate(responses) if code == 202)]
        self.assertEqual(self.terminal(accepted)["status"], "passed")
        self.assertEqual(len(self.runs()) - before, 1)

    def test_pending_usb_admission_keeps_the_bench_exclusive(self):
        before = len(self.runs())
        first = self.preview(texto_demo="probe admission wait")
        second = self.preview(servicio="http", texto_demo="probe ready")
        self.start(first)
        code, body = self.request("POST", "/api/run", {"token": second})
        self.assertEqual(code, 409, body)
        self.assertEqual(self.terminal(first)["status"], "passed")
        self.assertEqual(len(self.runs()) - before, 1)

    def test_monitor_stream_keeps_twenty_snapshots_and_stops_one_session(self):
        before = len(self.runs())
        token = self.preview(servicio="celdas", texto_demo="probe stream live")
        other = self.preview(servicio="sms", texto_demo="probe ready")
        self.start(token)
        active = self.observing(token, minimum=25)
        self.assertEqual(active["status"], "running")
        self.assertEqual(len(active["observations"]), 20)
        self.assertEqual(active["cells"], active["observations"][-1]["cells"])
        self.assertEqual(active["observedAt"], active["observations"][-1]["time"])
        self.assertEqual(self.request("POST", "/api/stop", {"id": str(uuid4())})[0], 409)
        self.stop_monitor(token)
        _, closing = self.request("GET", "/api/state")
        self.assertTrue(closing["active"]["stopRequested"])
        self.assertEqual(self.request("POST", "/api/run", {"token": other})[0], 409)
        result = self.terminal(token)
        self.assertEqual(result["status"], "passed")
        self.assertGreaterEqual(result["observationCount"], 25)
        self.assertEqual(len(result["observations"]), 20)
        self.assertEqual(result["cells"], result["observations"][-1]["cells"])
        self.assertEqual(result["observedAt"], result["observations"][-1]["time"])
        self.assertTrue(result.get("log"))
        snapshots = (self.history_dir / (token + "-observations.jsonl")).read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(snapshots), result["observationCount"])
        self.assertEqual(len(self.runs()) - before, 1)
        self.assertEqual(sum(call["action"] == "stop" and call["id"] == token for call in self.calls()), 1)
        self.assertEqual(self.request("POST", "/api/stop", {"id": token})[0], 409)
        self.assertEqual(self.request("POST", "/api/run", {"token": token})[0], 409)

    def test_monitor_early_and_repeated_stop_is_delivered_once(self):
        before = len(self.runs())
        token = self.preview(servicio="celdas", texto_demo="probe stream early")
        self.start(token)
        self.stop_monitor(token)
        self.stop_monitor(token)
        _, state = self.request("GET", "/api/state")
        self.assertTrue(state["active"]["stopRequested"])
        self.assertIn(state["active"]["status"], ("connecting", "running"))
        result = self.terminal(token)
        self.assertEqual(result["status"], "passed")
        self.assertEqual(result.get("observationCount", 0), 0)
        self.assertEqual(len(self.runs()) - before, 1)
        self.assertEqual(sum(call["action"] == "stop" and call["id"] == token for call in self.calls()), 1)
        self.assertEqual(sum(event["event"] == "APERTURA" for event in result["events"]), 1)
        self.assertEqual(sum(event["event"] == "CIERRE" for event in result["events"]), 1)

    def test_monitor_stop_before_missing_usb_still_creates_no_trial(self):
        _, initial = self.request("GET", "/api/state")
        files = set(self.history_dir.glob("*"))
        token = self.preview(servicio="celdas", texto_demo="probe stream missing")
        self.start(token)
        self.stop_monitor(token)
        result = self.rejected(token)
        self.assertEqual(result["lastError"]["code"], 422)
        self.assertEqual(result["history"], initial["history"])
        self.assertEqual(set(self.history_dir.glob("*")), files)
        self.assertFalse(any(call["action"] == "finish" and call["id"] == token for call in self.calls()))

    def test_stop_is_reserved_for_cell_monitor(self):
        self.assertEqual(self.request("POST", "/api/stop", {"id": str(uuid4())})[0], 409)
        for service in ("sms", "ping", "http"):
            with self.subTest(service=service):
                token = self.preview(servicio=service, texto_demo="probe slow")
                self.start(token)
                code, body = self.request("POST", "/api/stop", {"id": token})
                self.assertEqual(code, 409, body)
                self.assertEqual(self.terminal(token)["status"], "passed")
                self.assertFalse(any(call["action"] == "stop" and call["id"] == token for call in self.calls()))

    def test_monitor_timeout_preserves_last_observation_and_stops_child(self):
        before = len(self.runs())
        token = self.preview(servicio="celdas", texto_demo="probe stream stall")
        self.start(token)
        active = self.observing(token)
        result = self.terminal(token)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["cells"], active["cells"])
        self.assertEqual(result["observationCount"], 1)
        self.assertEqual(len(result["observations"]), 1)
        size = self.heartbeat.stat().st_size
        time.sleep(0.2)
        self.assertEqual(self.heartbeat.stat().st_size, size)
        self.assertEqual(len(self.runs()) - before, 1)
        self.assertEqual(self.request("POST", "/api/stop", {"id": token})[0], 409)

    def test_consumed_token_cannot_repeat_after_success(self):
        before = len(self.runs())
        token = self.preview(texto_demo="probe ready")
        self.start(token)
        self.terminal(token)
        code, body = self.request("POST", "/api/run", {"token": token})
        self.assertEqual(code, 409, body)
        time.sleep(0.1)
        self.assertEqual(len(self.runs()) - before, 1)

    def test_evicted_preview_is_not_executable(self):
        before = len(self.runs())
        first = self.preview(texto_demo="probe ready")
        for _ in range(16):
            self.preview(texto_demo="probe ready")
        code, body = self.request("POST", "/api/run", {"token": first})
        self.assertEqual(code, 409, body)
        self.assertEqual(len(self.runs()), before)

    def test_lost_http_reply_is_recovered_by_id_without_resubmission(self):
        before = len(self.runs())
        token = self.preview(texto_demo="probe slow")
        destination = urlsplit(self.base)
        body = json.dumps({"token": token}).encode("utf-8")
        head = (f"POST /api/run HTTP/1.1\r\nHost: {destination.netloc}\r\n"
                f"Content-Type: application/json\r\nContent-Length: {len(body)}\r\n"
                "Connection: close\r\n\r\n").encode("ascii")
        with socket.create_connection((destination.hostname, destination.port), timeout=3) as connection:
            connection.sendall(head + body)
            connection.shutdown(socket.SHUT_WR)
        self.assertEqual(self.terminal(token)["status"], "passed")
        self.assertEqual(self.request("POST", "/api/run", {"token": token})[0], 409)
        self.assertEqual(len(self.runs()) - before, 1)

    def test_explicit_failure_and_uncertainty_are_terminal_without_retry(self):
        for behavior, status in (("probe failed", "failed"), ("probe uncertain", "uncertain")):
            with self.subTest(status=status):
                before = len(self.runs())
                token = self.preview(texto_demo=behavior)
                self.start(token)
                result = self.terminal(token)
                self.assertEqual(result["status"], status)
                self.assertEqual(self.request("POST", "/api/run", {"token": token})[0], 409)
                time.sleep(0.1)
                self.assertEqual(len(self.runs()) - before, 1)

    def test_lost_result_after_submission_is_uncertain_and_never_restarted(self):
        for behavior in ("probe lost", "probe zero"):
            with self.subTest(behavior=behavior):
                before = len(self.runs())
                token = self.preview(texto_demo=behavior)
                self.start(token)
                result = self.terminal(token)
                self.assertEqual(result["status"], "uncertain", result)
                self.assertEqual(self.request("POST", "/api/run", {"token": token})[0], 409)
                time.sleep(0.15)
                self.assertEqual(len(self.runs()) - before, 1)

    def test_sms_batch_progress_survives_state_reads_and_history(self):
        before = len(self.runs())
        token = self.preview(cantidad_sms=3, texto_demo="probe batch progress")
        self.start(token)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            _, state = self.request("GET", "/api/state")
            active = state.get("active")
            if active and active.get("id") == token and active.get("smsIndex") == 2:
                break
            time.sleep(0.02)
        else:
            self.fail(f"La tanda no publicó el progreso intermedio: {state}")
        self.assertEqual((active["smsRequested"], active["smsAccepted"]), (3, 1))
        self.assertEqual(active["detail"], "Enviando SMS 2 de 3.")
        progress = [event for event in active["events"] if event["event"] == "SMS_PROGRESO"][-1]
        self.assertEqual((progress["smsRequested"], progress["smsAccepted"], progress["smsIndex"]), (3, 1, 2))
        self.assertEqual(self.request("GET", "/api/history/" + token)[0], 404)
        _, restored = self.request("GET", "/api/state")
        restored_entry = next(row for row in [restored["active"], *restored["history"]]
                              if row and row["id"] == token)
        self.assertEqual(restored_entry["smsRequested"], 3)
        self.assertGreaterEqual(restored_entry["smsAccepted"], 1)
        result = self.terminal(token)
        self.assertEqual((result["status"], result["smsRequested"], result["smsAccepted"]), ("passed", 3, 3))
        code, detail = self.request("GET", "/api/history/" + token)
        self.assertEqual(code, 200, detail)
        self.assertEqual((detail["smsRequested"], detail["smsAccepted"]), (3, 3))
        self.assertEqual(len(self.runs()) - before, 1)

    def test_sms_batch_failure_and_lost_result_preserve_confirmed_count(self):
        cases = (("probe batch partial", "failed", 1),
                 ("probe batch pending", "uncertain", 1),
                 ("probe batch rejected", "failed", 1),
                 ("probe batch cme", "failed", 1),
                 ("probe batch failed", "failed", 1),
                 ("probe batch timeout", "uncertain", 1),
                 ("probe batch complete", "passed", 3))
        for behavior, status, accepted in cases:
            with self.subTest(behavior=behavior):
                before = len(self.runs())
                token = self.preview(cantidad_sms=3, texto_demo=behavior)
                self.start(token)
                result = self.terminal(token)
                self.assertEqual((result["status"], result["smsRequested"], result["smsAccepted"]),
                                 (status, 3, accepted))
                if behavior == "probe batch complete":
                    self.assertIn("Cierre pendiente", result["detail"])
                code, detail = self.request("GET", "/api/history/" + token)
                self.assertEqual(code, 200, detail)
                self.assertEqual((detail["status"], detail["smsRequested"], detail["smsAccepted"]),
                                 (status, 3, accepted))
                _, page = self.request("GET", "/api/history?page=1&size=1")
                self.assertEqual(page["rows"][0]["id"], token)
                self.assertEqual((page["rows"][0]["smsRequested"], page["rows"][0]["smsAccepted"]), (3, accepted))
                self.assertEqual(self.request("POST", "/api/run", {"token": token})[0], 409)
                self.assertEqual(len(self.runs()) - before, 1)

    def test_sms_finish_reconciles_events_written_before_ipc_loss(self):
        cases = (("probe batch durable accepted", "passed", 3, "SMS_ACEPTADO"),
                 ("probe batch durable pending", "uncertain", 1, "ENVIO_SMS"),
                 ("probe batch durable rejected", "failed", 1, "RX"))
        for behavior, status, accepted, hidden_event in cases:
            with self.subTest(behavior=behavior):
                before = len(self.runs())
                token = self.preview(cantidad_sms=3, texto_demo=behavior)
                self.start(token)
                result = self.terminal(token)
                code, detail = self.request("GET", "/api/history/" + token)
                self.assertEqual(code, 200, detail)
                self.assertEqual((result["status"], result["smsRequested"], result["smsAccepted"]),
                                 (status, 3, accepted))
                self.assertEqual((detail["status"], detail["smsRequested"], detail["smsAccepted"]),
                                 (status, 3, accepted))
                self.assertEqual(result["detail"], detail["detail"])
                visible_count = sum(entry["event"] == hidden_event for entry in result["events"])
                durable_count = sum(entry["event"] == hidden_event for entry in detail["events"])
                self.assertEqual(durable_count, visible_count + 1)
                self.assertEqual(self.request("POST", "/api/run", {"token": token})[0], 409)
                self.assertEqual(len(self.runs()) - before, 1)

    def test_timeout_ends_child_before_allowing_next_run(self):
        before = len(self.runs())
        token = self.preview(texto_demo="probe hang")
        started = time.monotonic()
        self.start(token)
        result = self.terminal(token)
        self.assertEqual(result["status"], "uncertain", result)
        self.assertLess(time.monotonic() - started, 7)
        self.assertTrue(self.heartbeat.exists(), "El puente no alcanzó la fase de escritura simulada.")
        size = self.heartbeat.stat().st_size
        time.sleep(0.2)
        self.assertEqual(self.heartbeat.stat().st_size, size, "El proceso sigue vivo después del estado terminal.")
        self.assertEqual(len(self.runs()) - before, 1)
        next_token = self.preview(texto_demo="probe ready")
        self.start(next_token)
        self.assertEqual(self.terminal(next_token)["status"], "passed")

    def test_preview_and_history_do_not_expose_private_parameters(self):
        private = {"destino_sms": "+12025550123", "usuario_apn": "privateuser",
                   "clave_apn": "privatepassword"}
        options = dict(self.defaults, **private, perfil_datos="personalizado", autenticacion="pap",
                       apn_personalizado="example.test", texto_demo="probe ready")
        code, preview = self.request("POST", "/api/preview", {"options": options})
        self.assertEqual(code, 200, preview)
        self.start(preview["token"])
        self.terminal(preview["token"])
        _, state = self.request("GET", "/api/state")
        visible = json.dumps(preview) + json.dumps(state)
        for value in private.values():
            self.assertNotIn(value, visible)

    def test_history_paginates_all_results_and_excludes_the_active_monitor(self):
        panel = self.__class__
        original_history = panel.history_dir
        seeded_history = panel.stage / "paginated-history"
        seeded_history.mkdir()
        identifiers = []
        for index in range(23):
            identifier = str(uuid4())
            identifiers.append(identifier)
            row = {"id": identifier, "service": "celdas", "red": "actual",
                   "status": "passed" if index == 0 else "failed", "detail": f"Registro {index}",
                   "started": f"2026-01-{index + 1:02d}T10:00:00Z",
                   "finished": f"2026-01-{index + 1:02d}T10:01:00Z",
                   "log": identifier + ".jsonl", "events": [], "cells": CELLS,
                   "observationCount": 1}
            (seeded_history / (identifier + ".json")).write_text(json.dumps(row), encoding="utf-8")
        before = len(self.runs())
        panel.stop_server()
        panel.history_dir = seeded_history
        panel.env["PANEL_PROBE_HISTORY"] = str(seeded_history)
        try:
            panel.start_server()
            _, state = self.request("GET", "/api/state")
            self.assertEqual(len(state["history"]), 20)
            self.assertTrue(all(row["status"] == "failed" for row in state["history"]))
            self.assertTrue(state["hasSuccessfulTrials"], "El éxito anterior a la caché también habilita el historial.")
            collected = []
            for page, expected_count in ((1, 10), (2, 10), (3, 3), (4, 0)):
                code, result = self.request("GET", f"/api/history?page={page}&size=10")
                self.assertEqual(code, 200, result)
                self.assertEqual((result["page"], result["size"], result["total"]), (page, 10, 23))
                self.assertEqual(result["successfulTotal"], 1)
                self.assertEqual(len(result["rows"]), expected_count)
                collected.extend(row["id"] for row in result["rows"])
                self.assertTrue(all("events" not in row and "cells" not in row for row in result["rows"]))
            self.assertEqual(collected, identifiers[::-1])
            for query in ("page=0", "page=abc", "size=0", "size=51", "size=abc"):
                self.assertEqual(self.request("GET", "/api/history?" + query)[0], 400, query)
            self.assertEqual(self.request("GET", "/api/history/invalid-id")[0], 400)
            self.assertEqual(self.request("GET", "/api/history/" + str(uuid4()))[0], 404)
            code, detail = self.request("GET", "/api/history/" + identifiers[0])
            self.assertEqual(code, 200, detail)
            self.assertEqual(detail["cells"], CELLS)
            self.assertEqual(detail["status"], "passed")
            self.assertEqual(len(self.runs()), before)

            token = self.preview(servicio="celdas", texto_demo="probe stream live")
            self.start(token)
            self.observing(token)
            self.assertEqual(self.request("GET", "/api/history/" + token)[0], 404)
            code, page = self.request("GET", "/api/history?page=1&size=50")
            self.assertEqual(code, 200, page)
            self.assertEqual(page["total"], 23)
            self.assertNotIn(token, [row["id"] for row in page["rows"]])
            self.stop_monitor(token)
            completed = self.terminal(token)
            self.assertEqual(completed["status"], "passed")
            code, detail = self.request("GET", "/api/history/" + token)
            self.assertEqual(code, 200, detail)
            self.assertEqual(detail["cells"], completed["cells"])
            self.assertEqual(detail["observationCount"], completed["observationCount"])
            _, page = self.request("GET", "/api/history?page=1&size=50")
            self.assertEqual((page["total"], page["successfulTotal"]), (24, 2))
            self.assertEqual(len(self.runs()) - before, 1)
        finally:
            panel.stop_server()
            panel.history_dir = original_history
            panel.env["PANEL_PROBE_HISTORY"] = str(original_history)
            panel.start_server()

    def test_restart_recovers_only_admitted_results_without_reexecution(self):
        accepted = self.preview(servicio="celdas", texto_demo="probe stream limit")
        self.start(accepted)
        accepted_result = self.terminal(accepted)
        self.assertEqual(accepted_result["status"], "passed")
        self.assertEqual(accepted_result["observationCount"], 3)
        uncertain = self.preview(cantidad_sms=3, texto_demo="probe batch pending")
        self.start(uncertain)
        uncertain_result = self.terminal(uncertain)
        self.assertEqual(uncertain_result["status"], "uncertain")
        self.assertEqual((uncertain_result["smsRequested"], uncertain_result["smsAccepted"]), (3, 1))
        rejected = self.preview(texto_demo="probe missing usb")
        self.start(rejected)
        self.rejected(rejected)
        before = len(self.runs())
        self.__class__.stop_server()
        self.__class__.start_server()
        code, state = self.request("GET", "/api/state")
        self.assertEqual(code, 200, state)
        rows = {row["id"]: row for row in state["history"]}
        self.assertEqual(rows[accepted]["status"], "passed")
        self.assertEqual(rows[accepted]["cells"], accepted_result["cells"])
        self.assertEqual(rows[accepted]["observationCount"], 3)
        code, detail = self.request("GET", "/api/history/" + accepted)
        self.assertEqual(code, 200, detail)
        self.assertEqual(detail["observations"], accepted_result["observations"])
        self.assertEqual(detail["observationCount"], 3)
        self.assertEqual(rows[uncertain]["status"], "uncertain")
        self.assertEqual((rows[uncertain]["smsRequested"], rows[uncertain]["smsAccepted"]), (3, 1))
        self.assertNotIn(rejected, rows)
        self.assertIsNone(state["active"])
        self.assertEqual(self.request("POST", "/api/run", {"token": accepted})[0], 409)
        self.assertEqual(len(self.runs()), before)
        self.assertTrue(all("mode" not in row for row in rows.values()))


if __name__ == "__main__":
    unittest.main()
