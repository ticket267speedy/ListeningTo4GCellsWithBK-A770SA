# Parámetros editables del ensayo

Referencia de implementación. Las decisiones del procedimiento se describen en testing_brco.drawio.

| Variable | Valor inicial | Efecto |
|---|---|---|
| `PUERTO` | `None` | Único puerto AT SIMCom reconocido, o puerto explícito. |
| `BAUDIOS` | `115200` | Apertura del puerto en 8N1. El panel ofrece 9600, 19200, 38400, 57600, 115200, 230400, 460800 y 921600; la CLI conserva el intervalo 300–4 000 000. Este ajuste no reprograma la UART del módulo. |
| `BITACORAS` | `"bitacoras"` | Directorio JSONL; ruta relativa a la carpeta del programa. |
| `SERVICIO` | `"sms"` | `"sms"`, `"ping"` o `"http"`; una operación. |
| `RED` | `"actual"` | `"actual"`, `"auto"`, `"gsm"` o `"lte"`. |
| `ESPERA_REGISTRO` | `90` | Ventana de registro de 1–300 s. |
| `TIPO_DEMO` | `"telemetria"` | SMS con sensores ficticios, texto o contador. |
| `SECUENCIA` | `1` | Entero positivo; se incrementa manualmente. |
| `RPM` | `3200` | RPM simuladas, entero no negativo. |
| `TEMPERATURA_C` | `78.5` | Temperatura simulada finita; admite negativos. |
| `BATERIA_V` | `12.4` | Tensión simulada finita y no negativa. |
| `VELOCIDAD_KMH` | `42.0` | Velocidad simulada finita y no negativa. |
| `TEXTO_DEMO` | `"Prueba de pista"` | Texto ASCII permitido; prefijo y texto deben caber en un SMS. |
| `DESTINO_SMS` | `""` | Número E.164 con `+`, necesario para enviar. No se publica un número real. |
| `ESPERA_PROMPT_SMS` | `10` | Plazo de 1–60 s para recibir `>`. |
| `ESPERA_ENVIO_SMS` | `60` | Plazo de 1–120 s para referencia y `OK` después de Ctrl-Z. |
| `PERFIL_DATOS` | `"actual"` | actual / brco / movistar / personalizado; sólo ping / HTTP. |
| `APN_PERSONALIZADO` | `""` | Hasta 100 caracteres; vacío solicita el predeterminado de la red. |
| `AUTENTICACION` | `"ninguna"` | Perfil personalizado: ninguna, PAP o CHAP. |
| `USUARIO_APN` | `""` | Hasta 50 caracteres ASCII; PAP exige usuario. |
| `CLAVE_APN` | `""` | Hasta 50 caracteres ASCII; PAP / CHAP exigen clave. |
| `DESTINO_PING` | `"1.1.1.1"` | IPv4 unicast accesible desde el APN. |
| `BYTES_PING` | `32` | Carga de un eco: 4–188 bytes. |
| `TIEMPO_PING_MS` | `10000` | 10 000–100 000 ms; el lector añade 15 s para el resumen. |
| `URL_HTTP` | URL `generate_204` | GET `http://`, sin credenciales ni fragmento. |
| `ESTADO_HTTP` | `204` | Estado esperado 200–299; 204 exige longitud cero. |
| `CONEXION_HTTP` | `20` | Parámetro de conexión HTTP: 20–120 s. |
| `RECEPCION_HTTP` | `20` | Parámetro de recepción HTTP: 2–120 s. |

La línea de comandos prevalece sobre config.py. Esta versión valida todos los campos, incluso de servicios inactivos.
