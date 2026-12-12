// El formulario prepara el destino; no confirma que una línea exista o admita SMS.
// Perú: MTC, Área Virtual Móvil. Brasil: Anatel, Res. 749/2022 (estructura).
// +1: NANPA (NXX-NXX-XXXX). Otros destinos conservan el formato internacional.
export const paisesSms = {
  PE: "Perú · +51", BR: "Brasil · +55", NANP: "EE. UU., Canadá y NANP · +1", OTRO: "Otro país / formato internacional"
};

const codigos = {PE: "51", BR: "55", NANP: "1"};
// Sólo se retiran separadores visuales. Las letras y signos inesperados se conservan para señalar el error.
export const sinSeparadores = valor => String(valor ?? "").replace(/[\s().-]/g, "");

export function separarNumeroSms(valor = "") {
  const numero = sinSeparadores(valor);
  if (numero.startsWith("+51")) return {pais: "PE", numero: numero.slice(3)};
  if (numero.startsWith("+55")) return {pais: "BR", numero: numero.slice(3)};
  if (numero.startsWith("+1")) return {pais: "NANP", numero: numero.slice(2)};
  if (numero.startsWith("+")) return {pais: "OTRO", numero};
  return {pais: "PE", numero};
}

export function componerNumeroSms({pais, numero = ""}) {
  if (pais === "OTRO") return sinSeparadores(numero);
  return "+" + (codigos[pais] ?? "") + sinSeparadores(numero);
}

export function validarNumeroSms(campos) {
  const {pais} = campos;
  const numero = sinSeparadores(campos.numero);
  const errores = {};
  if (pais === "PE") {
    if (!/^9\d{8}$/.test(numero)) errores.numero = "Escribe los 9 dígitos del celular peruano, comenzando por 9. No agregues +51 ni código de ciudad aquí.";
  } else if (pais === "BR") {
    if (!/^[1-9]{2}[1-9]\d{8}$/.test(numero)) errores.numero = "Escribe 11 dígitos: DDD de 2 dígitos y celular de 9. Ejemplo: (11) 91234-5678. No agregues +55, prefijo 0 ni código de operadora.";
  } else if (pais === "NANP") {
    if (!/^[2-9]\d{2}[2-9]\d{6}$/.test(numero)) errores.numero = "Escribe 10 dígitos: área de 3 y número local de 7. Ejemplo: (202) 555-0123. No agregues +1; el área y el número local deben comenzar por un dígito del 2 al 9.";
  } else if (pais === "OTRO") {
    if (!/^\+[1-9]\d{1,14}$/.test(numero)) errores.numero = "Escribe +, código de país y número nacional completo, con un máximo de 15 dígitos. No incluyas el prefijo de salida internacional (00).";
  } else {
    errores.pais = "Selecciona el país del teléfono que recibirá el SMS.";
  }
  return {errores, valido: Object.keys(errores).length === 0, e164: componerNumeroSms(campos)};
}

export function puertosAtDisponibles(puertos = []) {
  return puertos.filter(p => p.candidato_at === true);
}
