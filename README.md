# OHM · BK-A7670SA-MASA por USB

Prueba de una placa celular SIMCom desde Python, antes de integrarla con un ESP32. La placa utilizada es **BK-A7670SA-MASA**, aunque el nombre del repositorio contiene `BK-A770SA`.

La rama `testingWithCommercialSIM` conserva el código y la evidencia de un **SMS con telemetría simulada enviado desde una SIM comercial y recibido en otro celular**. La SIM emisora era Movistar Perú. El registro previo al envío fue LTE banda 4 en red propia; esto no identifica por sí solo el mecanismo de transporte del SMS ni demuestra acceso a Internet por LTE.

## Ejecutar la prueba

Requiere Python 3.10 o posterior y el controlador del puerto AT de SIMCom. La placa debe tener SIM, antena y un cable USB de datos. En el ensayo se identificó el puerto **SimTech HS-USB AT Port, COM6**; puede cambiar en otro equipo.

```text
cd BK-A7670SA-MASA
py -m pip install -r requirements.txt
py configurador.py --list-ports
py configurador.py --diagnostico --puerto COM6
py sms_mock.py
```

Sin `--enviar`, el programa sólo muestra la muestra simulada y no abre el puerto:

```text
OHM MOCK seq=1 rpm=3200 tempC=78.5 batV=12.4 velKmh=42.0
```

Para enviar **un solo mensaje**, reemplaza el marcador por un número internacional autorizado, con código de país. Cada ejecución con `--enviar` solicita otro SMS.

```text
py sms_mock.py --enviar --puerto COM6 --destino "+CODIGOPAISNUMERO" --secuencia 1
```

Puedes cambiar los valores simulados en `TelemetriaMock`, dentro de `telemetria_mock.py`. `MOCK` identifica datos ficticios; las unidades son RPM, grados Celsius, voltios y km/h. La muestra ocupa 56 caracteres del alfabeto GSM básico, equivalentes a 56 septetos. **GSM-7 es una codificación de texto, no una selección de red 2G.**

## Manejo de errores

El programa confirma SIM lista y registro celular, con una espera finita configurable mediante `--espera-registro`. Comprueba y ajusta el formato SMS, espera el indicador `>` antes del texto y solicita el envío una sola vez con Ctrl-Z. Sólo acepta como confirmación la referencia `+CMGS` acompañada de `OK`.

- Antes de Ctrl-Z, un fallo cancela la entrada de texto cuando es posible.
- Después de Ctrl-Z, un timeout o corte deja un resultado **incierto**, con código de salida `3`. No se reenvía automáticamente: el mensaje podría haber salido.
- Un rechazo explícito termina con código `2`. La aceptación por la red termina con código `0`; la recepción en el celular requiere comprobación independiente.
- Si falla la restauración de ajustes después de una aceptación confirmada, la bitácora conserva esa aceptación y señala la restauración pendiente.

Las bitácoras locales se guardan en `BK-A7670SA-MASA/bitacoras/` y ocultan el destinatario. Esa carpeta no se publica. La evidencia incluida en este repositorio es un extracto revisado del ensayo comercial.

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
| `--red lte` | Solicita sólo 4G y exige registro EPS y tecnología LTE antes de enviar. |

El programa valida la lista de capacidades, escribe el modo sólo si difiere y verifica la lectura. Si una selección estricta no consigue registro compatible dentro del plazo, no solicita el SMS. No cambia silenciosamente a otra generación. Al terminar intenta restaurar la preferencia anterior; si la sesión quedó incierta, deja constancia de la restauración pendiente y no envía más comandos.

La consulta de capacidades se probó físicamente; los cambios de modo y su restauración se verificaron con puertos simulados. Los SMS comerciales recibidos se enviaron con la preferencia automática preexistente. [Explicación del programa y los conceptos](docs/sms-program-flow.md).

## Código y comprobaciones

| Archivo | Responsabilidad |
| --- | --- |
| `sms_mock.py` | Vista previa, registro celular, envío único, confirmación y restauración de ajustes. |
| `telemetria_mock.py` | Muestra simulada y validaciones de valores y longitud. |
| `red_celular.py` | Capacidades del firmware, selección temporal y restauración de generación. |
| `terminal_at.py` | Encuadre de respuestas AT, errores, notificaciones y prompt SMS. |
| `configurador.py` | Inventario, selección del puerto y diagnóstico/datos del módem. |
| `modem_brco.py` | Consultas comunes, perfiles de datos y pruebas ICMP/HTTP. |
| `inventario_usb.py` | Inventario de interfaces y puertos, sin abrirlos. |
| `evidencia.py` | Bitácoras JSONL con fecha y protección de identificadores. |
| `test_*.py` | Pruebas offline con puertos simulados; nunca envían SMS reales. |

Desde la carpeta de la placa:

```text
py -B -m unittest discover -v
```

La versión publicada supera **30 pruebas offline**. Cubren respuestas fragmentadas, errores y timeouts, prompt sin salto de línea, envío incierto, un único Ctrl-Z, restauración fallida, validación de la muestra y selección estricta de generación. [Resultado de la verificación de esta copia](evidence/software-validation.json).

## Referencias

- [Manual de la placa BK-A7670SA-MASA](https://www.and-global.com/static/upload/file/20250609/1749462636708107.pdf): conexión USB y futuro uso UART con ESP32.
- [Manual AT SIMCom A76XX V1.09](https://files.waveshare.com/wiki/A7670E-Cat-1-GNSS-HAT/A76XX_Series_AT_Command_Manual_V1.09.pdf): sección 9.2 para SMS.
- [Guía de Windows y controladores de Waveshare](https://docs.waveshare.com/ESP32-S3-A7670E-4G/Windows): el controlador usado debe reconocer la interfaz real de la placa. No se incluyen instaladores binarios en el repositorio.
- [Perfil de Internet publicado por Movistar Perú](https://empresas.movistar.com.pe/portabilidad-configuracion-chip).
