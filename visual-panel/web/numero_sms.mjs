// El formulario prepara el destino; no confirma que una línea exista o admita SMS.
// Perú: MTC, Área Virtual Móvil. Brasil: Anatel, Res. 749/2022 (estructura).
// EE. UU.: NANPA (NXX-NXX-XXXX). El selector sólo ofrece los países del proyecto.
export const paisesSms = {
  PE: "Perú +51", BR: "Brasil +55", US: "EE. UU. +1"
};

const codigos = {PE: "51", BR: "55", US: "1"};
export const limitesSms = {PE: {area: 0, numero: 9}, BR: {area: 2, numero: 9}, US: {area: 3, numero: 7}};
// Sólo se retiran separadores visuales. Las letras y signos inesperados se conservan para señalar el error.
export const sinSeparadores = valor => String(valor ?? "").replace(/[\s().-]/g, "");

export function separarNumeroSms(valor = "") {
  const numero = sinSeparadores(valor);
  if (numero.startsWith("+51")) return {pais: "PE", area: "", numero: numero.slice(3)};
  if (numero.startsWith("+55")) return {pais: "BR", area: numero.slice(3,5), numero: numero.slice(5)};
  if (numero.startsWith("+1")) return {pais: "US", area: numero.slice(2,5), numero: numero.slice(5)};
  if (numero.startsWith("+")) return {pais: "", area: "", numero};
  return {pais: "PE", area: "", numero};
}

export function componerNumeroSms({pais, area = "", numero = ""}) {
  if (!codigos[pais]) return sinSeparadores(numero);
  return "+" + codigos[pais] + (pais === "PE" ? "" : sinSeparadores(area)) + sinSeparadores(numero);
}

export function erroresEdicionSms(campos) {
  const limites = limitesSms[campos.pais];
  if (!limites) return {pais: "Selecciona Perú, Brasil o EE. UU."};
  const errores = {};
  for (const campo of campos.pais === "PE" ? ["numero"] : ["area", "numero"]) {
    const valor = sinSeparadores(campos[campo]);
    if (!/^[0-9]*$/.test(valor)) errores[campo] = "Usa sólo dígitos.";
    else if (valor.length > limites[campo]) errores[campo] = `Máximo ${limites[campo]} dígitos.`;
    else if (valor) {
      if (campos.pais === "PE" && valor[0] !== "9") errores[campo] = "El celular peruano empieza por 9.";
      else if (campos.pais === "BR" && campo === "area" && valor.includes("0")) errores[campo] = "DDD sin ceros.";
      else if (campos.pais === "BR" && campo === "numero" && !/^[7-9]/.test(valor)) errores[campo] = "Empieza con 7, 8 o 9.";
      else if (campos.pais === "BR" && campo === "numero" && valor.startsWith("700")) errores[campo] = "700 es satelital.";
      else if (campos.pais === "US" && !/^[2-9]/.test(valor)) errores[campo] = "Empieza entre 2 y 9.";
    }
  }
  return errores;
}

export function validarNumeroSms(campos) {
  const {pais} = campos;
  const area = sinSeparadores(campos.area);
  const numero = sinSeparadores(campos.numero);
  const errores = erroresEdicionSms(campos);
  if (pais === "PE") {
    if (!/^9\d{8}$/.test(numero)) errores.numero ||= "Completa los 9 dígitos.";
  } else if (pais === "BR") {
    if (!/^[1-9]{2}$/.test(area)) errores.area ||= "Usa 2 dígitos.";
    if (!/^[7-9]\d{8}$/.test(numero)) errores.numero ||= "Completa los 9 dígitos.";
  } else if (pais === "US") {
    if (!/^[2-9]\d{2}$/.test(area)) errores.area ||= "Usa 3 dígitos.";
    if (!/^[2-9]\d{6}$/.test(numero)) errores.numero ||= "Completa los 7 dígitos.";
  } else {
    errores.pais = "Selecciona Perú, Brasil o EE. UU.";
  }
  return {errores, valido: Object.keys(errores).length === 0, e164: componerNumeroSms(campos)};
}

export function prepararPegadoSms(campos, parte, texto) {
  const limpio = sinSeparadores(texto);
  const rechazar = error => ({campos, error});
  if (!['area', 'numero'].includes(parte)) return rechazar("Selecciona el campo de teléfono.");
  if (!/^\+?[0-9]*$/.test(limpio)) return rechazar("Usa sólo dígitos en el teléfono.");

  let siguientes;
  if (limpio.startsWith("+")) {
    siguientes = separarNumeroSms(limpio);
    if (!limitesSms[siguientes.pais]) return rechazar("Sólo Perú, Brasil o EE. UU.");
  } else {
    const limites = limitesSms[campos.pais];
    if (!limites) return rechazar("Selecciona el país.");
    siguientes = {...campos, [parte]: limpio};
    // Un número nacional completo se distribuye; nunca se recorta para hacerlo encajar.
    if (parte === "numero" && limites.area && limpio.length === limites.area + limites.numero) {
      siguientes.area = limpio.slice(0, limites.area);
      siguientes.numero = limpio.slice(limites.area);
    }
  }
  const limites = limitesSms[siguientes.pais];
  for (const campo of ["area", "numero"]) {
    const valor = sinSeparadores(siguientes[campo]);
    if (valor.length > limites[campo]) return rechazar(`Máximo ${limites[campo]} dígitos en ${campo === "area" ? "el área" : "el número"}.`);
  }
  return {campos: siguientes, error: ""};
}

export function puertosAtDisponibles(puertos = []) {
  return puertos.filter(p => p.candidato_at === true);
}
