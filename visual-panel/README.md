# Banco de ensayos celulares

Spring Boot sirve la interfaz React y la API desde el mismo JAR en un único puerto local. El operador elige una tanda de uno a cinco SMS, un eco ICMP, un GET HTTP o el monitor continuo de celdas. Python conduce el ensayo en la placa BK-A7670SA-MASA mediante el controlador serie del proyecto. Al terminar, el panel presenta el resultado y espera la siguiente orden.

## Arrancar en Windows con Git Bash

Requiere JDK 17, Maven 3.9, Node.js con npm y Python 3.10 o posterior. Para operar la placa, instala el controlador de su puerto AT y conecta la alimentación, la antena y el cable USB de datos. Desde la raíz del repositorio, prepara el entorno y compila el panel.

```bash
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r BK-A7670SA-MASA/requirements.txt
export PANEL_PYTHON="$(cygpath -aw .venv/Scripts/python.exe)"
cd visual-panel
npm ci
npm run build
mvn clean package
java -jar target/visual-panel.jar
```

Abre [el panel local](http://127.0.0.1:8765). Desde una terminal nueva en la raíz del repositorio puedes arrancar el JAR ya construido.

```bash
export PANEL_PYTHON="$(cygpath -aw .venv/Scripts/python.exe)"
java -jar visual-panel/target/visual-panel.jar
```

La opción `--port 8766` permite cambiar de puerto. Java encuentra el puente Python junto al proyecto. Usa Ctrl+C en la terminal para cerrar Spring Boot al finalizar la sesión.

## Preparar y ejecutar

1. Elige un servicio. Para SMS selecciona Perú, Brasil o EE. UU. El celular peruano tiene una casilla de 9 dígitos. Brasil muestra DDD de 2 y celular de 9. EE. UU. muestra área de 3 y número local de 7. Desde el segundo dígito del área aparecen sugerencias de regiones: hasta cinco visibles, con desplazamiento dentro de la lista. Los prefijos inválidos muestran avisos breves al escribir. Los campos limitan su longitud. Puedes pegar el teléfono completo: se limpian separadores y se distribuyen sus partes sin recortar números largos. Revisa el destino compuesto y el tipo de muestra. Selecciona entre 1 y 5 SMS. La opción Texto envía exactamente el contenido escrito. La telemetría conserva la marca OHM MOCK. Los mensajes del panel no incluyen un identificador de muestra. Para SMS, ping y HTTP elige 2G o 4G. El valor inicial es 4G. Para ping o HTTP selecciona también el perfil de la SIM y un destino accesible desde su APN. La **Observación de celdas** conserva la preferencia de radio actual.
2. Pulsa **Buscar puertos** para consultar el inventario USB. El selector muestra sólo interfaces AT identificadas de SIMCom; omite Diagnostics y NMEA. Un único candidato queda seleccionado automáticamente al abrir el panel y al actualizar el inventario. Si aparecen varios, elige el de la placa. La identidad A7670 y su respuesta se comprueban al ejecutar.
3. Pulsa **Preparar vista previa**. El panel valida la configuración con el puerto cerrado. Los errores aparecen junto al campo y reciben foco. Un error general también se desplaza a la vista. Al editar un campo debes preparar una nueva vista previa.
4. Pulsa **Enviar N SMS** para la cantidad revisada, **Ejecutar una vez en la placa** para ping o HTTP, o **Iniciar observación** para el monitor de celdas. El panel reserva la placa, abre y sincroniza el puerto y comprueba fabricante, modelo A7670 y revisión mediante consultas AT. La admisión y el servicio utilizan la misma conexión serie.
5. La página de Pruebas muestra el avance, la última lectura y el control de parada. Al terminar, abre el detalle en el historial: allí se conservan el selector de lecturas, la tabla de celdas y los eventos agrupados por etapa. Cada comando incluye su significado y sus respuestas. Los avisos espontáneos se presentan por separado. La aceptación de un SMS por la red requiere una referencia del módem y su confirmación. La recepción en el teléfono se comprueba por separado.

El texto admite puntuación, tildes, saltos de línea y caracteres representables en GSM-7 o UCS-2. Los textos largos se dividen en partes SMS y la vista previa muestra cuántas necesita cada mensaje. El contador de la tanda cuenta mensajes completos, confirmados sólo después de aceptar todas sus partes. Algunos emoji fuera del plano Unicode BMP no se representan en UCS-2 y se señalan junto al texto. [Codificación, límites y fuentes técnicas](../docs/codificacion_sms_panel.md).

La tanda SMS mantiene una sola conexión con la placa. Envía el mismo contenido, espera la aceptación de la red y deja dos segundos antes del siguiente mensaje. El primer fallo o envío incierto detiene la tanda. El panel y el historial muestran cuántos SMS fueron aceptados de los solicitados. Una aceptación parcial no convierte toda la tanda en correcta. Si todos fueron aceptados y falla el cierre, se conserva la aceptación con su advertencia. No hay reenvíos automáticos.

Si falta la placa, el puerto está ocupado o el equipo responde con otra identidad, el monitor muestra el error de conexión y vuelve a espera. Sólo un equipo identificado inicia un ensayo y crea su bitácora. Desde ese punto quedan registrados los fallos de SIM, registro, servicio y desconexión. Cuando vence un plazo o se corta la comunicación después de solicitar tráfico sin confirmación, el resultado puede quedar **Incierto**. El programa espera una nueva orden del operador.

En **Observación de celdas**, el módem informa la tecnología y el operador. Cada lectura actualiza la tabla con su hora. El monitor espera cinco segundos después de completar una lectura antes de empezar la siguiente. **Detener observación** permite cerrar la sesión al terminar la consulta pendiente, que puede durar hasta 30 segundos. El límite habitual para iniciar lecturas es de 15 minutos, y la vista previa indica el límite efectivo. Si el módem rechaza la consulta de vecinas, el controlador bloquea nuevas órdenes en ese canal; la sesión conserva la lectura parcial y termina.

El detalle del historial devuelve todas las lecturas y eventos guardados, incluida la identificación inicial de la placa. El estado que se consulta continuamente conserva una ventana acotada para mostrar el avance. Un guion indica que falta un campo. En LTE, el PLMN junto al TAC identifica el área de seguimiento (TAI), y el ECI identifica una celda dentro del PLMN. Una respuesta CPSI con identidad inválida o radio fuera de Online no se presenta como celda actual identificada; el texto original queda en los eventos. Los identificadores y las medidas de radio por sí solos dejan la autenticidad de una estación **no determinada**. «Observación completada» confirma la ejecución de las consultas, no el registro celular ni Internet.

Los perfiles explícitos de datos pueden modificar el APN almacenado en el CID 1. El SMS utiliza la SIM instalada. La vista previa concede un identificador de un solo uso, válido durante 10 minutos. El panel conserva hasta 16 vistas previas y admite un único ensayo o comprobación de placa en curso.

## Historial, límites y pruebas

Después del primer ensayo finalizado correctamente, aparece **Ver historial de ensayos** debajo del indicador de actividad. Abre una página paginada con los resultados guardados, incluidos los fallidos e inciertos. Selecciona un ensayo para ver su detalle. Puedes volver a **Pruebas** mientras el ensayo sigue en marcha.

Cada ensayo iniciado escribe un archivo JSONL en `BK-A7670SA-MASA/bitacoras/panel/` por defecto, incluidas todas las lecturas de una sesión de observación. El directorio base se configura en `BITACORAS` en el archivo de la placa. Spring Boot vuelve a consultar estos archivos al reiniciarse. El número de destino y las credenciales APN se omiten en los registros del controlador y se transmiten al proceso Python por su entrada estándar.

El formulario aplica los límites del controlador para el registro (1–300 s), el prompt SMS (1–60 s), la confirmación SMS (1–120 s), la respuesta del eco (10 000–100 000 ms), la conexión HTTP (20–120 s) y la recepción HTTP (2–120 s). El supervisor aplica un plazo total de 1 200 s por ensayo, incluida toda la tanda SMS. Si vence, se conservan los aceptados y la tanda termina con su resultado parcial. Puede ajustarse con `PANEL_TIMEOUT_SECONDS` entre 1 y 3 600 s antes de arrancar Java.

Para ping y HTTP, la ventana de registro también incluye comprobar attach, contexto e IPv4 antes de transmitir. Los estados pendientes se vuelven a consultar dentro del mismo plazo, incluidos los rechazos de registro observados durante esa preparación. Los errores AT o de transporte detienen la sesión, salvo el terminal explícito SIM busy de CPIN durante la preparación. La preparación de radio y SIM tiene su propio límite conjunto de 45 s: después del OK de CFUN se consultan CFUN y CPIN; no se exige recibir un aviso espontáneo READY. NOT READY y SIM busy permiten repetir únicamente CPIN dentro del plazo restante. No se repite el envío de SMS, ping o GET por estas esperas. [Revisión de la secuencia AT](../docs/revision_secuencia_at.md).

Desde la raíz del repositorio, después de compilar el JAR, ejecuta las comprobaciones con puertos en memoria y un controlador de prueba.

```bash
.venv/Scripts/python.exe -B -m unittest discover -s BK-A7670SA-MASA -v
.venv/Scripts/python.exe -B -m unittest discover -s visual-panel/tests -v
node --test visual-panel/tests/*.test.mjs
```

[Procedimiento del ensayo y criterios de verificación](../docs/diagramas/guia_testing_brco.md)

[Diagnóstico USB y verificación LTE/HTTP con BRCO, 12 de diciembre](../docs/diagnostico_usb_brco_2026-12-12.md)

[Fuentes y actualización del catálogo de áreas telefónicas](../docs/fuentes_areas_sms.md)
