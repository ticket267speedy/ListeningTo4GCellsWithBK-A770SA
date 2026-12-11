# Observación de celdas del A7670

El servicio **Observación de celdas** del panel mantiene una sesión de consulta de la radio del módem conectado por USB. **Iniciar observación** abre esa sesión y **Detener observación** pide su cierre. La tecnología y el operador son resultados detectados; no son campos para solicitar una red. Se conserva la selección de red y no se envía una muestra SMS, eco ni HTTP. Una vez identificado el equipo, todas las fotografías se guardan en una misma bitácora de sesión.

La pantalla actualiza la tabla, el contador y la hora de la última lectura. Espera hasta cinco segundos después de cada fotografía antes de consultar otra vez: la cadencia depende del tiempo que tarde el módem. El plazo normal máximo es de quince minutos, acotado además por el supervisor. Detener interrumpe la pausa; si hay una consulta AT en curso, espera a que concluya o venza. Cambiar a Historial y volver a Pruebas conserva la sesión en segundo plano.

## Qué muestra

| Campo | Interpretación |
| --- | --- |
| PLMN | Código de red: MCC y MNC. Los ceros iniciales del MNC se conservan. |
| Operador | Nombre que devuelve COPS para el operador actual, si usa formato alfanumérico. No se asigna ese nombre a todas las vecinas. |
| TAC | Código del área de seguimiento LTE, mostrado en decimal. |
| TAI | PLMN y TAC, escritos como `MCC-MNC:TAC`. Identifica el área, que puede contener varias celdas. |
| ECI | Identificador de celda LTE dentro del PLMN. Junto con el PLMN forma el ECGI. |
| PCI | Identificador físico LTE; puede repetirse entre celdas. |
| EARFCN | Número de canal de radio LTE. |
| RSRP / RSRQ | Código de medida y consulta de origen. No se etiqueta como dBm/dB sin convertir su escala. |
| LAC / Cell ID | Campos separados cuando el módem informa una celda GSM o UMTS; no se presentan como TAC/ECI LTE. |

La estructura del TAI y del ECGI se describe en [3GPP TS 23.003, apartados 19.4 y 19.6, publicado por ETSI](https://www.etsi.org/deliver/etsi_ts/123000_123099/123003/18.07.00_60/ts_123003v180700p.pdf). El panel **no determina si una estación es auténtica o pirata**: anunciar un nombre o identificador de operador no constituye una prueba de autenticidad.

## Consultas y resultados

1. `AT+CPSI?` obtiene la celda actual y su tecnología. `NO SERVICE` produce una lista vacía explícita.
2. `AT+COPS?` obtiene el operador actual. Un resultado numérico conserva el PLMN de CPSI, pero no inventa un nombre comercial.
3. En LTE, `AT+CNETCI?` consulta las celdas que el firmware pueda reportar. Se conserva su modo vigente. Cada consulta espera hasta 10 s y termina antes al recibir respuesta completa.

`CNETCISRVINFO`, `CNETCIINTRAINFO` y `CNETCINONINFO` distinguen la celda servidora y vecinas de la misma u otra frecuencia. `GSMCIINFO` puede añadir vecinas GSM. Un identificador ausente o fuera de rango se presenta con un guion. La consulta puede ser incompleta; cero vecinas reportadas no demuestra que no existan otras estaciones. Dos filas actuales con distinta identidad corresponden a consultas sucesivas, no simultáneas. [Manual AT A76XX V1.09, CPSI](https://files.waveshare.com/wiki/A7670E-Cat-1-GNSS-HAT/A76XX_Series_AT_Command_Manual_V1.09.pdf#page=98), [nota CNETCI V1.01 de SIMCom](https://www.rbtronic.com.ua/simcom/LTE/Application%20Note/A76XX%20Series_CNETCI_Application%20Note_V1.01.pdf).

Un rechazo explícito de CNETCI conserva la observación actual con el aviso «vecinas no disponibles». La sesión se cierra sin nuevas órdenes porque el controlador deja ese canal bloqueado. Un timeout, reinicio o desconexión sigue siendo un fallo del ensayo. Las respuestas previas permanecen en su bitácora; no se reutilizan como evidencia de una lectura nueva. Detener antes de obtener una primera fotografía no se presenta como medición exitosa.

La lista no es un catálogo de operadores seleccionables. `AT+COPS=?` es un barrido diferente y no se ejecuta aquí. Tampoco se cambia de operador, se alteran bandas ni se diagnostica una estación falsa. La SIM BRCO puede estar en roaming: el operador de la red visitada no tiene por qué coincidir con la empresa que suministra la SIM.

## Validación

El parser se verifica con respuestas de referencia y bytes fragmentados: TAC hexadecimal/decimal, MNC de dos y tres dígitos, identidades ausentes, rangos, sentinelas de medidas, tecnología GSM, rechazo de consulta, reinicio y ausencia de servicio. El puente y el historial se comprueban con puertos en memoria. La compatibilidad de CNETCI y sus campos con el firmware instalado debe verificarse en la placa; estas pruebas de software no sustituyen esa observación física.
