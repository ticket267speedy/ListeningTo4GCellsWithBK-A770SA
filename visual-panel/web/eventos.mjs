const admision = "Conexión e identificación";
const radio = "SIM y configuración de radio";
const registro = "Registro y estado de la red";
const datos = "Perfil y conexión de datos";
const sms = "Mensajería SMS";
const ping = "Ping ICMP";
const http = "Petición HTTP";
const cierre = "Cierre y resultado";
const otros = "Otros eventos";
export const observacion = "Observación de celdas";

// El sufijo distingue la consulta (?), las opciones admitidas (=?) y el ajuste (=).
const comandos = new Map(Object.entries({
  "AT": [admision, "Comprueba que el módem responde en este puerto."],
  "CGMI": [admision, "Consulta el fabricante del módem."],
  "CGMM": [admision, "Consulta el modelo del módem."],
  "CGMR": [admision, "Consulta la revisión del firmware."],
  "CPIN?": [radio, "Consulta si la SIM está lista o si solicita un código."],
  "CFUN?": [radio, "Lee el modo de funcionamiento de la radio."],
  "CFUN=": [radio, "Cambia el modo de funcionamiento de la radio."],
  "CNMP?": [radio, "Lee la preferencia de tecnología móvil guardada en el módem."],
  "CNMP=?": [radio, "Consulta qué preferencias de tecnología admite el firmware."],
  "CNMP=": [radio, "Establece la preferencia de tecnología móvil."],
  "CNBP?": [radio, "Consulta las bandas habilitadas en el módem."],
  "CSQ": [registro, "Consulta la intensidad de señal y el indicador de errores."],
  "CPSI?": [registro, "Consulta la tecnología, el estado de servicio y la celda actual."],
  "COPS?": [registro, "Consulta el operador y la tecnología que reporta el módem."],
  "CNETCI?": [observacion, "Lee la última información de celdas que conserva el módem."],
  "CREG?": [registro, "Consulta el registro en la red de servicios de circuito."],
  "CGREG?": [registro, "Consulta el registro en la red de datos GPRS."],
  "CEREG?": [registro, "Consulta el registro en la red de datos LTE."],
  "CEER": [registro, "Lee el informe de fallo extendido que conserva el módem."],
  "CGDCONT?": [datos, "Lee los contextos de datos, incluido su APN."],
  "CGDCONT=": [datos, "Configura el tipo de conexión y el APN del contexto indicado."],
  "CGAUTH?": [datos, "Consulta la autenticación de los contextos de datos."],
  "CGAUTH=?": [datos, "Consulta qué modos de autenticación admite el módem."],
  "CGAUTH=": [datos, "Configura la autenticación del contexto de datos."],
  "CGACT?": [datos, "Consulta qué contextos de datos están activos."],
  "CGACT=": [datos, "Cambia el estado de activación del contexto de datos."],
  "CGATT?": [datos, "Comprueba si el módem está unido al servicio de datos por paquetes."],
  "CGPADDR=": [datos, "Lee la dirección IP del contexto indicado."],
  "CMGF?": [sms, "Comprueba si los SMS usan el formato de texto o PDU."],
  "CMGF=": [sms, "Establece el formato de los SMS."],
  "CSCS?": [sms, "Consulta el alfabeto de la interfaz de texto."],
  "CSCS=": [sms, "Establece el alfabeto de la interfaz de texto."],
  "CSMP?": [sms, "Consulta los parámetros de los mensajes de texto."],
  "CSMP=": [sms, "Establece los parámetros de los mensajes de texto."],
  "CMGS=": [sms, "Solicita la entrada del mensaje para enviarlo al destino indicado."],
  "CPING=": [ping, "Solicita un eco ICMP y espera el informe del módem."],
  "HTTPINIT": [http, "Inicia el cliente HTTP del módem."],
  "HTTPPARA=": [http, "Configura un parámetro del cliente HTTP."],
  "HTTPACTION=0": [http, "Solicita un GET y espera el estado HTTP y el tamaño de la respuesta."],
  "HTTPTERM": [http, "Cierra el cliente HTTP del módem."]
}));

const hitos = new Map(Object.entries({
  APERTURA: [admision, "Puerto abierto y placa identificada"],
  SIM: [radio, "Estado de la SIM confirmado"],
  PREFERENCIA: [radio, "Preferencia de tecnología"],
  RADIO_RESTAURADA: [radio, "Preferencia de radio restaurada"],
  RADIO: [registro, "Estado de la radio"],
  REGISTRO: [registro, "Estado del registro celular"],
  PERFIL: [datos, "Perfil de datos leído"],
  CONFIG: [datos, "Configuración del perfil"],
  DATOS: [datos, "Resultado de la prueba de datos"],
  CELDAS: [observacion, "Lectura guardada"],
  ENVIO_SMS: [sms, "Solicitud de envío del mensaje"],
  CANCELACION: [sms, "Cancelación de la entrada del mensaje"],
  SMS_ACEPTADO: [sms, "Mensaje aceptado por la red"],
  SMS_PROGRESO: [sms, "Avance de la tanda"],
  SMS_PARTE_PROGRESO: [sms, "Envío de una parte del mensaje"],
  SMS_PARTE_ACEPTADA: [sms, "Parte del mensaje aceptada por la red"],
  PING: [ping, "Resultado del eco ICMP"],
  HTTP: [http, "Resultado del GET"],
  RESTAURACION_PENDIENTE: [cierre, "Ajustes pendientes de restauración"],
  CIERRE: [cierre, "Cierre del puerto"],
  RESULTADO: [cierre, "Resultado del ensayo"]
}));

export function describirComando(literal, servicio) {
  const comando = literal.trim().toUpperCase();
  const forma = /^AT\+([A-Z0-9]+)(=\?$|\?$|=|$)/.exec(comando);
  let clave = forma ? forma[1] + forma[2] : (comando === "AT" ? "AT" : null);
  if (comando === "AT+HTTPACTION=0") clave = "HTTPACTION=0";
  const [etapa, significado] = comandos.get(clave) ?? [otros, "Comando sin descripción en el panel."];
  const esLectura = servicio === "celdas" && (clave === "CPSI?" || clave === "COPS?");
  return {etapa: esLectura ? observacion : etapa, significado};
}

export function etiquetaRespuesta(detalle, transitorio = false) {
  if (transitorio) return "Estado transitorio del módem";
  if (detalle === "OK") return "Confirmación del comando";
  if (detalle === ">") return "Listo para introducir el mensaje";
  if (detalle.startsWith("+CMGS:")) return "Referencia del SMS";
  if (detalle.startsWith("+HTTPACTION:")) return "Resultado de la petición HTTP";
  if (detalle.startsWith("+CPING:")) return "Informe de ping";
  if (/^(?:ERROR$|NO CARRIER$|NO ANSWER$|BUSY$|ABORTED$|\+(?:CME|CMS) ERROR:)/.test(detalle)) return "Error del módem";
  return "Respuesta del módem";
}

// Conserva el orden del archivo incluso cuando la identificación se vuelca con horas iguales.
export function agruparEventos(eventos, servicio) {
  const etapas = [];
  let comando = null;
  function anadir(etapa, fila) {
    if (etapas.at(-1)?.titulo !== etapa) etapas.push({titulo: etapa, filas: []});
    etapas.at(-1).filas.push(fila);
  }
  for (const evento of eventos) {
    if (evento.event === "TX") {
      const {etapa, significado} = describirComando(evento.detail, servicio);
      comando = {tipo: "comando", etapa, evento, significado, respuestas: []};
      anadir(etapa, comando);
    } else if (evento.event === "RX") {
      const ultima = etapas.at(-1)?.filas.at(-1);
      if (comando && (ultima === comando || (ultima?.tipo === "continuacion" && ultima.comando === comando))) {
        ultima.respuestas.push(evento);
      } else {
        anadir(comando?.etapa ?? otros, {tipo: "continuacion", comando, respuestas: [evento]});
      }
    } else if (evento.event === "URC") {
      anadir(etapas.at(-1)?.titulo ?? otros, {tipo: "aviso", evento, titulo: "Aviso espontáneo del módem (URC)"});
    } else if (evento.event === "ESPERA") {
      anadir(etapas.at(-1)?.titulo ?? radio, {tipo: "hito", evento, titulo: "Espera de preparación"});
      comando = null;
    } else {
      const [etapa, titulo] = hitos.get(evento.event) ?? [otros, evento.event];
      anadir(etapa, {tipo: "hito", evento, titulo});
      // Ctrl-Z forma parte de CMGS. Su referencia y su OK pueden llegar después.
      if (evento.event !== "ENVIO_SMS") comando = null;
    }
  }
  return etapas;
}
