import test from "node:test";
import assert from "node:assert/strict";
import {normalizarOpciones, seleccionarPuerto, redesEnsayo, etiquetasRed} from "../web/formulario.mjs";
import {puertosAtDisponibles} from "../web/numero_sms.mjs";

const inventario = [
  {puerto: "COM9", descripcion: "SIMCom Diagnostics", candidato_at: false},
  {puerto: "COM6", descripcion: "SIMCom AT", candidato_at: true},
  {puerto: "COM10", descripcion: "SIMCom NMEA", candidato_at: false}
];

test("el único candidato se selecciona tanto si defaults llega antes como después del inventario", () => {
  const defaults = {servicio: "sms", red: "actual", puerto: null};
  const ports = puertosAtDisponibles(inventario);
  const defaultsPrimero = seleccionarPuerto(seleccionarPuerto(normalizarOpciones(defaults), [], false), ports, true);
  const puertosPrimero = seleccionarPuerto(normalizarOpciones(defaults), ports, true);
  assert.deepEqual(defaultsPrimero, puertosPrimero);
  assert.deepEqual(puertosPrimero, {servicio: "sms", red: "lte", puerto: "COM6"});
  assert.equal(seleccionarPuerto(null, ports, true), null);
});

test("refrescar el mismo puerto conserva las opciones y no obliga a invalidar la vista previa", () => {
  const options = {servicio: "sms", red: "lte", puerto: "COM6", texto_demo: "Línea 1\nLínea 2"};
  const refreshed = seleccionarPuerto(options, [{...inventario[1], descripcion: "Descripción actualizada"}], true);
  assert.equal(refreshed, options);
  assert.equal(refreshed.texto_demo, "Línea 1\nLínea 2");
});

test("varios candidatos exigen una selección real y retienen una elección que sigue disponible", () => {
  const ports = [inventario[1], {puerto: "COM7", candidato_at: true}];
  const empty = {puerto: null};
  assert.equal(seleccionarPuerto(empty, ports, true), empty);
  assert.equal(seleccionarPuerto({puerto: "COM99"}, ports, true).puerto, null);
  const chosen = {puerto: "COM7"};
  assert.equal(seleccionarPuerto(chosen, ports, true), chosen);
  assert.equal(seleccionarPuerto(chosen, [], true).puerto, null);
  assert.equal(seleccionarPuerto(chosen, [inventario[1]], true).puerto, "COM6");
});

test("salir de celdas conserva 2G o 4G y nunca añade opciones antiguas al selector", () => {
  assert.deepEqual(Object.keys(redesEnsayo), ["gsm", "lte"]);
  for (const red of ["actual", "auto", undefined, "desconocida"]) {
    const cells = normalizarOpciones({servicio: "celdas", red});
    assert.equal(normalizarOpciones({...cells, servicio: "sms"}).red, "lte");
  }
  for (const red of ["gsm", "lte"]) {
    const cells = normalizarOpciones({servicio: "celdas", red});
    assert.equal(normalizarOpciones({...cells, servicio: "ping"}).red, red);
  }
  assert.equal(etiquetasRed.actual, "Configuración anterior");
  assert.equal(etiquetasRed.auto, "Selección automática");
});
