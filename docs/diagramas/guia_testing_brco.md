# Procedimiento funcional del ensayo celular

**OHM · BK-A7670SA-MASA · SIM BRCO · versión 6 · 11 de diciembre de 2026**

El objetivo es probar un servicio desde la placa —aceptación de un SMS, recepción de un eco IP o respuesta HTTP— o consultar la información de celdas que reporta el módem. El procedimiento define las condiciones que deben cumplirse antes de cada acción y la evidencia necesaria para aceptar el resultado. Puede implementarse en Python, C/C++ u otro lenguaje.

La hoja 00 del documento editable contiene un índice con enlaces al flujo principal y a cada subrutina. En GitHub puedes abrir la imagen de cada función desde el índice en Markdown. Para navegar por las hojas en tu equipo, abre el índice HTML en el navegador. [Índice para GitHub](indice.md) · [Índice HTML local](indice.html) · [Documento editable](testing_brco.drawio).

Los comandos, nombres de funciones y parámetros están en la [referencia técnica](referencia_tecnica.md) y la [tabla de configuración](parametros_del_ensayo.md).

La versión 6 sustituye la portada de símbolos por este índice y reduce la altura de los flujos un 28,5 % en conjunto. Acorta los huecos entre etapas conservando el tamaño de letra, los símbolos y todas las conexiones. Las vías paralelas mantienen una separación mínima de 60 px. [Verificación de diagramas y enlaces](../../evidence/diagram-validation-v6.json).

## Flujo principal

**Esperar orden → reservar el banco → comprobar placa y realizar un ensayo → mostrar resultado o error de conexión → volver a esperar.**

La hoja 01 describe el panel local, que permanece activo entre ensayos. El conector B vuelve al estado de espera, sin volver a ejecutar la orden anterior. La edición de parámetros y la vista previa no producen tráfico celular. El banco admite un ensayo a la vez, con los parámetros de la vista previa confirmada; una petición inválida u otra ejecución activa impiden iniciarlo. La ejecución requiere abrir e identificar la placa real. Sin admisión se muestra el error y no se crea bitácora ni entrada de historial. Los fallos posteriores a la admisión sí pertenecen a un ensayo y se conservan.

La hoja 14 conserva la ejecución individual: **definir ensayo → preparar equipo → observar celdas continuamente o seleccionar tecnología y probar mensajería/datos → finalizar ensayo → RETORNAR**. La observación conserva la selección de red actual. Su hoja 16 repite fotografías de la hoja 15, dentro de una única sesión, hasta detener, vencer el plazo o encontrar un fallo. El cierre del puerto concluye esa sesión física y devuelve el control al panel. El comando de terminal `ensayo.py` sigue ejecutando una sola prueba SMS/IP y termina al devolver ese resultado; el monitor de celdas se incorpora mediante el panel.

El botón **Ver historial de ensayos** aparece debajo del indicador de actividad cuando existe un ensayo finalizado con éxito. Abre una página distinta y paginada con los ensayos guardados, incluidos fallidos. La consulta del historial no controla el proceso de ensayo. Al volver a Pruebas se obtiene del backend la sesión todavía activa o su resultado final; no se reenvía la orden de ejecución.

Las herramientas de vista previa y consulta de radio son auxiliares. No se intercalan en el flujo del ensayo físico ni se consideran una demostración de transmisión.

## Cómo leer el diagrama

Un rectángulo describe una acción del sistema. Un rombo plantea una condición que cambia el curso del ensayo. Un rectángulo con doble barra llama a una subrutina desarrollada en su propia hoja; la referencia entre corchetes señala esa hoja.

Cada hoja de subrutina comienza con un terminador que contiene su nombre exacto y tiene **un solo bloque RETORNAR**. Las ramas conservan previamente su resultado —éxito, fallo o un estado específico como SMS incierto— y confluyen antes de entrar por arriba al terminador común. Retornar devuelve el control al procedimiento que llamó a la subrutina. El flujo principal del panel vuelve a esperar mientras el servicio local siga encendido.

Los nombres describen responsabilidades: «Obtener servicio celular», «Comprobar conexión de datos», «Transmitir una muestra SMS». No son instrucciones de Python ni nombres arbitrarios de variables.

Las cajas rojas son acciones: guardan o conservan la causa, la etapa y el estado de fallo en el resultado del procedimiento. Tienen una flecha de salida hacia **RETORNAR** o hacia los pasos de limpieza que deben precederlo. Una caja roja nunca representa por sí sola la salida de una subrutina. Conservar el resultado no implica escribirlo inmediatamente en un archivo; la finalización conserva la evidencia disponible.

Las acciones de guardar información, cancelar una entrada de mensaje, restaurar ajustes o cerrar un cliente se representan antes del terminador. El bloque **RETORNAR** contiene únicamente el estado o resultado entregado. El llamador no inicia el paso dependiente si la subrutina falló. En el principal, un fallo de preparación conduce a finalización. Las pruebas SMS y datos entregan también su resultado negativo al principal para que se conserve la evidencia y se cierre.

El recorrido visible desciende. Todas las flechas hacia un bloque entran por su centro superior. Las ramas se reúnen en puntos explícitos fuera de los bloques; después de la unión existe un único tramo de entrada. No se superponen líneas para representar una confluencia.

Los círculos con la misma letra conectan dos lugares de una misma hoja. En la hoja 07, llegar al círculo R continúa en su pareja superior para observar otra vez el servicio. Se conserva el plazo establecido al entrar: no se reinicia la espera ni se invoca otra subrutina. Un círculo de continuidad no devuelve el control al llamador; eso corresponde al bloque **RETORNAR**. Los ID, por ejemplo C05 o T09, permiten registrar observaciones sobre una condición precisa.

La versión 5 unifica los retornos e incorpora el ciclo del panel local. Los fallos al leer el formato SMS previo y al iniciar HTTP tienen caminos propios y conservan su estado antes de reunirse con el retorno común. El generador exige exactamente una entrada y un retorno por subrutina; comprueba además entradas superiores, segmentos descendentes, uniones, ausencia de cruces, ajuste de texto y caminos hacia el retorno. El resultado queda en [validacion_trazado.json](validacion_trazado.json).

## Responsabilidad de cada subrutina

| Hoja | Procedimiento | Entrada y condición de inicio | Resultado de salida |
|---|---|---|---|
| 02 | Definir ensayo | Preferencias del operador | Servicio, tecnología, destino, muestra y plazos coherentes; o parámetros por corregir |
| 03 | Preparar equipo | Placa conectada y ensayo definido | Canal estable y módulo compatible; apertura de bitácora tras admisión. SMS/IP requieren además radio y SIM disponibles |
| 04 | Seleccionar tecnología | Equipo preparado y política de radio | Preferencia verificada, con valor anterior conservado; o selección incompatible |
| 05 | Probar mensajería | Destinatario y muestra definidos | Resultado de un SMS y estado de restitución del formato |
| 06 | Probar datos móviles | Perfil, destino y criterio de éxito | Respuesta verificada y conexión final compatible; o fallo con evidencia parcial |
| 07 | Obtener servicio celular | Servicio requerido y tiempo máximo de registro | Tecnología observada con registro válido; o rechazo, vencimiento o fallo de comunicación |
| 08 | Transmitir una muestra SMS | Servicio SMS disponible | No solicitado, rechazado, aceptado o incierto |
| 09 | Preparar perfil de datos | Perfil solicitado y perfil existente | APN y autenticación comprobados; o fallo de configuración |
| 10 | Comprobar conexión de datos | Tecnología registrada y permiso de activación | Servicio de paquetes adjunto, contexto activo e IPv4 utilizable; o conexión incompleta |
| 11 | Comprobar eco IP | Conexión disponible, destino y tamaño | Un eco confirmado y su tiempo de ida y vuelta; o eco no confirmado |
| 12 | Comprobar respuesta HTTP | Conexión disponible, URL y plazos | Estado, longitud y duración observados; o fallo del cliente |
| 13 | Finalizar ensayo | Resultado conocido y ajustes modificados | Canal cerrado, resultado y pendientes registrados |
| 14 | Realizar un ensayo | Solicitud física con parámetros definidos | Resultado de la prueba y evidencia disponible; control devuelto al panel |
| 15 | Observar celdas actuales | Placa admitida y selección de red conservada | Celda actual, vecinas reportadas o ausencia de información; sin clasificación de autenticidad |
| 16 | Observar celdas continuamente | Misma sesión admitida, plazo y solicitud de parada | Fotografías fechadas, últimas celdas y motivo de finalización; retorno único |

## Reglas que gobiernan la secuencia

**Preparación.** No se inicia una transmisión hasta identificar el módulo, comprobar la SIM y preparar la radio. La comunicación debe quedar sincronizada antes de enviar órdenes. Una selección exclusiva debe estar admitida por el módulo y confirmarse después de solicitarla.

**Registro.** «Modo automático» permite elegir tecnología; no permite omitir la validación del servicio. Antes de continuar deben concordar la tecnología observada, su condición en servicio, el operador y el registro que corresponde a esa tecnología. Una lectura de registro LTE no autoriza un envío cuando la radio observada sigue en GSM.

**Esperas acotadas.** Mientras el registro está pendiente se espera hasta cinco segundos y se vuelve a observar, dentro de la ventana total. Un rechazo relevante termina la espera. Una respuesta de comunicación vencida no autoriza saltar al siguiente paso.

**Separación entre mensajería y datos.** El SMS no requiere preparar APN ni una dirección IP. Las pruebas IP sí requieren perfil del operador, registro de paquetes, contexto activo e IPv4 utilizable. GPRS/EDGE corresponde a la prueba de datos sobre GSM; no es un tipo de contenido SMS.

**Cantidad definida antes de transmitir.** El panel permite entre uno y cinco SMS con el mismo contenido. Cada llamada al flujo de mensajería transmite un único SMS. Tras su aceptación se esperan 2 s antes de la siguiente llamada. Un fallo o una confirmación incierta detiene la tanda. El historial conserva aceptados y solicitados. Para ping y HTTP se solicita un eco o una petición. No hay reenvíos automáticos para ocultar un fallo.

**Resultados distintos.** SMS aceptado no significa recibido por el teléfono. Un paquete pudo circular aunque la comprobación posterior de conexión falle. Estas situaciones no deben convertirse en un «éxito» o «no enviado» genérico.

**Finalización.** La limpieza se ejecuta también ante fallo. Los ajustes temporales se intentan restituir sólo con comunicación sincronizada. Una restauración pendiente no borra la aceptación ya confirmada de un SMS ni autoriza un reenvío.

## Detalle funcional de la prueba SMS

Se conserva el formato anterior, se prepara una muestra compatible y se confirma que el módulo aplicó ese formato. Se obtiene servicio celular de mensajería y se inicia la entrada de un único mensaje.

Antes de solicitar el envío, si no se habilita la entrada o no se transfiere la muestra completa, se intenta cancelar la entrada pendiente. El resultado es «envío no solicitado».

Después de intentar solicitar el envío hay tres resultados:

- **Aceptado:** se recibieron una referencia válida y la confirmación final.
- **Rechazado:** el módulo indicó un rechazo terminal explícito.
- **Incierto:** venció el plazo, se cortó la comunicación o la respuesta resultó incompleta o incoherente. El SMS pudo transmitirse; no se vuelve a solicitar.

Finalmente se intenta restituir el formato previo. La preferencia de radio se restituye al finalizar el ensayo.

La generación se comprueba antes del envío. Esta versión no demuestra que el transporte del SMS permanezca en esa generación durante toda la operación ni consulta automáticamente su entrega. Esas garantías requerirían observaciones adicionales.

## Detalle funcional de la prueba de datos

Se prepara el perfil del operador. Si cambia APN o tipo de conexión, se suspende la radio, se aplica el perfil y se espera la recuperación de radio y SIM. La autenticación se actualiza con radio activa y el perfil se verifica. Un fallo puede dejar la radio deshabilitada: se informa y se detiene.

Se obtiene registro de paquetes y se comprueba la conexión. Sólo se permite activación manual cuando el ensayo eligió GSM exclusivo y esa selección está confirmada. En LTE, en automático o al conservar la selección no se fuerza esa activación.

Se ejecuta una alternativa: un eco IP o una lectura HTTP. Después se observa nuevamente la red una sola vez y se exige la misma tecnología registrada. Esa comprobación posterior no vuelve al bucle inicial de búsqueda. También se verifica que la conexión continúe disponible.

El eco exige respuesta del destino, tamaño solicitado y ausencia de pérdida. HTTP exige el estado previsto y, si es 204, longitud cero. La duración de HTTP no equivale al tiempo de ida y vuelta de un eco.

La comprobación final no exige mantener la misma dirección IP. Si existen varios contextos activos, las órdenes usadas no identifican cuál transportó el tráfico; la evidencia conserva esa limitación.

## Esperas y eventos

Cada fotografía de celdas consulta primero el estado de radio y después el operador actual. En LTE solicita también las vecinas que pueda informar el firmware. Cada orden tiene un plazo finito y no se reintenta si falla. El monitor solicita una nueva fotografía después de una pausa interrumpible de hasta cinco segundos. `NO SERVICE` produce una lista vacía explícita. Un rechazo terminal de la consulta de vecinas conserva la celda actual y un aviso, y concluye la sesión; una desconexión o un plazo AT vencido produce fallo del ensayo. Las lecturas no constituyen un barrido exhaustivo ni demuestran disponibilidad comercial de todas las redes. [Campos y límites de la observación](../observacion-celdas.md).

| Concepto | Representación y comportamiento |
|---|---|
| Pausa real | «Esperar hasta 5 s», acortada por el tiempo restante; o «revisar cada 20 ms» durante sincronización |
| Espera de respuesta | «Esperar confirmación hasta 10 s»; termina antes si llega la respuesta |
| Límite de escritura | La escritura serie tiene un timeout de 2 s; no es una pausa fija de 2 s |
| Aviso espontáneo del módem | Se procesa durante la lectura; puede actualizar el estado o detener la operación |
| Pérdida de comunicación | Detener operaciones dependientes; conservar incertidumbre si el envío pudo empezar |

El controlador del módem no dispone de ISR de Python ni de un lector permanente en paralelo. Los avisos pueden acumularse durante una pausa. El servicio Java atiende la interfaz mientras el proceso de ensayo trabaja; esto no convierte los avisos AT en interrupciones de hardware. La implementación puede cambiar en un ESP32, pero debe conservar las reglas de sincronización, plazo y resultado incierto.

## Qué se corrigió al revisar la lógica

La revisión del procedimiento mostró falsos positivos en la comprobación previa al SMS. Se corrigió el programa para exigir coherencia también en selección automática o conservada, usar el registro de la tecnología observada e interpretar separadamente los estados de registro GSM y LTE.

Se añadieron regresiones con radio fuera de servicio, operador ausente, tipo de acceso contradictorio, registro de otra tecnología y estados que no autorizan SMS. También se prueba la transición observada de GSM a LTE: el programa espera el servicio correcto antes de solicitar un único envío.

La política exacta y su fundamento técnico están en la referencia adjunta. Son cambios locales sobre la revisión base 23231dc; no se presentan como si pertenecieran al commit anterior.

## Pendientes conocidos y alcance de la evidencia

El APN y la autenticación pueden quedar guardados. El programa no desactiva automáticamente el contexto al terminar; su continuidad depende de la sesión de red. Los intentos de restitución abarcan formato SMS y preferencia de radio. Un fallo al guardar evidencia puede impedir registrar un resultado aunque ya hubiera transmisión.

La validación de parámetros sigue comprobando también campos de servicios inactivos. No se cambió esa política como parte de la corrección de registro.

No se afirma que la lógica sea infalible ni que esta documentación sustituya una nueva prueba física. Los cambios se verifican con puertos simulados; en esta revisión no se abrió el módem ni se envió tráfico.

El XML y las vistas locales se generan desde el mismo modelo y se comprueban estructuralmente. No se ha importado esta versión en una instalación real de draw.io. Las huellas actuales de las fuentes están en fuentes_documentadas.json.

Para regenerar la documentación se ejecuta generar_diagramas.py con Pillow instalado, que dimensiona las cajas según el texto. La opción --preview exporta los PNG y la galería de hojas independientes. Editar el XML directamente también es válido, pero regenerarlo sobrescribe esas ediciones.
