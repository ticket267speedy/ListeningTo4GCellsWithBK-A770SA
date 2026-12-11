# Banco de ensayos celulares

Spring Boot sirve la interfaz React y la API desde el mismo JAR en un único puerto local. El operador elige un SMS de muestra, un eco ICMP, un GET HTTP o el monitor continuo de celdas. Python conduce el ensayo en la placa BK-A7670SA-MASA mediante el controlador serie del proyecto. Al terminar, el panel presenta el resultado y espera la siguiente orden.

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

1. Elige un servicio. Para SMS indica el número autorizado en formato internacional y el tipo de muestra. Para ping o HTTP selecciona el perfil de la SIM y un destino accesible desde su APN. La **Observación de celdas** conserva la preferencia de radio actual.
2. Pulsa **Buscar puertos** para consultar el inventario USB. La opción automática requiere un único puerto etiquetado como AT de SIMCom.
3. Pulsa **Preparar vista previa**. El panel valida la configuración con el puerto cerrado. Al editar un campo debes preparar una nueva vista previa.
4. Pulsa **Ejecutar una vez en la placa** para SMS, ping o HTTP, o **Iniciar observación** para el monitor de celdas. El panel reserva la placa, abre y sincroniza el puerto y comprueba fabricante, modelo A7670 y revisión mediante consultas AT. La admisión y el servicio utilizan la misma conexión serie.
5. Consulta el resultado y la secuencia de eventos en el monitor. La aceptación de un SMS por la red requiere una referencia del módem y su confirmación. La recepción en el teléfono se comprueba por separado.

Si falta la placa, el puerto está ocupado o el equipo responde con otra identidad, el monitor muestra el error de conexión y vuelve a espera. Sólo un equipo identificado inicia un ensayo y crea su bitácora. Desde ese punto quedan registrados los fallos de SIM, registro, servicio y desconexión. Cuando vence un plazo o se corta la comunicación después de solicitar tráfico sin confirmación, el resultado puede quedar **Incierto**. El programa espera una nueva orden del operador.

En **Observación de celdas**, el módem informa la tecnología y el operador. Cada lectura actualiza la tabla con su hora. El monitor espera cinco segundos después de completar una lectura antes de empezar la siguiente. **Detener observación** permite cerrar la sesión al terminar la consulta pendiente, que puede durar hasta 30 segundos. El límite habitual para iniciar lecturas es de 15 minutos, y la vista previa indica el límite efectivo. Si el módem rechaza la consulta de vecinas, el controlador bloquea nuevas órdenes en ese canal; la sesión conserva la lectura parcial y termina.

Puedes revisar las últimas 20 lecturas de una observación en el monitor y en el detalle del ensayo. Cada lectura se conserva en el archivo de la sesión. Un guion indica que falta un campo. En LTE, el PLMN junto al TAC identifica el área de seguimiento (TAI), y el ECI identifica una celda dentro del PLMN. Los identificadores y las medidas de radio por sí solos dejan la autenticidad de una estación **no determinada**.

Los perfiles explícitos de datos pueden modificar el APN almacenado en el CID 1. El SMS utiliza la SIM instalada. La vista previa concede un identificador de un solo uso, válido durante 10 minutos. El panel conserva hasta 16 vistas previas y admite un único ensayo o comprobación de placa en curso.

## Historial, límites y pruebas

Después del primer ensayo finalizado como **Correcto**, aparece **Ver historial de ensayos** debajo del indicador de actividad. Abre una página paginada con los resultados guardados, incluidos los fallidos e inciertos. Selecciona un ensayo para ver su detalle. Puedes volver a **Pruebas** mientras el ensayo sigue en marcha.

Cada ensayo iniciado escribe un archivo JSONL en `BK-A7670SA-MASA/bitacoras/panel/` por defecto, incluidas todas las lecturas de una sesión de observación. El directorio base se configura en `BITACORAS` en el archivo de la placa. Spring Boot vuelve a consultar estos archivos al reiniciarse. El número de destino y las credenciales APN se omiten en los registros del controlador y se transmiten al proceso Python por su entrada estándar.

El formulario aplica los límites del controlador para el registro (1–300 s), el prompt SMS (1–60 s), la confirmación SMS (1–120 s), la respuesta del eco (10 000–100 000 ms), la conexión HTTP (20–120 s) y la recepción HTTP (2–120 s). El supervisor aplica un plazo total de 1 200 s por ensayo. Puede ajustarse con `PANEL_TIMEOUT_SECONDS` entre 1 y 3 600 s antes de arrancar Java.

Desde la raíz del repositorio, después de compilar el JAR, ejecuta las comprobaciones con puertos en memoria y un controlador de prueba.

```bash
.venv/Scripts/python.exe -B -m unittest discover -s BK-A7670SA-MASA -v
.venv/Scripts/python.exe -B -m unittest discover -s visual-panel/tests -v
```

[Procedimiento del ensayo y criterios de verificación](../docs/diagramas/guia_testing_brco.md)
