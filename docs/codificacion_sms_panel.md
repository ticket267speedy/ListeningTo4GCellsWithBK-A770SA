# Texto SMS del panel

El panel conserva el texto escrito, incluidos espacios, puntuación, tildes, ñ y saltos de línea. No agrega prefijos ni translitera. La CLI histórica conserva su modo texto y su muestra original.

## Codificación y partes

`sms_encoding.py` selecciona GSM-7 cuando todos los caracteres pertenecen al alfabeto básico o a su extensión. Cada carácter extendido, como € o {, ocupa dos septetos. Los otros caracteres Unicode del plano básico usan UCS-2, dos octetos por carácter. La elección y el conteo siguen [3GPP TS 23.038 V18.0.0, §§4 y 6.2](https://www.etsi.org/deliver/etsi_ts/123000_123099/123038/18.00.00_60/ts_123038v180000p.pdf).

| Codificación | Una parte | Cada parte concatenada |
| --- | ---: | ---: |
| GSM-7 | 160 septetos | 152 septetos |
| UCS-2 | 70 caracteres | 66 caracteres |

La concatenación usa UDH con referencia de 16 bits, siete octetos. No divide escapes GSM ni caracteres UCS-2. La referencia se mantiene dentro de cada mensaje y cambia para cada copia de la tanda. TP-MR aumenta entre partes. El campo de cantidad admite hasta 255 partes, con hasta 38 760 septetos básicos o 16 830 caracteres UCS-2 por mensaje. Estos límites corresponden a [3GPP TS 23.040 V18.0.0, §§9.2.3.6, 9.2.3.16, 9.2.3.24.8](https://www.etsi.org/deliver/etsi_ts/123000_123099/123040/18.00.00_60/ts_123040v180000p.pdf).

UCS-2 no representa caracteres suplementarios mediante parejas de sustitutos. Por eso el panel rechaza esos caracteres antes de abrir USB, con un error junto al campo. Algunos símbolos como ☺ y ❤ sí están en el plano básico. No se afirma soporte universal de emoji ni se reemplazan silenciosamente por otros caracteres. Véase la [FAQ oficial de Unicode, diferencia entre UCS-2 y UTF-16](https://www.unicode.org/faq/utf_bom.html).

## Transporte y resultado

`sms_panel.py` usa `AT+CMGF=0` y `AT+CMGS=<longitud TPDU>`. El cuerpo contiene exclusivamente dígitos hexadecimales. Un CR, ESC o Ctrl-Z escrito por el usuario queda codificado dentro del PDU y no entra como control serie. La dirección SMSC inicial 00 conserva el centro ya configurado. La longitud CMGS excluye ese campo SMSC. Sólo el transporte escribe el Ctrl-Z final. Véase [3GPP TS 27.005 V18.0.0, §4.3](https://www.etsi.org/deliver/etsi_ts/127000_127099/127005/18.00.00_60/ts_127005v180000p.pdf).

SIMCom documenta modo PDU, prompt, Ctrl-Z y respuesta `+CMGS` seguida de `OK` en A76XX V1.09, §§9.2.3 y 9.2.13. El documento se identifica en el [catálogo oficial de SIMCom](https://www.simcom.com/technical_files-p1.html?filetype=0&pro_cat=0&pro_li=155&time=0). Se consultó el [PDF de SIMCom distribuido por Kamami](https://download.kamami.pl/p1189472-A76XX_Series_AT_Command_Manual_V1.09.pdf).

La tanda sigue conteniendo entre uno y cinco mensajes del usuario. La vista previa indica las partes por mensaje y el total de la tanda, porque cada parte requiere su propia transacción de red. El supervisor conserva su plazo total, incluso para textos largos.

Una parte confirmada emite `SMS_PARTE_ACEPTADA`. Sólo después de confirmar todas las partes se emite `SMS_ACEPTADO` y aumenta `smsAccepted`. Un rechazo o una respuesta incierta detiene inmediatamente la tanda, sin reintentos. Una interrupción entre partes ya confirmadas deja un mensaje incompleto, sin atribuir aceptación al mensaje entero. La aceptación no confirma recepción en el teléfono.

Se consulta, cambia y verifica CMGF. Se restaura y verifica su valor anterior al terminar si la sesión sigue sincronizada. CSCS y CSMP no se modifican. Una restauración pendiente impide el siguiente mensaje. Ni el destino codificado en hexadecimal ni el PDU se publican en la bitácora.

## Verificación sin hardware

`test_sms_encoding.py` verifica vectores conocidos GSM-7 y UCS-2, direcciones pares e impares, extensión, límites, UDH, reconstrucción independiente, controles y máximo de partes. `test_sms_batches.py` usa un puerto en memoria para comprobar aceptación lógica, referencias por copia, errores de la segunda parte, resultados inciertos, recuperación y restauración. Las regresiones de `test_sms_mock.py` cubren el transporte compartido y la CLI histórica.

Estas pruebas no abren COM ni envían SMS reales. No sustituyen una prueba posterior de interoperabilidad con la SIM, firmware y teléfono receptor.
