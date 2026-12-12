import test from "node:test";
import assert from "node:assert/strict";
import {separarNumeroSms, componerNumeroSms, validarNumeroSms, puertosAtDisponibles} from "../web/numero_sms.mjs";

test("Perú móvil forma +51 y nueve dígitos sin código de ciudad", () => {
  const local = separarNumeroSms("987 654 321");
  assert.deepEqual(local, {pais: "PE", numero: "987654321"});
  assert.equal(validarNumeroSms(local).e164, "+51987654321");
  assert.equal(validarNumeroSms(local).valido, true);
  assert.equal(validarNumeroSms({...local, numero: "1987654321"}).valido, false);
});

test("un número internacional pegado restaura país y un único campo nacional sin duplicar prefijos", () => {
  for (const [texto, pais, nacional, e164] of [
    ["+51 987 654 321", "PE", "987654321", "+51987654321"],
    ["+55 (11) 98765-4321", "BR", "11987654321", "+5511987654321"],
    ["+1 (202) 555-0147", "NANP", "2025550147", "+12025550147"]
  ]) {
    const campos = separarNumeroSms(texto);
    assert.equal(campos.pais, pais);
    assert.equal(campos.numero, nacional);
    assert.equal("area" in campos, false);
    assert.equal(componerNumeroSms(campos), e164);
    assert.equal(validarNumeroSms(campos).valido, true);
  }
});

test("Brasil valida DDD y celular juntos en el mismo campo, aceptando separadores visuales", () => {
  for (const numero of ["(11) 98765-4321", "11887654321", "11787654321"]) {
    assert.equal(validarNumeroSms({pais: "BR", numero}).valido, true);
  }
  for (const numero of ["011987654321", "1198765432", "20987654321", "987654321"])
    assert.ok(validarNumeroSms({pais: "BR", numero}).errores.numero);
});

test("NANP valida los dos bloques NXX y no confunde el área con un estado", () => {
  assert.equal(validarNumeroSms({pais: "NANP", numero: "(202) 555-0147"}).valido, true);
  for (const numero of ["1025550147", "2021550147", "5550147"])
    assert.ok(validarNumeroSms({pais: "NANP", numero}).errores.numero);
});

test("otros prefijos se conservan completos y respetan el límite internacional", () => {
  const campos = separarNumeroSms("+34 612 345 678");
  assert.equal(campos.pais, "OTRO");
  assert.equal(validarNumeroSms(campos).e164, "+34612345678");
  assert.equal(validarNumeroSms(campos).valido, true);
  assert.equal(validarNumeroSms({...campos, numero: "+1234567890123456"}).valido, false);
  assert.equal(validarNumeroSms({...campos, numero: "0034612345678"}).valido, false);
});

test("no se eliminan letras, prefijos duplicados ni extensiones para fabricar un destino válido", () => {
  for (const numero of ["987x654321", "+51987654321", "987654321 ext 2", "51987654321"]) {
    const campos = {pais: "PE", numero};
    assert.equal(validarNumeroSms(campos).valido, false);
  }
  assert.equal(separarNumeroSms("+51 987x654321").numero, "987x654321");
});

test("sólo se ofrecen interfaces AT identificadas; diagnóstico, NMEA y audio quedan fuera", () => {
  const inventario = [
    {puerto: "COM6", candidato_at: true}, {puerto: "COM9", candidato_at: false},
    {puerto: "COM10", candidato_at: false}, {puerto: "AUDIO"}, {puerto: "OTRO", candidato_at: "true"}
  ];
  assert.deepEqual(puertosAtDisponibles(inventario).map(p => p.puerto), ["COM6"]);
  assert.deepEqual(puertosAtDisponibles([]), []);
});
