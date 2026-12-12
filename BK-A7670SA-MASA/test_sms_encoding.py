"""Vectores de SMS-SUBMIT y decodificador independiente del empaquetador."""

import unittest

from sms_encoding import (ALFABETO_GSM, EXTENSION, ErrorTextoSMS, analizar_texto,
                          codificar_sms, empaquetar_septetos)


def descodificar(hexadecimal):
    """Fixture de lectura: campos TPDU, bits por septeto y UDH del estándar."""
    pdu = bytes.fromhex(hexadecimal)
    tpdu = pdu[1 + pdu[0]:]
    primero, mr, digitos, tipo = tpdu[:4]
    direccion_fin = 4 + (digitos + 1) // 2
    numero = "".join(f"{b & 15:X}{b >> 4:X}" for b in tpdu[4:direccion_fin])[:digitos]
    pid, dcs, vp, udl = tpdu[direccion_fin:direccion_fin + 4]
    datos = tpdu[direccion_fin + 4:]
    cabecera = datos[:datos[0] + 1] if primero & 64 else b""
    if dcs == 8:
        texto = datos[len(cabecera):].decode("utf-16-be")
        septetos = []
    else:
        bits = "".join(f"{octeto:08b}"[::-1] for octeto in datos)
        ocupados = (len(cabecera) * 8 + 6) // 7
        septetos = [int(bits[i * 7:(i + 1) * 7][::-1], 2) for i in range(ocupados, udl)]
        extension = {codigo: caracter for caracter, codigo in EXTENSION.items()}
        texto, escape = "", False
        for codigo in septetos:
            if escape:
                texto += extension[codigo]
                escape = False
            elif codigo == 27:
                escape = True
            else:
                texto += ALFABETO_GSM[codigo]
        if escape:
            raise AssertionError("Parte terminó en escape GSM-7.")
    return dict(texto=texto, cabecera=cabecera, mr=mr, primero=primero, dcs=dcs,
                udl=udl, datos=datos, septetos=septetos, destino="+" + numero,
                longitud_tpdu=len(tpdu), pid=pid, vp=vp, tipo=tipo)


class CodificacionSMS(unittest.TestCase):
    destino = "+12025550123"

    def test_vector_conocido_gsm7_y_pdu_completa(self):
        self.assertEqual(empaquetar_septetos(b"hellohello").hex().upper(), "E8329BFD4697D9EC37")
        parte, = codificar_sms("+46708251358", "hellohello")
        self.assertEqual(parte.hexadecimal, "0011000B916407281553F80000A70AE8329BFD4697D9EC37")
        self.assertEqual(parte.longitud_tpdu, 23)

    def test_vector_ucs2_sin_bom_y_semi_octetos_pares(self):
        parte, = codificar_sms("+1234", "你好")
        self.assertEqual(parte.hexadecimal, "001100049121430008A7044F60597D")
        self.assertEqual(parte.longitud_tpdu, 14)

    def test_tabla_basica_y_extension_cuenta_escape(self):
        self.assertEqual(len(ALFABETO_GSM), 128)
        texto = "Hola Luis :) ¿Qué? ¡Ñandú! @_$ [€] ^{}\\~|\f\r\n"
        # ú requiere UCS-2, ñ/é sí pertenecen al alfabeto GSM-7.
        self.assertEqual(analizar_texto(texto).codificacion, "UCS-2")
        texto = "ñéÉÑ£$@\r\n" + "".join(EXTENSION)
        plan = analizar_texto(texto)
        self.assertEqual(plan.codificacion, "GSM-7")
        self.assertEqual(plan.unidades, 9 + 2 * len(EXTENSION))
        self.assertEqual(descodificar(codificar_sms(self.destino, texto)[0].hexadecimal)["texto"], texto)

    def test_conserva_puntuacion_tildes_saltos_controles_y_unicode_bmp(self):
        for texto in ("Hola Luis :)", "áéíóú ñ Ñ\nsegunda línea", "中文 Ελληνικά العربية ☺❤", "\rAT+CMGS=1\n\x1a\x1b\x00", "  "):
            with self.subTest(texto=repr(texto)):
                parte, = codificar_sms(self.destino, texto)
                self.assertEqual(descodificar(parte.hexadecimal)["texto"], texto)
                self.assertRegex(parte.hexadecimal, r"\A[0-9A-F]+\Z")

    def test_limites_reales_y_resumen(self):
        casos = [("A" * 160, "GSM-7", [160]), ("A" * 161, "GSM-7", [152, 9]),
                 ("^" * 80, "GSM-7", [160]), ("^" * 81, "GSM-7", [152, 10]),
                 ("á" * 70, "UCS-2", [70]), ("á" * 71, "UCS-2", [66, 5])]
        for texto, codificacion, ocupacion in casos:
            with self.subTest(longitud=len(texto), codificacion=codificacion):
                plan = analizar_texto(texto)
                self.assertEqual(plan.codificacion, codificacion)
                self.assertEqual(list(plan.unidades_partes), ocupacion)
                resumen = plan.resumen()
                self.assertEqual(resumen["smsParts"], len(ocupacion))
                self.assertEqual(resumen["smsUnits"], sum(ocupacion))
                self.assertEqual(resumen["smsCharacters"], len(texto))

    def test_concat_16bits_no_corta_escapes_y_reconstruye_todo(self):
        for texto in ("A" * 151 + "^" + "A" * 170, "á" * 150, "{}€" * 110):
            partes = codificar_sms(self.destino, texto, referencia=0x1234)
            decodificadas = [descodificar(parte.hexadecimal) for parte in partes]
            self.assertEqual("".join(d["texto"] for d in decodificadas), texto)
            for indice, (parte, datos) in enumerate(zip(partes, decodificadas), 1):
                self.assertEqual(datos["cabecera"], bytes([6, 8, 4, 0x12, 0x34, len(partes), indice]))
                self.assertEqual(datos["mr"], indice - 1)
                self.assertEqual(datos["destino"], self.destino)
                self.assertEqual(datos["primero"], 0x51)
                self.assertLessEqual(len(datos["datos"]), 140)
                self.assertEqual(parte.longitud_tpdu, datos["longitud_tpdu"])
                self.assertEqual((datos["pid"], datos["vp"], datos["tipo"]), (0, 167, 145))
                if datos["dcs"] == 0:
                    self.assertLessEqual(datos["udl"], 160)

    def test_udh_gsm_16bit_vector_empacado(self):
        cabecera = bytes.fromhex("06080412340201")
        self.assertEqual(empaquetar_septetos(b"hellohello", cabecera).hex().upper(),
                         "06080412340201E8329BFD4697D9EC37")

    def test_maximo_255_partes_y_errores_claros_sin_transliterar(self):
        for caracter, capacidad in (("A", 152), ("á", 66)):
            self.assertEqual(len(analizar_texto(caracter * capacidad * 255).partes), 255)
            with self.assertRaisesRegex(ErrorTextoSMS, "255 partes"):
                analizar_texto(caracter * (capacidad * 255 + 1))
        for invalido in ("", None, 1, "😀", "\ud800", "\udfff"):
            with self.subTest(texto=repr(invalido)), self.assertRaises(ErrorTextoSMS) as captura:
                analizar_texto(invalido)
            self.assertEqual(captura.exception.campo, "texto_demo")


if __name__ == "__main__":
    unittest.main()
