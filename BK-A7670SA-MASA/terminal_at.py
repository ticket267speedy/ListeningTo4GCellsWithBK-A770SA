"""Transacciones AT para el A7670. Una sola orden en vuelo en el puerto USB."""

import re
import time


class FalloPrueba(Exception):
    """La precondición de la siguiente operación no se ha confirmado."""


class ErrorAT(FalloPrueba):
    """Terminal de error completo, asociado a la orden que estaba en vuelo."""

    def __init__(self, comando, respuesta):
        self.comando = comando
        self.respuesta = respuesta
        super().__init__(f"{comando} terminó en {respuesta}.")


class ErrorATTransitorio(ErrorAT):
    """Error terminal autorizado por el llamador; el canal sigue sincronizado."""


class TerminalAT:
    def __init__(self, puerto, emitir):
        self.puerto = puerto
        self.emitir = emitir
        self.buffer = bytearray()
        self.disponible = True
        self.proteger_sesion_lte = False
        self.registro_paquetes = None
        self.total_enviadas = 0
        self.bytes_recibidos = 0

    def leer_linea(self, limite, *, admitir_prompt=False):
        """Conserva fragmentos entre lecturas, incluso URC posteriores al OK."""
        while time.monotonic() < limite:
            # El indicador de entrada de SMS no termina en CR/LF.
            if admitir_prompt and self.buffer.startswith(b">"):
                del self.buffer[:1]
                return ">"
            separador = re.search(rb"[\r\n]", self.buffer)
            if separador:
                linea = self.buffer[:separador.start()].decode("ascii", errors="replace").strip()
                del self.buffer[:separador.end()]
                if linea:
                    return linea
                continue
            if len(self.buffer) > 4096:
                raise FalloPrueba("Línea AT sin terminador. Se cierra el puerto.")
            cantidad = min(self.puerto.in_waiting or 1, 1024)
            recibidos = self.puerto.read(cantidad)
            self.bytes_recibidos += len(recibidos)
            self.buffer.extend(recibidos)
        return None

    def comprobar_aviso_critico(self, linea):
        if linea.startswith(("+CMT:", "+CBM:", "+CDS:")):
            # La carga siguiente podría contener datos personales o una línea «OK».
            self.emitir("URC", "Mensaje entrante, contenido omitido.")
            raise FalloPrueba("Notificación de mensaje con carga no solicitada.")
        if linea == "RDY" or "POWER DOWN" in linea:
            self.emitir("URC", linea)
            raise FalloPrueba("El módem anunció un cambio de alimentación.")

    def orden(self, comando, patron=None, *, segundos=10, fin_urc=None, errores_transitorios=()):
        """Devuelve las líneas que concuerdan con el patrón completo tras el OK.

        Si la operación produce un resultado diferido (CPING), también espera su
        URC final. Un fallo deja bloqueada esta instancia hasta cerrar el puerto.
        Sólo un terminal de error que coincida completamente con un patrón
        optativo de errores_transitorios permite conservar la sincronización;
        lanza ErrorATTransitorio y no reenvía ninguna orden por su cuenta.
        """
        if not self.disponible:
            raise FalloPrueba("La sesión AT anterior quedó interrumpida. Puerto cerrado al salir.")
        if not comando.isascii() or "\r" in comando or "\n" in comando:
            raise ValueError("Se requiere una sola orden AT en ASCII.")
        self.disponible = False
        self.emitir("TX", comando)
        envio = (comando + "\r\n").encode("ascii")
        if self.puerto.write(envio) != len(envio):
            raise FalloPrueba("Escritura serie incompleta.")
        self.total_enviadas += 1
        bytes_antes = self.bytes_recibidos
        limite = time.monotonic() + segundos
        datos = []
        aceptada = False
        resultado_recibido = fin_urc is None
        registro_protegido = self.registro_paquetes or ("CEREG" if self.proteger_sesion_lte else None)
        while not (aceptada and resultado_recibido):
            linea = self.leer_linea(limite)
            if linea is None:
                falta = "resultado diferido" if aceptada else "terminal de la orden"
                if comando == "AT" and self.total_enviadas == 1 and not aceptada:
                    recibidos = self.bytes_recibidos - bytes_antes
                    if recibidos == 0:
                        detalle = "no se recibieron bytes de respuesta (0 bytes)"
                    elif self.buffer.strip() and not re.search(rb"[\r\n]", self.buffer):
                        detalle = f"la respuesta quedó incompleta, sin fin de línea ({recibidos} bytes recibidos)"
                    else:
                        detalle = f"se recibieron {recibidos} bytes sin una confirmación AT reconocible"
                    raise FalloPrueba(f"AT agotó {segundos:g} s. El puerto se abrió, pero {detalle}. Fin de la sesión.")
                raise FalloPrueba(f"{comando} agotó {segundos:g} s esperando el {falta}. Fin de la sesión.")
            if linea == comando:
                continue  # Eco local habilitado en ciertos firmwares.
            self.comprobar_aviso_critico(linea)
            if linea in {"ERROR", "NO CARRIER", "NO ANSWER", "BUSY", "ABORTED"} or linea.startswith(("+CME ERROR:", "+CMS ERROR:")):
                # La excepción requiere un terminal completo, nunca un timeout
                # ni un error posterior al OK de una operación diferida.
                if fin_urc is None and not aceptada and any(
                        re.fullmatch(patron_error, linea, re.I) for patron_error in errores_transitorios):
                    self.emitir("RX", linea, transitorio=True, comando=comando)
                    self.disponible = True
                    raise ErrorATTransitorio(comando, linea)
                self.emitir("RX", linea)
                raise ErrorAT(comando, linea)
            if linea == "OK":
                self.emitir("RX", linea)
                aceptada = True
            elif patron and re.fullmatch(patron, linea, flags=re.I):
                datos.append(linea)
                self.emitir("RX", linea)
                if fin_urc and re.fullmatch(fin_urc, linea, flags=re.I):
                    resultado_recibido = True
            elif re.match(r"^\+(?:CE|CG)?REG:", linea):
                self.emitir("URC", linea)
                if registro_protegido and re.match(rf"^\+{registro_protegido}:\s*(?![15](?:,|$))\d+", linea):
                    raise FalloPrueba(f"El módem notificó pérdida de registro de paquetes en {registro_protegido}.")
            elif linea.startswith(("+CGEV:", "+PDP:")):
                self.emitir("URC", linea)
                if registro_protegido and re.search(r"DETACH|DEACT", linea, re.I):
                    raise FalloPrueba(f"El módem notificó la desconexión de datos durante la prueba ({linea}).")
            elif re.fullmatch(r"\+CPIN:\s*(?:READY|NOT READY|SIM PIN2?|SIM PUK2?)", linea):
                self.emitir("URC", linea)
                if registro_protegido and not linea.endswith(": READY"):
                    raise FalloPrueba("La SIM dejó de estar lista durante la prueba.")
            elif re.fullmatch(r"(?:\*ATREADY:\s*\d|APP RDY|SMS DONE|PB DONE|Call Ready|SMS Ready)", linea, re.I):
                self.emitir("URC", linea)
            else:
                etiqueta = re.match(r"\+[A-Z][A-Z0-9]*:", linea)
                self.emitir("URC", (etiqueta[0] if etiqueta else "Línea adicional") + " (contenido omitido)")
        self.disponible = True
        return datos

    def dato(self, comando, patron, **opciones):
        """Una consulta obligatoria necesita exactamente un dato identificable y OK."""
        filas = self.orden(comando, patron, **opciones)
        if len(filas) != 1:
            self.disponible = False
            raise FalloPrueba(f"{comando} produjo {len(filas)} respuestas de datos reconocibles. Se esperaba una.")
        return filas[0]
