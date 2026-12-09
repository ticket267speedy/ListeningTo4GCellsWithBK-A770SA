# Cómo funciona el programa SMS

La **placa** es el conjunto electrónico conectado por USB. El **módulo celular o módem** es el SIMCom A7670SA-MASA montado en ella: se registra en la red y transmite. La **SIM** identifica la suscripción y los servicios habilitados. El programa Python controla el módulo mediante órdenes AT; no reprograma la SIM.

## Tres conceptos diferentes

| Concepto | En esta prueba |
| --- | --- |
| Tecnología de radio | GSM/EGPRS es 2G; LTE es 4G. La unidad anuncia ambos modos y automático, no WCDMA/3G. |
| Servicio | SMS es mensajería del operador. Una prueba SMS no demuestra navegación, MQTT o HTTP por Internet. |
| Codificación del texto | GSM-7 es el alfabeto del mensaje. Puede usarse para SMS aunque el equipo esté registrado en LTE. |

Las redes de los operadores encaminan el mensaje al receptor. Emisor y receptor no necesitan usar la misma generación. La disponibilidad del servicio SMS sobre una red LTE depende del equipo y de la red; el registro LTE antes del envío no revela por sí solo su transporte interno. No se presupone que 4G incorpore automáticamente todos los servicios anteriores.

## Flujo del envío

```mermaid
flowchart TD
    A[Crear y validar muestra MOCK] --> B{¿Se pidió enviar?}
    B -- No --> C[Mostrar vista previa sin abrir USB]
    B -- Sí --> D[Abrir puerto AT e identificar módulo y SIM]
    D --> E[Aplicar preferencia de radio solicitada si corresponde]
    E --> F[Verificar formato del SMS y registro celular]
    F --> G[Solicitar CMGS y esperar el prompt]
    G --> H[Escribir texto y un solo Ctrl-Z]
    H --> I{Resultado}
    I -- Referencia CMGS y OK --> J[SMS aceptado por la red]
    I -- Error explícito --> K[Rechazo registrado]
    I -- Corte o timeout --> L[Resultado incierto sin reenvío]
    J --> M[Restaurar ajustes cuando la sesión lo permite y cerrar]
    K --> M
    L --> M
```

Edita las magnitudes ficticias en `config.py`. `opciones_ensayo.py` construye la muestra elegida y valida las opciones antes de abrir el puerto. El formato de telemetría usa `TelemetriaMock`, mientras que los formatos de texto y contador conservan el identificador `OHM MOCK` y la secuencia. [Configuración de la placa](../BK-A7670SA-MASA/config.py)

`sms_mock.py` coordina el ensayo. `terminal_at.py` conserva respuestas fragmentadas y reconoce el prompt `>` incluso sin salto de línea. Las operaciones son secuenciales: no hay varias órdenes AT pendientes a la vez. Un timeout deja bloqueada la sesión para no interpretar una respuesta tardía como la confirmación de otra orden.

`red_celular.py` consulta las opciones del firmware antes de seleccionar una generación. Los modos estrictos requieren que el registro y la tecnología observada coincidan con la elección. La selección es temporal para el ensayo: se intenta restaurar el modo anterior al finalizar.

## Qué significan los resultados

`+CMGS` junto con `OK` confirma la aceptación del SMS por la red. La recepción en el otro teléfono se comprobó por confirmación humana. Un corte después de Ctrl-Z puede ocurrir después de que el mensaje haya salido, por eso el programa no reintenta automáticamente.

Las bitácoras guardan los pasos y sus respuestas con fecha. El destinatario proviene de `DESTINO_SMS` o de `--destino` y permanece oculto en los registros. Las pruebas automáticas usan un puerto simulado para verificar errores, tiempos límite, selección de radio y un único envío por ejecución.

La siguiente integración con ESP32 puede conservar el mismo protocolo AT y el mismo orden de operaciones, sustituyendo el transporte USB del PC por UART. El formato de la muestra puede conservarse mientras se reemplazan los valores ficticios por lecturas reales.

Referencias: [familia A7670 de SIMCom](https://cn.simcom.com/product/A7670X.html), [manual AT A76XX, secciones 4.2.7 y 9.2](https://files.waveshare.com/wiki/A7670E-Cat-1-GNSS-HAT/A76XX_Series_AT_Command_Manual_V1.09.pdf).
