export const redesEnsayo = {gsm: "2G · GSM", lte: "4G · LTE"};
export const etiquetasRed = {...redesEnsayo, actual: "Configuración anterior", auto: "Selección automática"};

// La observación conserva la red actual al enviarse al servidor. El formulario
// guarda una preferencia válida para el siguiente servicio que use la radio.
export function normalizarOpciones(options) {
  return {...options, red: options.red === "gsm" ? "gsm" : "lte"};
}

export function seleccionarPuerto(options, ports, loaded) {
  if (!options || !loaded) return options;
  const selected = ports.length === 1 ? ports[0].puerto
    : ports.some(port => port.puerto === options.puerto) ? options.puerto : null;
  return (options.puerto ?? null) === selected ? options : {...options, puerto: selected};
}

export function mensajeValidez(input) {
  const validity = input.validity;
  if (validity.valueMissing) return "Completa este campo.";
  if (validity.badInput) return "Escribe un número válido.";
  if (validity.rangeUnderflow) return `El mínimo es ${input.min}.`;
  if (validity.rangeOverflow) return `El máximo es ${input.max}.`;
  if (validity.stepMismatch) return `Usa incrementos de ${input.step || 1}.`;
  if (validity.typeMismatch && input.type === "url") return "Escribe una URL completa, por ejemplo http://example.com.";
  return input.validationMessage || "Revisa este campo.";
}

export function enfocarError(element) {
  if (!element) return;
  for (let parent = element.parentElement; parent; parent = parent.parentElement) {
    if (parent.tagName === "DETAILS") parent.open = true;
  }
  element.classList.add("error-focus");
  element.addEventListener("blur", () => element.classList.remove("error-focus"), {once: true});
  element.focus({preventScroll: true});
  element.scrollIntoView({block: "center", behavior: "instant"});
}
