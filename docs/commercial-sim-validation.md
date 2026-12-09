# Ensayo comercial de SMS con telemetría simulada

Fecha: 8 de diciembre de 2026. Las horas registradas usan UTC−5.

## Montaje y alcance

Placa BK-A7670SA-MASA con SIM comercial Movistar Perú, antena y conexión USB al PC. El puerto AT era COM6 y el firmware informado fue `A131B03A7670M6C_M`. Python ordena la operación por USB; el módulo celular transmite el SMS. El ESP32 no interviene.

La lectura previa al envío indicó `LTE,Online`, banda 4, operador `71606`, `CREG=1` y `CEREG=1` (red propia). No se capturó el protocolo interno empleado por la red para transportar el SMS. La codificación GSM-7 del mensaje no implica una conexión de radio 2G.

## Muestra y evidencia

```text
OHM MOCK seq=1 rpm=3200 tempC=78.5 batV=12.4 velKmh=42.0
```

La muestra contiene 56 septetos y cabe en un SMS. Se verificaron `CMGF=1`, `CSCS="IRA"` y `CSMP=17,167,0,0` antes de transmitir. Se envió un único Ctrl-Z a las **18:21:10.023**. Llegaron `+CMGS: 235` a las **18:21:10.958** y `OK` a las **18:21:10.967**. Después se restauró `CMGF=0` y se cerró COM6.

Los aproximadamente 0,944 segundos entre la solicitud y el `OK` corresponden a la aceptación del SMS por la red. No representan la latencia de Internet ni el tiempo hasta que el mensaje apareció en el teléfono receptor.

El usuario confirmó la recepción en este chat. Esa confirmación se registró a las **18:22:25.152**; es la hora de registro de evidencia humana, no una marca automática de entrega.

- [Extracto de la transacción real](../evidence/commercial-sms.jsonl).
- [Confirmación humana de recepción](../evidence/commercial-receipt.jsonl).

El extracto conserva los registros relevantes de la captura original `20261208_182109_587784_sms.jsonl`, sin destinatario, identificadores de SIM/equipo ni inventario del PC. El receptor se proporciona en tiempo de ejecución y no está incorporado al código.

## Comprobación de software

La versión comercial de referencia, commit `40f2d61`, contenía 30 pruebas con puertos simulados. La versión configurable amplía la suite a 40. Comprueba que un `OK` aislado no se confunda con una aceptación SMS, que se espere el prompt y que un fallo posterior a Ctrl-Z no provoque un reenvío. También verifica que los errores de restauración no conviertan una aceptación confirmada en un falso fallo de envío y que una selección estricta de generación no recurra a otra tecnología. [Verificación de la versión actual](../evidence/software-validation.json).

## Trabajo pendiente

Este ensayo confirma SMS comercial de extremo a extremo. El acceso a Internet por LTE y la integración con ESP32 requieren pruebas adicionales. Los resultados de otras SIM se mantienen fuera de la evidencia comercial de esta rama.
