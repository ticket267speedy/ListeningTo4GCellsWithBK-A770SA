"""Valores editables del ensayo USB de OHM. Guarda el archivo y ejecuta «py ensayo.py» para ver la muestra."""

# Puerto AT para todos los servicios. None selecciona el único puerto AT SIMCom reconocido. Ejemplo: "COM6".
PUERTO = None
# Apertura del puerto en baud: 115200 inicial, formato 8N1. No reprograma la UART del módulo.
# El panel ofrece 9600, 19200, 38400, 57600, 115200, 230400, 460800 y 921600; ver docs/usb-uart-esp32.md.
BAUDIOS = 115200
# Directorio local de las bitácoras JSONL. Una ruta relativa se interpreta desde esta carpeta.
BITACORAS = "bitacoras"

# "sms" usa mensajería, "ping" envía un eco ICMP y "http" hace un GET. Ping y HTTP requieren datos móviles.
SERVICIO = "sms"
# "actual" conserva la preferencia de la placa. "auto" permite al módem elegir. "gsm" selecciona 2G y "lte" 4G.
# Para probar datos GPRS/EDGE usa "gsm" con "ping" o "http". Con SMS puedes usar cualquiera de las dos generaciones.
RED = "actual"
# Ventana de registro celular en segundos (1–300). En roaming la búsqueda puede tardar más de un minuto.
ESPERA_REGISTRO = 90

# Muestra de un solo SMS. "telemetria" reúne los sensores ficticios. "texto" añade TEXTO_DEMO y "contador" sólo la secuencia.
TIPO_DEMO = "telemetria"
# Número de muestra (entero positivo). Auméntalo manualmente para distinguir ensayos en el teléfono.
SECUENCIA = 1
# RPM simuladas de la muestra "telemetria" (entero no negativo).
RPM = 3200
# Temperatura simulada en grados Celsius para "telemetria" (valor finito, admite negativos).
TEMPERATURA_C = 78.5
# Tensión simulada en voltios para "telemetria" (valor finito igual o mayor que cero).
BATERIA_V = 12.4
# Velocidad simulada en km/h para "telemetria" (valor finito igual o mayor que cero).
VELOCIDAD_KMH = 42.0
# Texto ficticio para "texto". Usa letras sin acentos, números, espacios o = . -. El mensaje completo admite 160 septetos.
TEXTO_DEMO = "Prueba de pista"
# Destino de SMS en formato internacional, incluido el signo +. Déjalo vacío para la vista previa o pásalo con --destino.
DESTINO_SMS = ""
# Tiempo máximo en segundos (1–60) para recibir el prompt de escritura del SMS.
ESPERA_PROMPT_SMS = 10
# Tiempo máximo en segundos (1–120) para recibir la referencia y OK después de Ctrl-Z. Ningún reintento automático.
ESPERA_ENVIO_SMS = 60

# Sólo ping y HTTP: "actual" usa el CID 1 existente. "brco", "movistar" o "personalizado" pueden guardar un APN nuevo.
PERFIL_DATOS = "actual"
# Nombre del APN para el perfil "personalizado" (hasta 100 caracteres). Vacío solicita el APN predeterminado de la red.
APN_PERSONALIZADO = ""
# Autenticación de datos para el perfil "personalizado": "ninguna", "pap" o "chap". Usa lo indicado por tu operador.
AUTENTICACION = "ninguna"
# Usuario del APN "personalizado" con PAP o CHAP (hasta 50 caracteres ASCII). Déjalo vacío con "ninguna".
USUARIO_APN = ""
# Clave del APN "personalizado" con PAP o CHAP (hasta 50 caracteres ASCII). Usa tus credenciales sólo en tu copia local.
CLAVE_APN = ""

# IPv4 del destino de un único ping por LTE o GPRS/EDGE. En una red privada usa un servidor accesible desde ese APN.
DESTINO_PING = "1.1.1.1"
# Tamaño de la carga del eco ICMP en bytes (4–188). La placa construye el paquete.
BYTES_PING = 32
# Tiempo de respuesta del eco en milisegundos (10 000–100 000). El lector espera además el resumen de CPING.
TIEMPO_PING_MS = 10000
# URL pública sin credenciales para un GET HTTP por LTE o GPRS/EDGE. El valor inicial devuelve 204 sin cuerpo.
URL_HTTP = "http://connectivitycheck.gstatic.com/generate_204"
# Estado HTTP esperado (200–299). Para 204 también se exige que la longitud del cuerpo sea cero.
ESTADO_HTTP = 204
# Tiempo de conexión del cliente HTTP en segundos (20–120).
CONEXION_HTTP = 20
# Tiempo de recepción del cliente HTTP en segundos (2–120).
RECEPCION_HTTP = 20
