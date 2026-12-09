"""Bitácora de la prueba. Cada línea es un objeto JSON fechado que se guarda de inmediato."""

from datetime import datetime
import json
from pathlib import Path
import re


def proteger(texto):
    """Oculta identificadores numéricos y credenciales que otro perfil pudiera contener."""
    if isinstance(texto, dict):
        return {clave: proteger(valor) for clave, valor in texto.items()}
    if isinstance(texto, (list, tuple)):
        return [proteger(valor) for valor in texto]
    if not isinstance(texto, str):
        return texto
    # Son máscaras de bandas hexadecimales, incluso si contienen 16 dígitos numéricos.
    if re.fullmatch(r"\+CNBP:\s*0X[0-9A-F]{1,16}(?:\s*,\s*0X[0-9A-F]{1,16})*", texto, re.I):
        return texto
    texto = re.sub(r"(\+CGAUTH:\s*\d+\s*,\s*\d+)\s*,.*", r"\1,[credenciales omitidas]", texto, flags=re.I)
    texto = re.sub(r'(AT\+CGAUTH=\d+,\d+),"[^"]*"(?:,"[^"]*")?', r"\1,[credenciales omitidas]", texto, flags=re.I)
    texto = re.sub(r'(AT\+HTTPPARA="URL",)"[^"]+"', r'\1"[URL omitida]"', texto, flags=re.I)
    texto = re.sub(r'(AT\+CMGS=)"[^"]+"', r'\1"[destino omitido]"', texto, flags=re.I)
    texto = re.sub(r"(?i)\b(IMEI|IMSI|ICCID|MEID|PIN|PUK)\s*[:=]\s*[\"']?[\dA-F]{4,}\b", r"\1=[oculto]", texto)
    return re.sub(r"\d{14,}", "[identificador omitido]", texto)


class Bitacora:
    def __init__(self, carpeta, modo):
        carpeta = Path(carpeta)
        carpeta.mkdir(parents=True, exist_ok=True)
        inicio = datetime.now().astimezone().strftime("%Y%m%d_%H%M%S_%f")
        self.ruta = carpeta / f"{inicio}_{modo}.jsonl"
        self.archivo = self.ruta.open("x", encoding="utf-8", buffering=1)

    def __enter__(self):
        return self

    def __exit__(self, *error):
        self.archivo.close()

    def emitir(self, evento, detalle, **campos):
        registro = dict(hora=datetime.now().astimezone().isoformat(timespec="milliseconds"),
                        evento=evento, detalle=proteger(detalle), **proteger(campos))
        self.archivo.write(json.dumps(registro, ensure_ascii=False) + "\n")
        print(f"[{registro['hora']}] {evento}  {registro['detalle']}", flush=True)
