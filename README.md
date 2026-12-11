# OHM · BK-A7670SA-MASA por USB

El [índice de flujos](docs/diagramas/indice.md) describe cada función y enlaza a su diagrama. Para recorrer las hojas en tu equipo, abre el [índice HTML local](docs/diagramas/indice.html). El [procedimiento funcional del ensayo](docs/diagramas/guia_testing_brco.md) define la lógica independiente del lenguaje: flujo principal, subrutinas, condiciones, esperas y resultados. Está disponible como [diagrama editable en draw.io](docs/diagramas/testing_brco.drawio), con una [referencia técnica separada](docs/diagramas/referencia_tecnica.md).

Banco de pruebas de una placa celular SIMCom, antes de integrarla con un ESP32. La placa utilizada es **BK-A7670SA-MASA**, aunque el nombre del repositorio contiene `BK-A770SA`. El panel Java y React utiliza el controlador Python existente. Los valores iniciales se mantienen en [config.py](BK-A7670SA-MASA/config.py), con un comentario encima de cada variable, y el panel permite editarlos para cada ensayo. **`ensayo.py`** conserva la entrada por terminal.

La rama `visualPanel` añade un [panel local Java y React](visual-panel/README.md) para configurar, previsualizar y ejecutar un ensayo a la vez. El panel permanece activo y vuelve a esperar una orden al terminar cada prueba. La ejecución de terminal mediante `ensayo.py` sigue disponible.

Se conserva la evidencia de un **SMS con telemetría simulada enviado desde una SIM comercial y recibido en otro celular**. La SIM emisora era Movistar Perú. El registro previo al envío fue LTE banda 4 en red propia; esto no identifica por sí solo el mecanismo de transporte del SMS ni demuestra acceso a Internet por LTE.

## Preparar el ensayo por terminal

Requiere Python 3.10 o posterior y el controlador del puerto AT de SIMCom. La placa debe tener SIM, antena y un cable USB de datos. En el ensayo se identificó el puerto **SimTech HS-USB AT Port, COM6**; puede cambiar en otro equipo.

```text
cd BK-A7670SA-MASA
py -m pip install -r requirements.txt
py configurador.py --list-ports
py ensayo.py
```

La última orden lee `config.py`, valida sus valores e imprime una vista previa local. Con los valores iniciales, la muestra es

```text
OHM MOCK seq=1 rpm=3200 tempC=78.5 batV=12.4 velKmh=42.0
```

Edita `config.py` y guarda los cambios. Puedes comenzar con uno de estos ensayos. Las columnas de la tabla son variables del archivo.

| Ensayo | `RED` | `SERVICIO` | Otros valores |
| --- | --- | --- | --- |
| SMS comercial con datos ficticios | `"actual"` | `"sms"` | `TIPO_DEMO = "telemetria"`. Ajusta RPM, temperatura, batería y velocidad. Completa `DESTINO_SMS` para el envío. |
| Comparar recepción en 2G y 4G | `"gsm"` o `"lte"` | `"sms"` | `TIPO_DEMO = "contador"`. Usa una secuencia distinta por ensayo, por ejemplo 2 y 3. |
| SMS con una leyenda de prueba | `"auto"` | `"sms"` | `TIPO_DEMO = "texto"`. Edita `TEXTO_DEMO`. El mensaje incluye `OHM MOCK` y la secuencia. |
| Paquete IP sobre GPRS/EDGE | `"gsm"` | `"ping"` | Ajusta `DESTINO_PING`, `BYTES_PING` y `TIEMPO_PING_MS`. La placa envía un solo eco. |
| Solicitud HTTP sobre LTE | `"lte"` | `"http"` | Ajusta `URL_HTTP` y `ESTADO_HTTP`. El valor inicial espera 204 con cero bytes. Un servidor de pruebas propio puede devolver 200. |

Repite `py ensayo.py` para revisar la muestra, el servicio y la generación antes de usar **`py ensayo.py --ejecutar`**. La ejecución abre el puerto AT y solicita una sola operación. La vista previa funciona también en un equipo sin módem. Las opciones de línea de comandos sustituyen a los valores de `config.py` sólo para esa ejecución. El programa valida el conjunto de parámetros, incluidos los de los servicios inactivos. `--help` muestra los parámetros que admiten sustitución desde la terminal.

El puerto queda en `None` para identificar un único puerto AT de SIMCom o se puede seleccionar explícitamente. El número de teléfono debe llevar código de país y prefijo `+`. El archivo distribuido lo deja vacío. Para ejecutar un SMS sin guardar el destinatario en el archivo, reemplaza el marcador entre comillas por el número autorizado.

```text
py ensayo.py --servicio sms --enviar --puerto COM6 --destino "+CODIGOPAISNUMERO" --secuencia 1
py ensayo.py --servicio ping --red gsm --perfil-datos actual
py ensayo.py --servicio http --red lte --perfil-datos brco
```

Las dos últimas órdenes son vistas previas de datos. `py sms_mock.py` conserva la entrada específica de SMS y comparte los ajustes de muestra, destinatario, generación y tiempos de `config.py`. La muestra de telemetría inicial ocupa 56 septetos GSM-7. El mismo alfabeto sirve para mensajería en una red 2G o 4G. Las muestras de texto, telemetría y contador se envían por SMS. El ping utiliza bytes de eco y el GET utiliza la URL configurada.

## Configurar los datos móviles

Usa `PERFIL_DATOS = "actual"` para comenzar con el APN que presenta el CID 1 de la placa. Para una SIM BRCO, el perfil `"brco"` solicita `m2m.business` sin autenticación. Para Movistar Perú, `"movistar"` emplea los parámetros PAP que publica el operador. Con `"personalizado"`, define `APN_PERSONALIZADO`, `AUTENTICACION`, `USUARIO_APN` y `CLAVE_APN` en tu copia local. Las credenciales particulares se distribuyen vacías. Al ejecutar un perfil explícito, el módem puede guardar los nuevos parámetros de CID 1. El servicio SMS utiliza su propio registro celular y deja intacto el perfil de datos. [Perfil público de Movistar Perú](https://empresas.movistar.com.pe/portabilidad-configuracion-chip)

En GSM, el configurador requiere registro de paquetes GPRS/EDGE en `CGREG?`. En LTE comprueba registro EPS con `CEREG?`. En ambos casos contrasta `CPSI?` con `COPS?`, exige attach, CID 1 activo e IPv4 y verifica el portador después del tráfico. Si el CID 1 está inactivo, sólo solicita su activación manual cuando se ha seleccionado GSM, la placa confirma el modo exclusivo 13 y el registro de paquetes y el attach ya están presentes. En LTE, la red gestiona la activación del portador predeterminado. [Manual AT, secciones 5.2.1 a 5.2.5](https://files.waveshare.com/wiki/A7670E-Cat-1-GNSS-HAT/A76XX_Series_AT_Command_Manual_V1.09.pdf#page=107)

Para un APN privado, configura una IPv4 o una URL HTTP accesible dentro de esa red. Un ping correcto necesita la respuesta del destino y el resumen de un paquete recibido. El GET compara el código real con `ESTADO_HTTP`. Un 204 debe tener cuerpo vacío. Los códigos de error del cliente SIMCom y un rechazo de la red quedan registrados como fallos. La duración del GET incluye la operación completa del cliente HTTP.

## Manejo de errores

El programa confirma SIM lista y registro celular, con una espera finita configurable mediante `--espera-registro`. Comprueba y ajusta el formato SMS, espera el indicador `>` antes del texto y solicita el envío una sola vez con Ctrl-Z. Sólo acepta como confirmación la referencia `+CMGS` acompañada de `OK`.

- Antes de Ctrl-Z, un fallo cancela la entrada de texto cuando es posible.
- Después de Ctrl-Z, un timeout o corte deja un resultado **incierto**, con código de salida `3`. No se reenvía automáticamente: el mensaje podría haber salido.
- Un rechazo explícito termina con código `2`. La aceptación por la red termina con código `0`; la recepción en el celular requiere comprobación independiente.
- Si falla la restauración de ajustes después de una aceptación confirmada, la bitácora conserva esa aceptación y señala la restauración pendiente.

Las bitácoras locales se guardan inicialmente en `BK-A7670SA-MASA/bitacoras/` y ocultan el destinatario y las credenciales del APN. Puedes cambiar la carpeta con `BITACORAS`. La evidencia incluida en este repositorio es un extracto revisado del ensayo comercial.

## Resultados y límites

El 8 de diciembre de 2026, a las 18:21:10 UTC−5, el módem devolvió `+CMGS: 235` y `OK` para la muestra `seq=1`. El usuario confirmó después su recepción en el otro celular. [Evidencia y alcance del ensayo](docs/commercial-sim-validation.md).

El acceso a Internet sigue **sin confirmar**: el ping con el APN automático `Default4G.pe` no obtuvo eco y la petición HTTP devolvió el error de resolución DNS `713`. El ensayo con `movistar.pe` y PAP quedó pendiente. No se presenta este resultado SMS como una medición de latencia IP o una validación de telemetría por Internet.

`sms_mock.py` no modifica el APN. Por defecto conserva la selección de radio existente. `configurador.py` conserva los modos de diagnóstico, ICMP y HTTP del banco de pruebas: `--probar` usa por defecto el perfil BRCO y **no es el comando para repetir el SMS comercial**. El perfil de Internet de Movistar se selecciona explícitamente con `--movistar-pe`; su prueba de tráfico aún está pendiente. `--probar-http` sin ese selector usa el perfil activo.

## Seleccionar la generación

El firmware de esta unidad devolvió `+CNMP: (2,13,38)` al consultar sus capacidades: automático, sólo GSM/2G y sólo LTE/4G. No anunció un modo WCDMA/3G. La consulta real no cambió la radio ni envió mensajes. [Extracto de la consulta física](evidence/radio-capabilities.jsonl).

```text
py sms_mock.py --consultar-red --puerto COM6
py sms_mock.py --red lte --secuencia 3
```

El segundo comando es únicamente una vista previa. Para enviar con una selección explícita:

```text
py sms_mock.py --enviar --puerto COM6 --destino "+CODIGOPAISNUMERO" --red lte --secuencia 3
```

| Opción | Comportamiento durante el ensayo |
| --- | --- |
| `--red actual` | Predeterminada: conserva la preferencia que ya tiene el módem. |
| `--red auto` | Solicita selección automática entre las tecnologías admitidas. |
| `--red gsm` | Solicita sólo 2G y exige registro y tecnología GSM antes de enviar. |
| `--red lte` | Solicita sólo 4G y exige tecnología LTE y registro compatible con SMS antes de enviar. |

El programa valida la lista de capacidades, escribe el modo sólo si difiere y verifica la lectura. Si una selección estricta no consigue registro compatible dentro del plazo, no solicita el SMS. No cambia silenciosamente a otra generación. Al terminar intenta restaurar la preferencia anterior; si la sesión quedó incierta, deja constancia de la restauración pendiente y no envía más comandos.

También en `actual` y `auto`, el envío exige radio en servicio, operador identificado y registro correspondiente a la tecnología observada. El registro GSM de otra etapa no sustituye al de LTE ni a la inversa. Los estados específicos de SMS se interpretan por dominio; la [referencia técnica](docs/diagramas/referencia_tecnica.md) detalla la política.

La consulta de capacidades se probó físicamente. Los cambios de modo, la restauración y las rutas configurables de datos 2G y 4G se verificaron con puertos simulados. El SMS comercial recibido se envió con la preferencia automática preexistente. [Explicación del programa y los conceptos](docs/sms-program-flow.md)

## Código y comprobaciones

| Archivo | Responsabilidad |
| --- | --- |
| `config.py` | Parámetros editables de todos los ensayos, con unidades y uso. |
| `opciones_ensayo.py` | Precedencia de opciones, selección de muestra y validación de los parámetros. |
| `ensayo.py` | Vista previa y ejecución de un ensayo SMS, ping o HTTP. |
| `ensayo_datos.py` | Registro y contexto de datos sobre la generación solicitada. |
| `sms_mock.py` | Vista previa, registro celular, envío único, confirmación y restauración de ajustes. |
| `telemetria_mock.py` | Muestra simulada y validaciones de valores y longitud. |
| `red_celular.py` | Capacidades del firmware, selección temporal y restauración de generación. |
| `terminal_at.py` | Encuadre de respuestas AT, errores, notificaciones y prompt SMS. |
| `configurador.py` | Inventario, selección del puerto y diagnóstico/datos del módem. |
| `modem_brco.py` | Consultas comunes, perfiles de datos y pruebas ICMP/HTTP. |
| `inventario_usb.py` | Inventario de interfaces y puertos, sin abrirlos. |
| `evidencia.py` | Bitácoras JSONL con fecha y protección de identificadores. |
| `observacion_celdas.py` | Celda actual y vecinas reportadas por el módem; identidad LTE sin clasificación de autenticidad. |
| `panel_bridge.py` | Admisión USB, parámetros y registro de ensayos iniciados desde Spring Boot. |
| `historial_panel.py` | Consulta paginada de ensayos finalizados y detalle por identificador. |
| `test_*.py` | Pruebas offline con puertos simulados; nunca envían SMS reales. |

Desde la carpeta de la placa:

```text
py -B -m unittest discover -v
```

La rama `visualPanel` supera **116 pruebas offline**: 69 del controlador y 47 del panel. Cubren admisión USB, historial paginado persistente, navegación durante un ensayo, ejecución única, incertidumbre, velocidades admitidas, observación continua de celdas y los ensayos SMS/IP. [Verificación actual](evidence/software-validation-visual-panel.json). Se conservan la [verificación histórica de 46 pruebas](evidence/software-validation-functional-v2.json) y la [anterior de 40 pruebas](evidence/software-validation.json).

## Referencias

La [observación de celdas](docs/observacion-celdas.md) documenta TAI, ECI, nombres y campos ausentes. La [preparación para UART con ESP32](docs/usb-uart-esp32.md) explica las velocidades del selector y el alcance del ensayo USB.

- [Manual de la placa BK-A7670SA-MASA](https://www.and-global.com/static/upload/file/20250609/1749462636708107.pdf): conexión USB y futuro uso UART con ESP32.
- [Manual AT SIMCom A76XX V1.09](https://files.waveshare.com/wiki/A7670E-Cat-1-GNSS-HAT/A76XX_Series_AT_Command_Manual_V1.09.pdf): sección 9.2 para SMS.
- [Guía de Windows y controladores de Waveshare](https://docs.waveshare.com/ESP32-S3-A7670E-4G/Windows): el controlador usado debe reconocer la interfaz real de la placa. No se incluyen instaladores binarios en el repositorio.
- [Perfil de Internet publicado por Movistar Perú](https://empresas.movistar.com.pe/portabilidad-configuracion-chip).
