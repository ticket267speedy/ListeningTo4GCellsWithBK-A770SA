import test from "node:test";
import assert from "node:assert/strict";
import {separarNumeroSms, componerNumeroSms, validarNumeroSms, erroresEdicionSms, prepararPegadoSms, puertosAtDisponibles} from "../web/numero_sms.mjs";

test("Perú móvil forma +51 y nueve dígitos sin código de ciudad", () => {
  const local = separarNumeroSms("987 654 321");
  assert.deepEqual(local, {pais: "PE", area: "", numero: "987654321"});
  assert.equal(validarNumeroSms(local).e164, "+51987654321");
  assert.equal(validarNumeroSms(local).valido, true);
  assert.equal(validarNumeroSms({...local, numero: "1987654321"}).valido, false);
});

test("el pegado internacional separa país, área y número sin duplicar prefijos", () => {
  for (const [texto, pais, area, numero, e164] of [
    ["+51 987 654 321", "PE", "", "987654321", "+51987654321"],
    ["+55 (11) 98765-4321", "BR", "11", "987654321", "+5511987654321"],
    ["+1 (202) 555-0147", "US", "202", "5550147", "+12025550147"]
  ]) {
    const campos = separarNumeroSms(texto);
    assert.deepEqual(campos, {pais, area, numero});
    assert.equal(componerNumeroSms(campos), e164);
    assert.equal(validarNumeroSms(campos).valido, true);
  }
});

test("Brasil valida DDD y celular por separado y limpia los separadores visuales", () => {
  for (const numero of ["98765-4321", "88765 4321", "787654321"]) {
    assert.equal(validarNumeroSms({pais: "BR", area: "(11)", numero}).valido, true);
  }
  assert.equal(componerNumeroSms({pais: "BR", area: "(11)", numero: "98765-4321"}), "+5511987654321");
  for (const area of ["", "011", "20", "1x"])
    assert.ok(validarNumeroSms({pais: "BR", area, numero: "987654321"}).errores.area);
  for (const numero of ["11987654321", "98765432", "087654321"])
    assert.ok(validarNumeroSms({pais: "BR", area: "11", numero}).errores.numero);
});

test("EE. UU. exige área y número local válidos sin aceptar el número completo en una sola parte", () => {
  assert.equal(validarNumeroSms({pais: "US", area: "(202)", numero: "555-0147"}).valido, true);
  assert.equal(componerNumeroSms({pais: "US", area: "(202)", numero: "555-0147"}), "+12025550147");
  for (const area of ["", "102", "2020"])
    assert.ok(validarNumeroSms({pais: "US", area, numero: "5550147"}).errores.area);
  for (const numero of ["1550147", "2025550147", "555014"])
    assert.ok(validarNumeroSms({pais: "US", area: "202", numero}).errores.numero);
});

test("un país no admitido conserva el número y nunca se transforma en un destino autorizado", () => {
  const campos = separarNumeroSms("+34 612 345 678");
  assert.deepEqual(campos, {pais: "", area: "", numero: "+34612345678"});
  assert.equal(validarNumeroSms(campos).e164, "+34612345678");
  assert.equal(validarNumeroSms(campos).valido, false);
  assert.ok(validarNumeroSms(campos).errores.pais);
});

test("no se eliminan letras, prefijos duplicados ni extensiones para fabricar un destino válido", () => {
  for (const numero of ["987x654321", "+51987654321", "987654321 ext 2", "51987654321"]) {
    const campos = {pais: "PE", numero};
    assert.equal(validarNumeroSms(campos).valido, false);
  }
  assert.equal(separarNumeroSms("+51 987x654321").numero, "987x654321");
});

test("durante la edición un prefijo válido incompleto no recibe un error prematuro", () => {
  for (const campos of [
    {pais: "PE", numero: ""}, {pais: "PE", numero: "9"}, {pais: "PE", numero: "987"},
    {pais: "BR", area: "", numero: ""}, {pais: "BR", area: "1", numero: "7"},
    {pais: "US", area: "2", numero: "5"}, {pais: "US", area: "20", numero: "555"}
  ]) {
    assert.deepEqual(erroresEdicionSms(campos), {});
    assert.equal(validarNumeroSms(campos).valido, false);
  }
});

test("los prefijos imposibles se señalan desde el primer dígito sin corregir el número del usuario", () => {
  const peru = {pais: "PE", numero: "2"};
  assert.equal(erroresEdicionSms(peru).numero, "El celular peruano empieza por 9.");
  assert.equal(peru.numero, "2");
  assert.equal(erroresEdicionSms({pais: "BR", area: "0", numero: "0"}).numero, "Empieza con 7, 8 o 9.");
  assert.equal(erroresEdicionSms({pais: "BR", area: "20", numero: "9"}).area, "DDD sin ceros.");
  assert.equal(erroresEdicionSms({pais: "BR", area: "11", numero: "2"}).numero, "Empieza con 7, 8 o 9.");
  assert.equal(validarNumeroSms({pais: "BR", area: "11", numero: "700123456"}).valido, false);
  for (const campo of ["area", "numero"])
    assert.equal(erroresEdicionSms({pais: "US", area: "", numero: "", [campo]: "1"})[campo], "Empieza entre 2 y 9.");
});

test("la edición limpia separadores visuales pero señala símbolos y exceso de dígitos", () => {
  assert.deepEqual(erroresEdicionSms({pais: "US", area: "(202)", numero: "555-0147"}), {});
  assert.equal(erroresEdicionSms({pais: "PE", numero: "9x"}).numero, "Usa sólo dígitos.");
  assert.equal(erroresEdicionSms({pais: "PE", numero: "9876543210"}).numero, "Máximo 9 dígitos.");
  assert.equal(erroresEdicionSms({pais: "BR", area: "111", numero: "9"}).area, "Máximo 2 dígitos.");
});

test("pegar un número nacional completo reparte área y teléfono en Brasil y EE. UU.", () => {
  for (const [pais, texto, esperado] of [
    ["BR", "(11) 98765-4321", {pais: "BR", area: "11", numero: "987654321"}],
    ["US", "(202) 555-0147", {pais: "US", area: "202", numero: "5550147"}]
  ]) {
    const resultado = prepararPegadoSms({pais, area: "", numero: ""}, "numero", texto);
    assert.equal(resultado.error, "");
    assert.deepEqual(resultado.campos, esperado);
    assert.equal(validarNumeroSms(resultado.campos).valido, true);
  }
});

test("el pegado de área o número local conserva la otra parte del destinatario", () => {
  const original = {pais: "US", area: "202", numero: "5550147"};
  assert.deepEqual(prepararPegadoSms(original, "area", "(212)").campos,
    {...original, area: "212"});
  assert.deepEqual(prepararPegadoSms(original, "numero", "555-0123").campos,
    {...original, numero: "5550123"});
  assert.equal(prepararPegadoSms(original, "area", "(212)").error, "");
});

test("un pegado internacional reconoce el país y no duplica los prefijos", () => {
  const original = {pais: "PE", area: "", numero: "987654321"};
  const resultado = prepararPegadoSms(original, "numero", "+55 (11) 98765-4321");
  assert.equal(resultado.error, "");
  assert.deepEqual(resultado.campos, {pais: "BR", area: "11", numero: "987654321"});
  assert.equal(componerNumeroSms(resultado.campos), "+5511987654321");
});

test("un pegado demasiado largo o inválido nunca se trunca ni sustituye el destino anterior", () => {
  for (const [original, parte, texto] of [
    [{pais: "PE", area: "", numero: "987654321"}, "numero", "9876543210"],
    [{pais: "BR", area: "11", numero: "987654321"}, "area", "(111)"],
    [{pais: "US", area: "202", numero: "5550147"}, "numero", "55501478"],
    [{pais: "US", area: "202", numero: "5550147"}, "numero", "+1 (202) 555-01478"],
    [{pais: "BR", area: "11", numero: "987654321"}, "numero", "+55 (11) 98765-43210"],
    [{pais: "PE", area: "", numero: "987654321"}, "numero", "+34 612345678"],
    [{pais: "PE", area: "", numero: "987654321"}, "numero", "987x654321"]
  ]) {
    const resultado = prepararPegadoSms(original, parte, texto);
    assert.ok(resultado.error, texto);
    assert.equal(resultado.campos, original);
  }
});

test("sólo se ofrecen interfaces AT identificadas; diagnóstico, NMEA y audio quedan fuera", () => {
  const inventario = [
    {puerto: "COM6", candidato_at: true}, {puerto: "COM9", candidato_at: false},
    {puerto: "COM10", candidato_at: false}, {puerto: "AUDIO"}, {puerto: "OTRO", candidato_at: "true"}
  ];
  assert.deepEqual(puertosAtDisponibles(inventario).map(p => p.puerto), ["COM6"]);
  assert.deepEqual(puertosAtDisponibles([]), []);
});
