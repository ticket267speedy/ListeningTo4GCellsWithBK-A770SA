package ohm.panel;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.*;
import com.fasterxml.jackson.databind.node.ObjectNode;
import jakarta.servlet.*;
import jakarta.servlet.http.*;
import java.io.IOException;
import java.util.*;
import org.springframework.boot.*;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.boot.web.context.WebServerInitializedEvent;
import org.springframework.context.annotation.Bean;
import org.springframework.context.event.EventListener;
import org.springframework.http.*;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.filter.OncePerRequestFilter;

@SpringBootApplication
public class Panel {
    static final ObjectMapper JSON = new ObjectMapper()
            .enable(DeserializationFeature.FAIL_ON_TRAILING_TOKENS)
            .enable(DeserializationFeature.FAIL_ON_READING_DUP_TREE_KEY);
    static ObjectNode object() { return JSON.createObjectNode(); }
    static final class Problem extends RuntimeException {
        final int code;
        final String field;
        Problem(int code, String message) { this(code, message, null); }
        Problem(int code, String message, String field) { super(message); this.code = code; this.field = field; }
    }

    public static void main(String[] args) {
        if (args.length != 0 && (args.length != 2 || !args[0].equals("--port"))) {
            throw new IllegalArgumentException("Uso: java -jar visual-panel.jar [--port 8765]");
        }
        String port = args.length == 0 ? "8765" : args[1];
        if (Panel.class.getResource("/static/panel.js") == null) {
            throw new IllegalStateException("Compila la interfaz con npm run build antes de mvn package.");
        }
        SpringApplication.run(Panel.class, "--server.address=127.0.0.1", "--server.port=" + port,
                "--spring.main.banner-mode=off", "--spring.jmx.enabled=false");
    }

    @Bean(destroyMethod = "close")
    Bench bench() throws Exception {
        int timeout = Integer.parseInt(System.getenv().getOrDefault("PANEL_TIMEOUT_SECONDS", "1200"));
        if (timeout < 1 || timeout > 3600) throw new IllegalArgumentException("El plazo total debe estar entre 1 y 3600 s.");
        var bridge = new Bridge(Bridge.locate(), System.getenv().getOrDefault("PANEL_PYTHON", "python"));
        return new Bench(bridge, timeout);
    }

    @EventListener
    public void ready(WebServerInitializedEvent event) {
        System.out.println("Panel OHM  http://127.0.0.1:" + event.getWebServer().getPort());
    }

    @Bean
    OncePerRequestFilter localRequests() {
        return new OncePerRequestFilter() {
            @Override
            protected void doFilterInternal(HttpServletRequest req, HttpServletResponse res, FilterChain chain)
                    throws IOException, ServletException {
                String host = req.getHeader("Host");
                String origin = req.getHeader("Origin");
                int port = req.getLocalPort();
                var hosts = new HashSet<>(List.of("localhost:" + port, "127.0.0.1:" + port));
                if (port == 80) hosts.addAll(List.of("localhost", "127.0.0.1"));
                res.setHeader("Cache-Control", "no-store");
                res.setHeader("X-Content-Type-Options", "nosniff");
                res.setHeader("Content-Security-Policy", "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'");
                if (host == null || !hosts.contains(host.toLowerCase(Locale.ROOT))
                        || origin != null && !origin.equalsIgnoreCase("http://" + host)) {
                    res.setStatus(403);
                    res.setContentType(MediaType.APPLICATION_JSON_VALUE);
                    JSON.writeValue(res.getOutputStream(), object().put("error", "La petición debe proceder del panel local."));
                    return;
                }
                chain.doFilter(req, res);
            }
        };
    }
}

@RestController
@RequestMapping("/api")
class PanelApi {
    private final Bench bench;

    PanelApi(Bench bench) { this.bench = bench; }

    @GetMapping("/defaults")
    ObjectNode defaults() { return bench.utility("defaults"); }
    @GetMapping("/ports")
    ObjectNode ports() { return bench.utility("ports"); }
    @GetMapping("/state")
    ObjectNode state() { return bench.state(); }

    @GetMapping("/history")
    ObjectNode history(@RequestParam(defaultValue="1") int page, @RequestParam(defaultValue="10") int size) {
        if (page < 1 || size < 1 || size > 50) throw new Panel.Problem(400, "Página o tamaño de página inválido.");
        return bench.historical(Panel.object().put("action", "history_page").put("page", page).put("size", size));
    }

    @GetMapping("/history/{id}")
    ObjectNode historyDetail(@PathVariable String id) {
        try {
            if (!UUID.fromString(id).toString().equals(id)) throw new IllegalArgumentException();
        } catch (IllegalArgumentException invalid) {
            throw new Panel.Problem(400, "Identificador de ensayo inválido.");
        }
        return bench.historical(Panel.object().put("action", "history_detail").put("id", id));
    }

    @PostMapping(value="/preview", consumes=MediaType.APPLICATION_JSON_VALUE)
    ObjectNode preview(HttpServletRequest request) throws IOException { return bench.preview(body(request)); }
    @PostMapping(value="/run", consumes=MediaType.APPLICATION_JSON_VALUE)
    @ResponseStatus(HttpStatus.ACCEPTED)
    ObjectNode run(HttpServletRequest request) throws IOException { return bench.run(body(request)); }

    @PostMapping(value="/stop", consumes=MediaType.APPLICATION_JSON_VALUE)
    ObjectNode stop(HttpServletRequest request) throws IOException { return bench.stop(body(request)); }

    private ObjectNode body(HttpServletRequest request) throws IOException {
        int limit = 16 * 1024;
        byte[] data = request.getInputStream().readNBytes(limit + 1);
        if (data.length > limit) throw new Panel.Problem(413, "Los parámetros superan 16 KiB.");
        try {
            if (Panel.JSON.readTree(data) instanceof ObjectNode obj) return obj;
        } catch (JsonProcessingException ignored) {}
        throw new Panel.Problem(400, "Se requiere un objeto JSON válido.");
    }

    @ExceptionHandler(Panel.Problem.class)
    ResponseEntity<ObjectNode> error(Panel.Problem problem) {
        var body = Panel.object().put("error", problem.getMessage());
        if (problem.field != null) body.put("field", problem.field);
        return ResponseEntity.status(problem.code).body(body);
    }
}
