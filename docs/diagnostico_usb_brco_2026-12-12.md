# Diagnóstico USB y verificación de Internet con BRCO

Fecha: 12 de diciembre de 2026. Horas expresadas en America/Bogota (UTC−05:00).

## Resultado confirmado

La SIM instalada para la prueba BRCO obtuvo registro LTE en roaming y salida HTTP a Internet con `m2m.business`. El ensayo `884e247e-0641-4f76-ae94-30a805877630`, iniciado a las 00:09:16, confirmó `+HTTPACTION: 0,204,0` a las 00:09:17. El registro, contexto e IP siguieron disponibles después del GET. La bitácora original permanece en el historial local y no se ha reescrito.

La consulta fue un GET a `http://connectivitycheck.gstatic.com/generate_204`. El servidor devolvió el estado esperado 204 y un cuerpo de cero bytes. Los 1303 ms registrados corresponden a la operación HTTP observada desde el PC; no son un RTT de radio ni una estadística representativa de latencia.

## Tres situaciones distintas

| Situación | Evidencia | Interpretación |
| --- | --- | --- |
| Error de formato del teléfono | El formulario rechazó un destino sin formato internacional antes de ejecutar. | No era un error AT ni un rechazo de SMS por BRCO. No se abrió el puerto para ese intento. |
| COM6 presente pero silencioso | AT con el controlador del proyecto y una consulta mínima independiente devolvieron cero bytes en 10 s. Windows informaba estado correcto del dispositivo. | La enumeración USB no acredita un canal AT operativo. No se llegó a consultar SIM, APN ni red en esos intentos. |
| Prueba posterior a reconexión | AT, SIM, registro, contexto e HTTP respondieron correctamente. | Salida HTTP comprobada sobre LTE. No identifica por qué el canal anterior había quedado silencioso. |

La consulta independiente utilizó los valores predeterminados DTR/RTS de pySerial y `AT` terminado en CR; el programa usa DTR/RTS desactivados y CR/LF. Ambos intentos iniciales recibieron cero bytes. No se atribuye la recuperación a esas señales: ocurrió después de desconectar y volver a conectar físicamente la placa.

## Equipo e interfaces observadas

- Modelo: A7670SA-MASA; firmware: A131B03A7670M6C_M.
- USB VID/PID: 1E0E:9011. COM6 es AT; COM9 es Diagnostics; COM10 es NMEA. Son funciones distintas de la misma placa.
- Las tres interfaces aparecían con estado OK y código de error de Windows 0.
- Controlador firmado de SimTech Incorporated, versión 2.1.2.2, fecha informada 24 de marzo de 2016. Su antigüedad por sí sola no demuestra que sea la causa.
- El selector del panel muestra únicamente candidatos AT identificados. Un auricular USB no se selecciona por compartir el conector físico USB-C.
- El último modo confirmado es CNMP=38, LTE exclusivo. El ensayo exitoso no cambió ese valor porque ya estaba seleccionado.

El manual específico de la placa permite alimentación y comunicación sólo por USB, retirando las conexiones de CN101. Prescribe seleccionar el puerto AT y 115200. Su captura usa la composición 9001; el equipo observado enumera 9011. El filtro comprueba fabricante/VID y función AT, no exige ese PID de ejemplo. [Manual BK-A7670, §5](https://www.and-global.com/static/upload/file/20250609/1749462636708107.pdf#page=8).

## Secuencia verificada tras reconectar

1. Abrir COM6 y recibir OK a AT; comprobar fabricante, modelo y firmware.
2. Consultar CFUN=1 y CPIN=READY: radio habilitada y SIM lista.
3. Consultar CNMP=38, CPSI LTE Online en banda 4 y COPS con acceso LTE.
4. Consultar CEREG=0,5: registrado en roaming. También se observaron CREG=0,5 y CGREG=0,5.
5. Consultar CGATT=1, CGACT=1,1 y una IPv4 asignada al CID 1. El perfil leído era IP / m2m.business.
6. Ejecutar desde el panel un único GET. Recibir OK y después el resultado diferido HTTP 204 / 0 bytes.
7. Cerrar el cliente HTTP y comprobar de nuevo registro y contexto; cerrar la bitácora con resultado correcto.

La aceptación de registro y un GET correcto no prueban SMS. El SMS conserva su propio procedimiento: número válido, registro, formato de texto, CMGS, prompt, cuerpo, un único Ctrl-Z, referencia y OK. La recepción en el teléfono es una comprobación adicional.

## Correcciones de software

- El selector ofrece Perú, Brasil y EE. UU. Perú móvil usa una casilla de 9 dígitos; Brasil y EE. UU. separan área y número local. Cada campo limita sus dígitos y muestra errores breves durante la edición. Las sugerencias de área usan un catálogo geográfico local. El panel muestra el número internacional que enviará.
- Los errores de preparación se explican junto al formulario y se distinguen del resultado de un ensayo histórico. Un teléfono incompleto no bloquea HTTP, ping ni observación.
- El selector omite Diagnostics y NMEA. Estar detectado no se presenta como garantía de respuesta AT.
- Los fallos de E/S conservan tipo, mensaje, fase y última orden, ocultando datos privados. Si falla también el cierre, se conserva la primera causa. Un intento sin placa identificada sigue sin crear historial de ensayo.
- La preparación IP conserva el estado de registro también cuando aún no hay servicio compatible; esas lecturas diagnósticas no autorizan tráfico.
- La respuesta SMS admite el timestamp opcional de CMGS definido por ETSI, además de la forma utilizada por SIMCom. Referencia y OK siguen siendo obligatorios; no se duplica el envío.

## Límites de diagnóstico de este firmware

La consulta física `AT+CEREG=?` devolvió `(0-2)`. No se deben enviar a ciegas `CEREG=3` o `CEREG=5` para solicitar causas de rechazo: ETSI define esas posibilidades, pero no están anunciadas por este firmware. `CEER` devolvió `"0 Unknown"`; es un informe histórico y no permite explicar por sí solo un rechazo EPS. [ETSI TS 27.007, §§6.10 y 10.1.22](https://www.etsi.org/deliver/etsi_ts/127000_127099/127007/18.08.00_60/ts_127007v180800p.pdf).

No quedó aislada la causa de los anteriores cero bytes: alimentación, contacto físico, suspensión, controlador o firmware siguen siendo posibilidades sin confirmar. No se cambiaron drivers, señales físicas, bandas ni tiempos por conjetura. USB y UART son enlaces distintos; la salida HTTP por USB valida esta secuencia en este montaje, no la futura alimentación ni el enlace eléctrico del ESP32. [SIMCom Sleep Mode, §§2–3](https://make.net.za/wp-content/datasheets/SIMCom%20A76XX%20Series%20Sleep%20Mode%20Application%20Note%20v1.02.pdf#page=7).

## Texto para comunicar a soporte si reaparece el problema

> Probamos un A7670SA-MASA, firmware A131B03A7670M6C_M, con la SIM de BRCO y APN m2m.business. El 12/12/2026 a las 00:09 UTC−05:00 obtuvimos registro LTE en roaming, attach y CID 1 activos, y un GET HTTP 204 correcto. Hubo estados de rechazo de registro en sesiones anteriores, sin causa específica capturada, además de un problema separado de comunicación USB que desapareció al reconectar. Solicitamos confirmar la provisión de datos/SMS, redes asociadas y tecnologías admitidas para esta SIM en Perú y Brasil, y qué información necesitan para correlacionar un rechazo si vuelve a ocurrir.

Los identificadores privados de la SIM se aportan únicamente por el canal autorizado de soporte. Este texto no atribuye el fallo USB a BRCO ni declara una falla de Internet que la prueba posterior no reproduce.

## Referencias para el formulario y SMS

- [MTC: numeración móvil peruana](https://portal.mtc.gob.pe/page_english/front-end/services/questions.html).
- [NANPA: estructura del plan +1](https://nanpa.com/about).
- [Anatel: Resolución 749, estructura de numeración](https://informacoes.anatel.gov.br/legislacao/resolucoes/2022/1641-resolucao-749).
- [UIT E.164](https://www.itu.int/rec/T-REC-E.164/en).
- [ETSI TS 27.005, §§3.1 y 3.5.1](https://www.etsi.org/deliver/etsi_ts/127000_127099/127005/18.00.00_60/ts_127005v180000p.pdf).
