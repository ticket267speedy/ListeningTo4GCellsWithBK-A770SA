import assert from "node:assert/strict";
import test from "node:test";
import {agruparEventos, describirComando, etiquetaRespuesta, observacion} from "../web/eventos.mjs";

// Al volcar la admisión, distintos comandos pueden llevar la misma hora.
function evento(event, detail) {
  return {event, detail, time: "2026-11-01T09:20:30.000-05:00"};
}

function originales(etapas) {
  return etapas.flatMap(etapa => etapa.filas.flatMap(fila =>
    [...(fila.evento ? [fila.evento] : []), ...(fila.respuestas ?? [])]));
}

test("las esperas y la SIM conservan su etapa sin perder eventos", () => {
  const entradas = [evento("TX","AT+CPIN?"),evento("RX","+CPIN: READY"),evento("RX","OK"),
    evento("SIM","La SIM está lista."),evento("TX","AT+CGATT?"),evento("RX","+CGATT: 0"),
    evento("RX","OK"),evento("ESPERA","Esperando conexión de paquetes.")];
  const etapas = agruparEventos(entradas,"http");
  assert.equal(etapas.length,2);
  assert.equal(etapas[0].titulo,"SIM y configuración de radio");
  assert.equal(etapas[1].titulo,"Perfil y conexión de datos");
  assert.equal(etapas[1].filas.at(-1).titulo,"Espera de preparación");
  assert.deepEqual(originales(etapas),entradas);
});

test("un rechazo transitorio se explica sólo si la bitácora lo confirmó", () => {
  assert.equal(etiquetaRespuesta("+CME ERROR: SIM busy", true), "Estado transitorio del módem");
  assert.equal(etiquetaRespuesta("+CME ERROR: SIM busy"), "Error del módem");
});

test("cada consulta de identidad explica su propósito y conserva las líneas reconocidas en orden", () => {
  const identidad = [
    ["AT", "responde", "OK"],
    ["AT+CGMI", "fabricante", "SIMCOM", "OK"],
    ["AT+CGMM", "modelo", "A7670SA", "OK"],
    ["AT+CGMR", "firmware", "Revision: 123", "OK"]
  ];
  const entradas = identidad.flatMap(([comando,,...rx]) => [evento("TX",comando), ...rx.map(r => evento("RX",r))]);
  const etapas = agruparEventos(entradas,"celdas");
  assert.equal(etapas.length,1);
  assert.deepEqual(originales(etapas),entradas);
  for (const [i, fila] of etapas[0].filas.entries()) {
    assert.ok(fila.significado.includes(identidad[i][1]));
    assert.deepEqual(fila.respuestas.map(r => r.detail),identidad[i].slice(2));
  }
});

test("separa un aviso espontáneo y asocia la respuesta posterior a la misma orden", () => {
  const entradas = [evento("TX","AT+CGMI"),evento("RX","SIMCOM"),evento("URC","+CREG: 1"),evento("RX","OK")];
  const etapas = agruparEventos(entradas,"sms");
  const [orden,aviso,continuacion] = etapas[0].filas;
  assert.deepEqual(originales(etapas),entradas);
  assert.equal(aviso.tipo,"aviso");
  assert.equal(aviso.comando,undefined);
  assert.equal(continuacion.comando,orden);
  assert.deepEqual(orden.respuestas.map(r => r.detail),["SIMCOM"]);
});

test("mantiene el prompt, el envío y la referencia del SMS sin deducir su entrega", () => {
  const entradas = [
    evento("TX",'AT+CMGS="[destino omitido]"'), evento("RX",">"), evento("ENVIO_SMS","Un Ctrl-Z"),
    evento("RX","+CMGS: 7"), evento("RX","OK"), evento("SMS_ACEPTADO","La red aceptó el SMS.")
  ];
  const etapas = agruparEventos(entradas,"sms");
  const [orden,envio,continuacion,aceptacion] = etapas[0].filas;
  assert.deepEqual(originales(etapas),entradas);
  assert.equal(envio.tipo,"hito");
  assert.equal(continuacion.comando,orden);
  assert.equal(etiquetaRespuesta(continuacion.respuestas[0].detail),"Referencia del SMS");
  assert.match(aceptacion.titulo,/aceptado por la red/);
});

test("conserva el informe diferido antes o después del OK en HTTP y ping", () => {
  for (const [servicio,comando,informe] of [
    ["http","AT+HTTPACTION=0","+HTTPACTION: 0,204,0"],
    ["ping",'AT+CPING="1.1.1.1",1,1,32,1000,10000,64',"+CPING: 3,1,1,0,0,123,123,123"]
  ]) {
    for (const respuestas of [["OK",informe],[informe,"OK"]]) {
      const entradas = [evento("TX",comando), ...respuestas.map(r => evento("RX",r))];
      const etapas = agruparEventos(entradas,servicio);
      assert.equal(etapas[0].filas.length,1);
      assert.deepEqual(originales(etapas),entradas);
      assert.deepEqual(etapas[0].filas[0].respuestas.map(r => r.detail),respuestas);
      assert.match(etiquetaRespuesta(informe),/HTTP|ping/);
    }
  }
});

test("distingue consultas, configuración y capacidades del módem", () => {
  assert.match(describirComando("AT+CNMP?","sms").significado,/Lee/);
  assert.match(describirComando("AT+CNMP=?","sms").significado,/admite/);
  assert.match(describirComando("AT+CNMP=2","sms").significado,/Establece/);
  assert.match(describirComando("AT+CGPADDR=1","http").significado,/Lee la dirección/);
});

test("cada fotografía conserva sus propios comandos incluso con lecturas idénticas", () => {
  const lectura = [evento("TX","AT+CPSI?"),evento("RX","+CPSI: NO SERVICE"),evento("RX","OK"),evento("CELDAS","Sin servicio")];
  const entradas = [...lectura,...lectura,evento("CIERRE","Fin")];
  const etapas = agruparEventos(entradas,"celdas");
  assert.deepEqual(originales(etapas),entradas);
  assert.equal(etapas[0].titulo,observacion);
  assert.notEqual(describirComando("AT+CPSI?","sms").etapa,observacion);
  assert.equal(etapas[0].filas.filter(fila => fila.tipo === "comando").length,2);
  assert.equal(etapas[0].filas.filter(fila => fila.evento?.event === "CELDAS").length,2);
});

test("conserva un RX huérfano, una orden desconocida y un evento nuevo sin inventar su función", () => {
  const entradas = [evento("RX","OK"),evento("TX","AT+NUEVO?"),evento("URC","RDY"),evento("NUEVO","detalle")];
  const etapas = agruparEventos(entradas,"celdas");
  assert.deepEqual(originales(etapas),entradas);
  const [huerfana,desconocido,,otro] = etapas[0].filas;
  assert.equal(huerfana.comando,null);
  assert.match(desconocido.significado,/sin descripción/);
  assert.equal(otro.titulo,"NUEVO");
  assert.match(describirComando("CGMI","sms").significado,/sin descripción/);
  assert.match(describirComando("AT+HTTPACTION=1","http").significado,/sin descripción/);
});
