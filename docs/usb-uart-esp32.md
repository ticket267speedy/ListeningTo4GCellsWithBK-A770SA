# Velocidad del puerto USB y futura conexión UART

El panel utiliza un selector discreto de **9600, 19200, 38400, 57600, 115200, 230400, 460800 y 921600 baud**. Es un perfil práctico de pruebas, no la afirmación de que el hardware sólo admite esos valores. **115200 baud, 8N1** es el punto de partida. La validación del puente rechaza otros valores antes de abrir la placa.

## Fundamento de la selección

El [manual de AND para BK-A7670SA-MASA](https://www.and-global.com/static/upload/file/20250609/1749462636708107.pdf#page=6) indica 115200 por defecto para UART y lo utiliza también en su procedimiento del puerto AT USB.

El [manual AT SIMCom A76XX V1.09, apartado 10.2.3](https://files.waveshare.com/wiki/A7670E-Cat-1-GNSS-HAT/A76XX_Series_AT_Command_Manual_V1.09.pdf#page=258) documenta una lista más amplia para UART. Los ocho valores del selector pertenecen a ella. `AT+IPR=?` consulta lo que admite el firmware instalado; `AT+IPR?` consulta su ajuste. Esa consulta física está pendiente en esta revisión. El panel no envía órdenes que modifiquen la velocidad del módulo, temporal o permanentemente.

El [ESP32-WROOM-32, apartado 4.2.3](https://documentation.espressif.com/esp32-wroom-32_datasheet_en.pdf#page=17), tiene UART con velocidad programable hasta 5 MBaud. No se limita a una lista de 9600/115200. El selector usa velocidades habituales dentro de su capacidad nominal; la precisión del reloj y la estabilidad del montaje se deben validar en el enlace final. La [documentación de ESP-IDF](https://docs.espressif.com/projects/esp-idf/en/stable/esp32/api-reference/peripherals/uart.html#set-communication-parameters) muestra la configuración de 115200 con ocho bits, sin paridad y un bit de parada.

## Qué demuestra el ensayo actual

| Conexión | Qué hace el ajuste de la web | Qué falta verificar |
| --- | --- | --- |
| PC → USB nativo de la placa → puerto AT | Abre el puerto COM con el valor elegido. No ejecuta IPR/IPREX. | El resultado USB no mide ni valida la señal eléctrica UART. |
| ESP32 → TX/RX de la placa | Requiere configurar ambos extremos con el mismo baudrate y formato. | Comunicación física, alimentación, niveles, cableado, pérdidas y tiempos en la UART real. |

El ensayo USB permite depurar las secuencias AT, plazos y resultados que luego conservará el programa del ESP32. Antes de validar otro baudrate UART deben comprobarse sus capacidades, acordar la misma velocidad en ambos extremos y repetir las pruebas sobre TX/RX. Cambiar únicamente el desplegable de la web no configura esa futura UART.

## Diagnóstico desde el panel

**Buscar puertos** pide el inventario al backend y actualiza el selector. No requiere una terminal. La arquitectura actual es **React → API Spring Boot → proceso Python → puerto AT**. Java entrega parámetros estructurados por entrada estándar y recibe eventos; no ejecuta comandos de shell proporcionados por la web.

Una consola AT podría añadirse como otra operación del banco: misma admisión de placa, exclusión mutua con ensayos, una orden pendiente, plazo finito y respuesta visible. Tendría que manejar también órdenes con respuesta diferida, prompt y efectos persistentes. Esa consola no forma parte de esta versión. No sería una terminal de Windows conectada al navegador.
