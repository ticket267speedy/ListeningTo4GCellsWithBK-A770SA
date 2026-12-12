# Revisión de la secuencia AT

Fecha: 11 de diciembre de 2026. Alcance: servicios del panel local, su controlador Python y la evidencia conservada. Las comprobaciones con transporte en memoria no prueban cobertura ni acceso público a Internet.

## Evidencia y alcance

El primer intento abrió COM6, pero no recibió ningún byte al enviar AT. La reconexión física recuperó AT y la identificación A7670SA-MASA sin cambiar radio ni APN. No quedó determinada la causa de aquel silencio.

La SIM informó READY y la radio CFUN=1. En consultas posteriores se observaron rechazos de registro CREG/CEREG, seguidos de ausencia de registro; CEER devolvió Unknown. Esto no identifica una causa contractual ni demuestra un APN incorrecto. El monitor consultivo no configura el APN ni prueba Internet.

Una observación alcanzó una celda GSM y después recibió una identidad no utilizable con PLMN 000-00 y área/celda cero. Esa sesión fue interrumpida por falta de espacio en disco. Después de liberar espacio se verificó otra sesión de siete lecturas, parada ordenada y cierre de bitácora; esa ejecución tampoco demostró conexión IP.

La primera prueba HTTP con perfil BRCO encontró todavía APN movistar.pe en el CID 1. Lo cambió a m2m.business y, después de reactivar la radio, recibió un terminal CPIN con CME ERROR: SIM busy. Se detuvo antes de solicitar HTTP. Esta evidencia añadió un caso transitorio específico al procedimiento de preparación.

La siguiente prueba HTTP pasó la comprobación de la SIM y confirmó el perfil m2m.business, pero la comunicación serie se interrumpió durante una consulta CSQ mientras esperaba servicio LTE. No llegó a enviar HTTPACTION. Una consulta posterior abrió COM6 y agotó 10 s sin recibir bytes. La presencia del puerto en Windows no demuestra que el módem esté respondiendo. La causa física o de controlador sigue sin determinarse; no se ha confirmado acceso público a Internet. Tampoco se pudo confirmar la restauración de CNMP=2: el último modo leído fue CNMP=38, LTE exclusivo.

## Defectos corregidos

### Verificación posterior: 12 de diciembre de 2026

Tras una nueva desconexión física de 10 s y espera de arranque de 20 s, se recuperó la respuesta AT. El firmware A131B03A7670M6C_M confirmó SIM READY, LTE Online, registro en roaming (CEREG=5), attach y CID 1 activos con el APN m2m.business. La prueba `884e247e-0641-4f76-ae94-30a805877630` terminó correctamente a las 00:09, hora de Bogotá: `+HTTPACTION: 0,204,0`. Queda confirmada la salida HTTP a Internet en esa sesión. La causa del silencio USB anterior sigue sin determinarse.

El [informe de diagnóstico y verificación](diagnostico_usb_brco_2026-12-12.md) distingue el error local de teléfono, la selección de interfaces USB y la evidencia de conexión móvil.

### Cambios de la revisión inicial

1. **Preparación de radio dependiente de una notificación espontánea.** CFUN=1 exigía también una URC CPIN READY. Ahora se espera el terminal de CFUN, se verifica CFUN? y se consulta CPIN? dentro de una ventana conjunta de 45 s. NOT READY y el terminal explícito SIM busy (CME 14) permiten nuevas consultas CPIN dentro de ese mismo plazo. PIN/PUK, respuestas ambiguas, timeout y otros errores detienen la preparación. La orden de cambio de radio se envía una vez.
2. **Estados transitorios de datos tratados como resultado definitivo.** El recorrido IP actual comparte el plazo configurado entre registro, attach, contexto e IPv4. Se consultan estados pendientes hasta obtener coherencia o agotar el plazo. Un rechazo actual queda registrado; no habilita tráfico. Antes de transmitir se vuelve a comprobar el registro. La comprobación posterior al tráfico conserva el fallo ante pérdida de servicio.
3. **Identidad actual inválida presentada como celda identificada.** Se conserva Operation Mode. Una respuesta CPSI fuera de Online o sin PLMN/identificadores válidos no produce esa fila. El valor cero por sí solo no se considera inválido. Las mediciones parciales de vecinas siguen disponibles y la respuesta original permanece en la bitácora.
4. **Detalle del historial recortado.** La consulta de un ensayo devuelve todos sus eventos y lecturas. Los resúmenes consultados continuamente permanecen acotados. La vista explica comandos y separa avisos espontáneos de respuestas.

## Límites conservados

- Una transacción AT que perdió sincronización no vuelve a utilizarse; no hay reintentos automáticos de tráfico.
- En LTE no se activa manualmente CID 1. En GSM exclusivo, la preparación puede solicitar su activación una vez.
- La presencia de una celda no equivale a registro aceptado. «Observación completada» tampoco equivale a conectividad IP.
- Los plazos acotan consultas y pausas; la escritura y la lectura serie pueden añadir su latencia de transporte.
- Una URC CPIN aislada e idéntica a una respuesta solicitada no lleva identificador que permita distinguir su origen. Las respuestas duplicadas se rechazan.
- Las esperas de registro/contexto descritas corresponden al recorrido IP actual del panel. Los comandos históricos de configurador.py y la política de rechazo SMS no se han unificado en esta revisión.
- No se atribuye el rechazo observado a BRCO, al APN ni a estas debilidades sin una prueba IP posterior que lo respalde.

## Referencias

- [SIMCom A76XX AT Command Manual V1.09](https://files.waveshare.com/wiki/A7670E-Cat-1-GNSS-HAT/A76XX_Series_AT_Command_Manual_V1.09.pdf): CFUN, CPIN, CEREG, CGACT, CPSI y CATR.
- [SIMCom Low Power Mode Application Note V1.01, §6.2](https://www.rbtronic.com.ua/simcom/LTE/Application%20Note/A76XX%20Series_Low_Power_Mode_Application_Note_V1.01.pdf#page=17): secuencia de perfil APN. La notificación READY que muestra el ejemplo no sustituye la comprobación explícita del estado.

Las regresiones cubren respuestas ausentes o fragmentadas, READY sin URC, estados transitorios, presupuesto temporal compartido, activación GSM única, pérdida posterior al tráfico, identidad inválida y conservación del historial completo.
