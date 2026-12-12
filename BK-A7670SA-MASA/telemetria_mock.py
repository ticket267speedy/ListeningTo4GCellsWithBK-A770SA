"""Datos ficticios para probar el transporte SMS antes de conectar sensores.

Este módulo no accede al módem ni envía mensajes. Los valores son constantes
editables: no representan mediciones del vehículo, del ESP32 o de la placa.
"""

from dataclasses import dataclass
import math


@dataclass(frozen=True)
class TelemetriaMock:
    """Una muestra simulada; las unidades aparecen también en el mensaje."""

    secuencia: int = 1
    rpm: int = 3200
    temperatura_c: float = 78.5
    bateria_v: float = 12.4
    velocidad_kmh: float = 42.0

    def a_sms(self, *, incluir_secuencia=True) -> str:
        """Construye un único SMS, marcado MOCK y limitado a 160 caracteres.

        Sólo se usan letras ASCII, números, espacios y los signos = . -.
        Esos caracteres coinciden en ASCII y el alfabeto GSM básico; ninguno
        requiere una extensión de dos septetos o codificación Unicode.
        """
        if type(self.secuencia) is not int or self.secuencia < 1:
            raise ValueError("La secuencia debe ser un entero positivo.")
        if type(self.rpm) is not int or self.rpm < 0:
            raise ValueError("Las RPM deben ser un entero no negativo.")

        for nombre, valor in (
            ("temperatura_c", self.temperatura_c),
            ("bateria_v", self.bateria_v),
            ("velocidad_kmh", self.velocidad_kmh),
        ):
            if isinstance(valor, bool) or not isinstance(valor, (int, float)):
                raise ValueError(f"{nombre} debe ser un número.")
            if isinstance(valor, float) and not math.isfinite(valor):
                raise ValueError(f"{nombre} debe ser finito; no se admite NaN ni infinito.")
        if self.bateria_v < 0 or self.velocidad_kmh < 0:
            raise ValueError("La batería y la velocidad no pueden ser negativas.")

        secuencia = f" seq={self.secuencia}" if incluir_secuencia else ""
        mensaje = (
            f"OHM MOCK{secuencia} rpm={self.rpm} "
            f"tempC={self.temperatura_c:.1f} batV={self.bateria_v:.1f} "
            f"velKmh={self.velocidad_kmh:.1f}"
        )
        if len(mensaje) > 160:
            raise ValueError("La muestra excede un SMS GSM de 160 caracteres.")
        return mensaje
