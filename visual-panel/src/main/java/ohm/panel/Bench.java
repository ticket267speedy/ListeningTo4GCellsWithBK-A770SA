package ohm.panel;

import com.fasterxml.jackson.databind.node.*;
import java.time.*;
import java.util.*;
import java.util.concurrent.*;

final class Bench {
    private record Preview(ObjectNode request, Instant expires) {}
    private final LinkedHashMap<String, Preview> previews = new LinkedHashMap<>();
    private final ArrayDeque<ObjectNode> history = new ArrayDeque<>();
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private final Bridge bridge;
    private final int runTimeout;
    private ObjectNode active;
    private ObjectNode lastError;
    private Bridge.Observation observation;
    private boolean submitted;
    private boolean closing;
    private boolean hasSuccessfulTrials;
    private long sessionGeneration;

    Bench(Bridge bridge, int runTimeout) {
        this.bridge = bridge;
        this.runTimeout = runTimeout;
        try {
            utility("history").path("history").forEach(row -> {
                if (row instanceof ObjectNode job && history.size() < 20) history.add(job);
            });
            hasSuccessfulTrials = historical(Panel.object().put("action", "history_page").put("page", 1).put("size", 1))
                    .path("successfulTotal").asInt() > 0;
        } catch (Panel.Problem error) {
            lastError = problem("", error.code, "No se pudo leer el historial. " + error.getMessage());
        }
    }

    ObjectNode utility(String action) {
        return bridge.call(Panel.object().put("action", action), 15, event -> {});
    }

    ObjectNode historical(ObjectNode query) {
        for (int attempt = 0; attempt < 3; attempt++) {
            long generation;
            synchronized (this) {
                generation = sessionGeneration;
                if (active != null) query.put("activeId", active.path("id").asText());
                else query.remove("activeId");
            }
            var response = bridge.call(query, 30, event -> {});
            synchronized (this) {
                // Descarta una lectura que pudo observar un JSONL recién abierto antes de su RESULTADO.
                if (generation == sessionGeneration) return response;
            }
        }
        throw new Panel.Problem(409, "El historial cambió durante la consulta. Actualiza la página.");
    }

    ObjectNode preview(ObjectNode body) {
        if (body.size() != 1 || !(body.get("options") instanceof ObjectNode options)) {
            throw new Panel.Problem(400, "Proporciona únicamente los parámetros del ensayo.");
        }
        var result = bridge.call(body.deepCopy().put("action", "preview"), 15, event -> {});
        var validated = result.remove("options");
        // Congela los valores resueltos de config.py incluso si el archivo cambia antes de ejecutar.
        var frozen = validated instanceof ObjectNode all ? all.deepCopy() : Panel.object();
        frozen.setAll(options);
        var request = Panel.object().put("action", "run");
        request.set("options", frozen);
        if (result.path("executable").asBoolean()) {
            synchronized (this) {
                expirePreviews();
                if (previews.size() >= 16) previews.remove(previews.keySet().iterator().next());
                String token = UUID.randomUUID().toString();
                previews.put(token, new Preview(request, Instant.now().plusSeconds(600)));
                result.put("token", token);
            }
        }
        return result;
    }

    private void expirePreviews() {
        previews.values().removeIf(p -> p.expires.isBefore(Instant.now()));
    }

    synchronized ObjectNode run(ObjectNode body) {
        if (body.size() != 1 || !body.path("token").isTextual()) {
            throw new Panel.Problem(400, "La ejecución requiere el identificador de la vista previa.");
        }
        if (closing || active != null) throw new Panel.Problem(409, "Hay un ensayo activo o el panel se está cerrando.");
        expirePreviews();
        String id = body.get("token").textValue();
        var preview = previews.remove(id);
        if (preview == null) throw new Panel.Problem(409, "Vista previa vencida o ya utilizada. Consulta el historial.");
        var request = preview.request.put("id", id);
        sessionGeneration++;
        active = Panel.object().put("id", id)
                .put("service", request.path("options").path("servicio").asText())
                .put("red", request.path("options").path("red").asText())
                .put("status", "connecting").put("detail", "Comprobando puerto AT e identidad de la placa.")
                .put("started", Instant.now().toString());
        active.putArray("events");
        if (active.path("service").asText().equals("sms")) {
            active.put("smsRequested", request.path("options").path("cantidad_sms").asInt(1))
                    .put("smsAccepted", 0).put("smsIndex", 0);
        }
        observation = null;
        if (active.path("service").asText().equals("celdas")) {
            observation = new Bridge.Observation(id);
            active.put("stopRequested", false).put("observationCount", 0);
            active.putArray("observations");
        }
        var control = observation;
        submitted = false;
        lastError = null;
        var reply = active.deepCopy();
        worker.submit(() -> execute(id, request, control));
        return reply;
    }

    synchronized ObjectNode stop(ObjectNode body) {
        if (body.size() != 1 || !body.path("id").isTextual()) throw new Panel.Problem(400, "Falta el identificador de la observación.");
        if (active == null || observation == null || !active.path("id").equals(body.get("id"))) {
            throw new Panel.Problem(409, "Sólo se puede detener la observación de celdas activa.");
        }
        observation.requestStop();
        active.put("stopRequested", true);
        return Panel.object().put("id", body.get("id").textValue()).put("stopRequested", true);
    }

    private synchronized void event(String id, ObjectNode entry) {
        if (active == null || !active.path("id").asText().equals(id)) return;
        var visible = Panel.object().put("event", entry.path("event").asText())
                .put("detail", entry.path("detail").asText())
                .put("time", entry.path("time").asText(Instant.now().toString()));
        String event = visible.path("event").asText();
        String detail = visible.path("detail").asText();
        if (event.equals("APERTURA")) {
            active.put("status", "running").put("detail", "Ensayo en curso.").put("started", visible.path("time").asText());
            if (entry.path("log").isTextual()) active.put("log", entry.get("log").textValue());
        }
        if (event.equals("ENVIO_SMS") || event.equals("TX") &&
                (detail.startsWith("AT+CPING=") || detail.startsWith("AT+HTTPACTION="))) submitted = true;
        if (active.path("service").asText().equals("sms")) {
            if (event.equals("SMS_ACEPTADO")) {
                active.put("smsAccepted", active.path("smsAccepted").asInt() + 1);
                submitted = false;
            }
            if (event.equals("SMS_PARTE_ACEPTADA")) submitted = false;
            if (event.equals("RX") && (Set.of("ERROR", "NO CARRIER", "NO ANSWER", "BUSY", "ABORTED").contains(detail)
                    || detail.startsWith("+CMS ERROR:") || detail.startsWith("+CME ERROR:"))) submitted = false;
            copySmsProgress(entry, active);
            copySmsProgress(entry, visible);
            if (event.equals("SMS_PROGRESO")) active.put("detail", detail);
        }
        if (event.equals("CELDAS") && entry.path("cells").isArray() && observation != null) {
            var snapshot = visible.deepCopy();
            snapshot.remove("event");
            snapshot.set("cells", entry.get("cells").deepCopy());
            active.set("cells", snapshot.get("cells"));
            active.put("observedAt", snapshot.path("time").asText());
            active.put("observationCount", active.path("observationCount").asInt() + 1);
            var recent = (ArrayNode) active.get("observations");
            if (recent.size() >= 20) recent.remove(0);
            recent.add(snapshot);
        }
        var events = (ArrayNode) active.get("events");
        if (events.size() >= 250) events.remove(0);
        events.add(visible);
    }

    private void execute(String id, ObjectNode request, Bridge.Observation control) {
        ObjectNode result;
        try {
            result = bridge.call(request, runTimeout, entry -> event(id, entry), control);
            if (!validResult(result)) {
                throw new Panel.Problem(502, "El controlador devolvió un resultado incompleto.");
            }
        } catch (RuntimeException error) {
            String reason = error instanceof Panel.Problem ? error.getMessage() : "Se interrumpió el controlador.";
            synchronized (this) {
                if (active.path("status").asText().equals("connecting")) {
                    lastError = problem(id, error instanceof Panel.Problem p ? p.code : 502, reason);
                    active = null;
                    return;
                }
                result = Panel.object().put("status", submitted ? "uncertain" : "failed")
                        .put("detail", reason + (submitted ? " La operación pudo salir sin confirmación." : ""));
                if (active.path("service").asText().equals("sms")) {
                    copySmsProgress(active, result);
                    int requested = active.path("smsRequested").asInt();
                    int accepted = active.path("smsAccepted").asInt();
                    if (accepted == requested) {
                        result.put("status", "passed").put("detail", "SMS aceptados: " + accepted + " de " + requested
                                + ". Cierre pendiente de verificar. " + reason);
                    }
                }
            }
            try {
                var reconciled = bridge.call(result.deepCopy().put("action", "finish").put("id", id), 10, event -> {});
                // La bitácora puede contener confirmaciones escritas antes de perder la salida del hijo.
                if (validResult(reconciled)) result.setAll(reconciled);
            } catch (Panel.Problem unavailable) {
                result.put("detail", result.path("detail").asText() + " No se pudo completar el archivo de bitácora.");
            }
        }
        synchronized (this) {
            if (active.path("status").asText().equals("connecting")) {
                lastError = problem(id, 502, "El controlador terminó sin confirmar la apertura de la placa.");
                active = null;
                return;
            }
            active.put("status", result.path("status").asText()).put("detail", result.path("detail").asText())
                    .put("finished", Instant.now().toString());
            if (result.path("log").isTextual()) active.put("log", result.get("log").textValue());
            if (result.path("cells").isArray()) active.set("cells", result.get("cells").deepCopy());
            if (active.path("service").asText().equals("sms")) copySmsProgress(result, active);
            history.addFirst(active);
            if (result.path("status").asText().equals("passed")) hasSuccessfulTrials = true;
            if (history.size() > 20) history.removeLast();
            active = null;
        }
    }

    private static boolean validResult(ObjectNode result) {
        return Set.of("passed", "failed", "uncertain").contains(result.path("status").asText())
                && result.path("detail").isTextual();
    }

    private static void copySmsProgress(ObjectNode source, ObjectNode target) {
        for (String field : List.of("smsRequested", "smsAccepted", "smsIndex")) {
            if (source.path(field).isIntegralNumber()) target.set(field, source.get(field));
        }
    }

    synchronized ObjectNode state() {
        var state = Panel.object();
        state.put("hasSuccessfulTrials", hasSuccessfulTrials);
        state.set("active", active == null ? NullNode.instance : active.deepCopy());
        state.set("lastError", lastError == null ? NullNode.instance : lastError.deepCopy());
        var rows = state.putArray("history");
        for (var row : history) {
            if (rows.isEmpty()) {
                rows.add(row);
            } else {
                // La página principal sólo abre el último resultado. El detalle antiguo se pide por UUID.
                ObjectNode summary = Panel.object().setAll(row);
                summary.remove(List.of("events", "observations"));
                rows.add(summary);
            }
        }
        return state;
    }

    private static ObjectNode problem(String id, int code, String detail) {
        return Panel.object().put("id", id).put("code", code).put("detail", detail).put("time", Instant.now().toString());
    }

    public void close() {
        synchronized (this) { closing = true; }
        bridge.close();
        worker.shutdown();
    }
}
