# Correspondencia entre procedimiento e implementación

Esta referencia permite verificar la realización del procedimiento sin incorporar detalles del lenguaje a sus cajas. La versión funcional 5 añade el ciclo del panel local y exige un único retorno por subrutina, con el resultado conservado antes de la confluencia. La rama `visualPanel` conserva el controlador Python y añade Spring Boot con React en el mismo JAR, coordinando una ejecución a la vez. El manifiesto de fuentes conserva las huellas actuales.

## Trazabilidad

| Procedimiento | Implementación actual | Interfaz con el módulo |
|---|---|---|
| Operar banco de pruebas | Panel, Bench y Bridge en visual-panel; panel_bridge.atender | Sirve la interfaz y coordina un único ensayo; la espera no abre el puerto |
| Realizar ensayo | panel_bridge.prueba_fisica y ensayo.operar; CLI ensayo.main | Coordina admisión, sesión, servicio y resultado |
| Definir ensayo | opciones_ensayo.cargar, validar_opciones y formar_muestra | Sin órdenes físicas |
| Preparar equipo | configurador.seleccionar, puerto_at, sincronizar; modem_brco.identificar_modem; RegistroPanel | Identificación antes de abrir bitácora del panel; radio/SIM se verifican para transmisión |
| Seleccionar tecnología | red_celular.usar_red, consultar_preferencia y establecer | CNMP |
| Probar mensajería | sms_mock.enviar_desde_modem y enviar_con_formato | CMGF, CSCS, CSMP; llamada a envío |
| Probar datos móviles | ensayo_datos.ejecutar_datos | Perfil, registro, conexión, tráfico y comprobación posterior |
| Obtener servicio celular | esperar_servicio_sms y clasificar_servicio_sms; esperar_paquetes y red_registrada | CSQ, CPSI, COPS, CREG / CGREG / CEREG |
| Transmitir una muestra SMS | sms_mock.enviar_una_vez y siguiente | CMGS, prompt, texto, Ctrl-Z, referencia y OK |
| Preparar perfil de datos | perfil_solicitado; modem_brco.configurar_perfil | CGDCONT, CGAUTH, CFUN y CPIN |
| Comprobar conexión de datos | ensayo_datos.comprobar_contexto | CGATT, CGACT, CGPADDR y CNMP antes de activación GSM |
| Comprobar eco IP | modem_brco.ping | CPING |
| Comprobar respuesta HTTP | peticion_http; validar_http en el llamador | HTTPINIT, HTTPPARA, HTTPACTION, HTTPTERM |
| Finalizar ensayo | Limpieza de SMS, contexto de radio y panel_bridge.prueba_fisica | Restauración, cierre serie y RegistroPanel si el ensayo fue admitido |
| Observar celdas | observacion_celdas.observar_celdas | CPSI?, COPS? y CNETCI? para LTE; red conservada |
| Observar celdas continuamente | Bucle de observación de panel_bridge; supervisión de Bench y Bridge | Misma conexión, fotografías fechadas, pausa interrumpible y parada cooperativa |

El historial paginado lee todas las bitácoras del panel mediante `historial_panel`; el conjunto reciente de `/api/state` sólo sostiene el monitor. La sesión activa se excluye de la lista de resultados finalizados. `successfulTotal` cuenta éxitos también fuera de los últimos veinte registros y determina la visibilidad del botón. Navegar entre páginas de React no crea ni detiene procesos de prueba.

Una subrutina funcional no tiene que corresponder a una sola función Python. «Obtener servicio celular» es el mismo contrato con criterios distintos para SMS y datos. La finalización está distribuida entre contextos y bloques de limpieza; no debe ejecutarse dos veces al portar el diseño.

## Regla corregida de disponibilidad SMS

Toda selección exige CPSI en GSM o LTE y estado Online, operador COPS no vacío y AcT compatible: 0/1/3 para GSM y 7 para LTE. Una selección exclusiva exige además la tecnología solicitada.

| Radio coherente observada | Condición de disponibilidad SMS |
|---|---|
| GSM | CREG en 1 o 5 |
| LTE | CEREG en 1 o 5 |
| LTE con registro específico sólo SMS | CREG en 6 o 7 y CEREG en 0, 2 o 4 |

CREG 6/7 se documenta para SMS en E-UTRAN; CEREG 6/7 figura como no aplicable en el manual consultado. Se retiró la lista indiscriminada de estados compartida entre dominios. [Manual SIMCom A76XX V1.09, sección 4.2.1](https://files.waveshare.com/wiki/A7670E-Cat-1-GNSS-HAT/A76XX_Series_AT_Command_Manual_V1.09.pdf#page=84), [sección 5.2.2](https://files.waveshare.com/wiki/A7670E-Cat-1-GNSS-HAT/A76XX_Series_AT_Command_Manual_V1.09.pdf#page=109).

La admisión de CREG 6/7 con EPS pendiente es una política conservadora del ensayo, condicionada a radio LTE coherente; no afirma que cualquier firmware o contrato de SIM implemente ese servicio. Un estado de emergencia, rechazo o no admitido no queda habilitado por esa excepción.

Un registro 3 en el dominio solicitado con modo exclusivo, o en ambos dominios, termina de inmediato. En auto / actual, primero se necesita una radio coherente para determinar el dominio relevante; un 3 en ese dominio termina. Un rechazo en el dominio ajeno a la tecnología observada no sustituye su registro.

Observaciones incoherentes o estados no admitidos quedan pendientes hasta el límite; nunca autorizan CMGS. El servicio disponible es una precondición para intentar envío, no una garantía de aceptación ni entrega.

## Registro de datos

LTE usa CEREG y GSM usa CGREG. Sólo 1 / 5 autorizan datos. Los estados 0 / 2 / 4 permiten otra observación; otros rechazan o limitan el servicio. Se exige operador, estado Online y AcT coherente.

La comprobación posterior recibe la tecnología observada inicialmente como selección estricta, incluso si RED era auto / actual. Es una sola llamada con plazo de 30 s, no un segundo bucle de búsqueda.

## Radio, perfil y conexión

CNMP: auto 2, GSM 13, LTE 38. Se consulta la capacidad del firmware; se escribe y relee la preferencia cuando cambia. «Actual» conserva la preferencia sin reescribirla.

Perfil BRCO del proyecto: APN m2m.business, sin autenticación; orden de autenticación AT+CGAUTH=1,0. El perfil se elige expresamente; no se detecta por insertar la SIM. El valor debe corresponder al servicio contratado.

Cambiar APN requiere confirmar CFUN=0, escribir CGDCONT y recuperar radio. CFUN=1 necesita OK y CPIN READY, seguido de lectura de verificación. CGAUTH se configura con radio activa. PAP / CHAP llevan clave y, cuando corresponde, usuario en el orden de escritura SIMCom.

El contexto de prueba es CID 1. La activación manual CGACT=1,1 sólo ocurre en una comprobación inicial autorizada, con RED gsm, radio GSM y CNMP=13 verificado. No se fuerza en LTE, auto o actual.

## Tiempos

| Operación | Plazo o pausa |
|---|---|
| Sincronización inicial | Silencio continuo 300 ms dentro de 3 s; pausa entre revisiones de 20 ms |
| Lectura / escritura serie | Timeout 0,1 s / 2 s; no son pausas fijas |
| Orden AT ordinaria | Hasta 10 s |
| Consulta COPS | Hasta 15 s, acotada por ventana si aplica |
| Registro | ESPERA_REGISTRO, 90 s inicial; pausas de hasta 5 s |
| CFUN=0 | Hasta 20 s |
| CFUN=1 | Hasta 45 s para OK y SIM lista |
| Prompt / resultado SMS | ESPERA_PROMPT_SMS / ESPERA_ENVIO_SMS, 10 / 60 s iniciales |
| Eco IP | TIEMPO_PING_MS / 1000 + 15 s; 25 s iniciales |
| HTTPINIT / cada HTTPPARA / HTTPTERM | Hasta 120 s por orden |
| HTTPACTION | max(120, CONEXION_HTTP + RECEPCION_HTTP + 10) s |

Los plazos del controlador se miden con reloj monotónico y se acumulan por fase. La entrada de terminal no añade un timeout global. El panel Java aplica además un límite total de 1 200 s, configurable con `PANEL_TIMEOUT_SECONDS` entre 1 y 3 600 s. Al vencer, termina el proceso de ensayo antes de liberar el banco y conserva un resultado incierto si falta una confirmación verificable. Una aceptación SMS ya observada se conserva aunque quede pendiente comprobar el cierre. La lectura serie puede añadir una pequeña demora al detectar el vencimiento de una fase.

## Transporte AT y resultado

Una sola orden permanece en vuelo. El lector conserva fragmentos y distingue eco, datos esperados, respuestas terminales y avisos espontáneos. CPING y HTTPACTION necesitan OK y resultado diferido. Un fallo de transacción deja el canal bloqueado; una precondición falsa después de una respuesta válida puede dejarlo disponible para restaurar ajustes.

En SMS, un fallo antes de Ctrl-Z intenta ESC cuando la entrada pudo quedar pendiente. Después de intentar Ctrl-Z, una respuesta incompleta o pérdida de comunicación produce EnvioIncierto, sin repetir. El resultado válido necesita una referencia única 0–255 seguida de OK.

RDY, POWER DOWN y cabeceras +CMT / +CBM / +CDS con carga no solicitada abortan. APP RDY, SMS DONE y PB DONE son avisos que permiten continuar. La protección de datos reconoce pérdida de registro, DETACH / DEACT y ciertos estados CPIN no listos.

| Código de salida | Alcance |
|---|---|
| 0 | Vista previa, consulta, SMS aceptado o datos verificados; interpretar junto al resultado |
| 2 | Validación, precondición, rechazo o fallo capturado |
| 3 | SMS incierto después de intentar solicitar envío |

Una referencia conocida se conserva si falla cerrar el puerto. Un fallo de bitácora que escape puede producir código 2 aunque hubiera transmisión. Los errores inesperados de importación o programación no están todos normalizados por esos manejadores.

## Correcciones y verificación

La documentación se regenera con `python docs/diagramas/generar_diagramas.py --preview`. `indice_flujos.py` reúne las descripciones y produce el índice y las vistas HTML locales; `compactar_diagramas.py` elimina espacio vertical vacío sin cambiar textos, tamaños ni conexiones. La hoja 00 y las llamadas a subrutinas enlazan a las páginas del archivo draw.io, y cada hoja dispone de regreso al índice. Los enlaces usan `UserObject` y `data:page/id,` según el [formato oficial de draw.io](https://www.drawio.com/docs/reference/file-format/). El informe `validacion_trazado.json` conserva las comprobaciones de rutas, retornos, texto y reducción de altura por hoja.

La versión anterior permitía continuar en auto / actual con radio fuera de servicio, o usando un registro de otra generación. También mezclaba los estados SMS de CREG y CEREG. La nueva clasificación devuelve «disponible», «pendiente» o «rechazado» bajo las reglas anteriores.

Las regresiones prueban ausencia de servicio, operador vacío, AcT contradictorio, registro ajeno, estados sólo SMS y no admitidos, rechazo relevante y transición GSM→LTE antes de un único envío. Usan puerto y reloj simulados; no envían SMS reales.

La corrección no añade una verificación de RAT después del SMS ni un informe de entrega automático. Esas capacidades permanecen fuera del alcance demostrado.
