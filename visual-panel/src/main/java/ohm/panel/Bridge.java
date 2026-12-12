package ohm.panel;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.concurrent.*;
import java.util.function.Consumer;

/** Una petición finita por proceso. El cierre del hijo precede a la liberación del ensayo. */
final class Bridge implements AutoCloseable {
    private final Path script;
    private final String python;
    private final Set<Process> children = new HashSet<>();
    private final ExecutorService io = Executors.newCachedThreadPool();
    private boolean closed;

    /** El identificador y la tubería pertenecen a una única observación. */
    static final class Observation {
        private final String id;
        private OutputStream input;
        private boolean requested;

        Observation(String id) { this.id = id; }

        synchronized void attach(OutputStream stream) throws IOException {
            input = stream;
            if (requested) sendStop();
        }

        synchronized void requestStop() {
            if (requested) return;
            requested = true;
            if (input != null) {
                try { sendStop(); }
                catch (IOException ignored) { /* El proceso puede haber terminado antes de esta orden. */ }
            }
        }

        private void sendStop() throws IOException {
            input.write(Panel.JSON.writeValueAsBytes(Panel.object().put("action", "stop").put("id", id)));
            input.write('\n');
            input.flush();
        }
    }

    Bridge(Path script, String python) {
        this.script = script.toAbsolutePath().normalize();
        this.python = python;
    }

    static Path locate() throws Exception {
        Path location = new org.springframework.boot.system.ApplicationHome(Panel.class).getDir().toPath();
        for (Path parent = location; parent != null; parent = parent.getParent()) {
            Path candidate = parent.resolve("BK-A7670SA-MASA/panel_bridge.py");
            if (Files.isRegularFile(candidate)) return candidate;
        }
        throw new IllegalArgumentException("No se encuentra BK-A7670SA-MASA/panel_bridge.py junto al proyecto.");
    }

    private synchronized Process start() {
        if (closed) throw new Panel.Problem(503, "El panel se está cerrando.");
        try {
            var builder = new ProcessBuilder(python, "-B", "-X", "utf8", "-u", script.toString());
            builder.redirectError(ProcessBuilder.Redirect.DISCARD);
            var child = builder.start();
            children.add(child);
            return child;
        } catch (IOException error) {
            throw new Panel.Problem(503, "No se pudo iniciar Python. Comprueba PANEL_PYTHON.");
        }
    }

    ObjectNode call(ObjectNode request, int seconds, Consumer<ObjectNode> onEvent) {
        return call(request, seconds, onEvent, null);
    }

    ObjectNode call(ObjectNode request, int seconds, Consumer<ObjectNode> onEvent, Observation observation) {
        var child = start();
        Future<ObjectNode> response = null;
        try {
            response = io.submit(() -> exchange(child, request, onEvent, observation));
            return response.get(seconds, TimeUnit.SECONDS);
        } catch (TimeoutException error) {
            throw new Panel.Problem(504, "Se agotó el plazo total del controlador.");
        } catch (ExecutionException error) {
            if (error.getCause() instanceof Panel.Problem problem) throw problem;
            throw new Panel.Problem(502, "Se perdió la comunicación con el controlador.");
        } catch (InterruptedException error) {
            Thread.currentThread().interrupt();
            throw new Panel.Problem(502, "Se interrumpió la comunicación con el controlador.");
        } finally {
            stop(child);
            if (response != null) response.cancel(true);
            synchronized (this) { children.remove(child); }
        }
    }

    private ObjectNode exchange(Process child, ObjectNode request, Consumer<ObjectNode> onEvent, Observation observation) throws Exception {
        JsonNode terminal = null;
        try (var output = child.getOutputStream()) {
            output.write(Panel.JSON.writeValueAsBytes(request));
            output.write('\n');
            output.flush();
            if (observation == null) output.close();
            else observation.attach(output);
            try (var input = child.inputReader(StandardCharsets.UTF_8)) {
                String line;
                while ((line = input.readLine()) != null) {
                    var message = Panel.JSON.readTree(line);
                    if (terminal != null || !(message instanceof ObjectNode object)) throw new IOException();
                    if (object.has("event") && object.path("detail").isTextual()) onEvent.accept(object);
                    else if (object.has("result") || object.has("error")) {
                        terminal = object;
                        output.close();
                    } else throw new IOException();
                }
            }
        }
        if (child.waitFor() != 0 || terminal == null) throw new IOException();
        if (terminal.has("error")) {
            int code = terminal.path("code").asInt(502);
            throw new Panel.Problem(Set.of(400, 404, 422, 503).contains(code) ? code : 502, terminal.path("error").asText(),
                    terminal.path("field").isTextual() ? terminal.get("field").asText() : null);
        }
        if (!(terminal.get("result") instanceof ObjectNode result)) throw new IOException();
        return result;
    }

    private static void stop(Process child) {
        if (!child.isAlive()) return;
        child.destroyForcibly();
        // join no devuelve hasta que el sistema operativo ha liberado el proceso y sus handles.
        child.onExit().join();
    }

    public synchronized void close() {
        closed = true;
        for (var child : children) stop(child);
        io.shutdownNow();
    }
}
