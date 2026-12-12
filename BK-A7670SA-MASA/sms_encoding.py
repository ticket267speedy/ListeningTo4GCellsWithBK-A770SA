"""SMS-SUBMIT según TS 23.038/23.040; no depende del módem ni modifica el texto.

GSM-7 por defecto y tabla de extensión; UCS-2 para el resto del BMP.
La concatenación usa referencia de 16 bits (UDH de 7 octetos).
"""

from dataclasses import dataclass
import re


# TS 23.038 §6.2.1. ESC es un prefijo de extensión, no un carácter literal.
ALFABETO_GSM = (
    "@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞ\x1bÆæßÉ"
    " !\"#¤%&'()*+,-./0123456789:;<=>?¡"
    "ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿abcdefghijklmnopqrstuvwxyzäöñüà"
)
GSM = {caracter: bytes([indice]) for indice, caracter in enumerate(ALFABETO_GSM) if indice != 27}
EXTENSION = {"\f": 0x0A, "^": 0x14, "{": 0x28, "}": 0x29, "\\": 0x2F,
             "[": 0x3C, "~": 0x3D, "]": 0x3E, "|": 0x40, "€": 0x65}
GSM.update({caracter: bytes([27, codigo]) for caracter, codigo in EXTENSION.items()})
MAX_PARTES = 255


class ErrorTextoSMS(ValueError):
    campo = "texto_demo"


@dataclass(frozen=True)
class PlanSMS:
    codificacion: str
    unidades: int
    partes: tuple[str, ...]
    unidades_partes: tuple[int, ...]

    def resumen(self):
        return {"smsEncoding": self.codificacion, "smsUnits": self.unidades,
                "smsParts": len(self.partes), "smsPartUnits": list(self.unidades_partes),
                "smsCharacters": sum(map(len, self.partes))}


@dataclass(frozen=True)
class PartePDU:
    hexadecimal: str
    longitud_tpdu: int
    indice: int
    total: int


def analizar_texto(texto):
    """Valida capacidad real y divide sólo entre caracteres, nunca un escape GSM."""
    if not isinstance(texto, str) or not texto:
        raise ErrorTextoSMS("Escribe al menos un carácter para el SMS.")
    # UCS-2 no define caracteres fuera del BMP ni sustitutos UTF-16 aislados.
    for caracter in texto:
        codigo = ord(caracter)
        if codigo > 0xFFFF or 0xD800 <= codigo <= 0xDFFF:
            raise ErrorTextoSMS(f"El símbolo U+{codigo:04X} no es compatible con la codificación SMS del panel.")
    es_gsm = all(caracter in GSM for caracter in texto)
    pesos = [len(GSM[caracter]) if es_gsm else 1 for caracter in texto]
    unidades = sum(pesos)
    limite = (160 if es_gsm else 70) if unidades <= (160 if es_gsm else 70) else (152 if es_gsm else 66)
    partes, cantidades = [], []
    inicio, ocupadas = 0, 0
    for indice, peso in enumerate(pesos):
        if ocupadas + peso > limite:
            partes.append(texto[inicio:indice])
            cantidades.append(ocupadas)
            inicio, ocupadas = indice, 0
        ocupadas += peso
    partes.append(texto[inicio:])
    cantidades.append(ocupadas)
    if len(partes) > MAX_PARTES:
        raise ErrorTextoSMS("El texto supera el máximo técnico de 255 partes de un SMS concatenado "
                            "(152 septetos GSM-7 o 66 caracteres UCS-2 por parte).")
    return PlanSMS("GSM-7" if es_gsm else "UCS-2", unidades, tuple(partes), tuple(cantidades))


def empaquetar_septetos(septetos, cabecera=b""):
    """Empaqueta LSB primero, reservando septetos enteros para la UDH y su relleno."""
    desplazamiento = ((len(cabecera) * 8 + 6) // 7) * 7
    bits = desplazamiento + len(septetos) * 7
    salida = bytearray((bits + 7) // 8)
    salida[:len(cabecera)] = cabecera
    for indice, septeto in enumerate(septetos):
        posicion = desplazamiento + indice * 7
        octeto, resto = divmod(posicion, 8)
        salida[octeto] |= (septeto << resto) & 255
        if resto > 1:
            salida[octeto + 1] |= septeto >> (8 - resto)
    return bytes(salida)


def codificar_sms(destino, texto, *, referencia=0):
    """SMSC actual (00), sin informe de entrega, validez de 24 h, TP-MR creciente."""
    if not isinstance(destino, str) or not re.fullmatch(r"\+[1-9][0-9]{1,14}", destino):
        raise ValueError("El destino debe usar formato internacional con +, código de país y número.")
    if type(referencia) is not int or not 0 <= referencia <= 65535:
        raise ValueError("La referencia de concatenación debe estar entre 0 y 65535.")
    plan = analizar_texto(texto)
    digitos = destino[1:]
    pares = digitos + ("F" if len(digitos) % 2 else "")
    direccion = bytes.fromhex("".join(pares[i + 1] + pares[i] for i in range(0, len(pares), 2)))
    total = len(plan.partes)
    resultado = []
    for indice, parte in enumerate(plan.partes, 1):
        cabecera = (bytes([6, 8, 4, referencia >> 8, referencia & 255, total, indice])
                    if total > 1 else b"")
        if plan.codificacion == "GSM-7":
            septetos = b"".join(GSM[c] for c in parte)
            datos = empaquetar_septetos(septetos, cabecera)
            longitud = len(septetos) + (len(cabecera) * 8 + 6) // 7
            dcs = 0
        else:
            datos = cabecera + parte.encode("utf-16-be")
            longitud, dcs = len(datos), 8
        # 0x11 = SMS-SUBMIT, TP-VP relativo; 0x40 = UDH presente.
        tpdu = (bytes([0x51 if cabecera else 0x11, indice - 1, len(digitos), 0x91]) + direccion
                + bytes([0, dcs, 167, longitud]) + datos)
        resultado.append(PartePDU((b"\x00" + tpdu).hex().upper(), len(tpdu), indice, total))
    return tuple(resultado)
