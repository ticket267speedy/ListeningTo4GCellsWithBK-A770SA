"""Paginación de archivos en disco, sin placa y sin arrancar el backend."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import UUID

from historial_panel import listar_historial, obtener_ensayo


class HistorialPanelTest(unittest.TestCase):
    def setUp(self):
        self.temporal = TemporaryDirectory()
        self.addCleanup(self.temporal.cleanup)
        self.carpeta = Path(self.temporal.name)
        self.ids = [str(UUID(int=i+1)) for i in range(27)]
        for i, ident in enumerate(self.ids):
            fila = dict(id=ident, service="celdas", red="actual", status="passed" if i == 0 else "failed",
                        detail="Resultado del ensayo", started=f"2026-12-10T10:{i:02}:00-05:00",
                        finished=f"2026-12-10T10:{i:02}:20-05:00", observationCount=i+1,
                        events=[{"event": "CELDAS"}], cells=[{"pci": i}])
            ruta = self.carpeta / f"20261210_10{i:02}00_{ident}.jsonl"
            fila["log"] = ruta.name
            ruta.write_text(json.dumps(fila), encoding="utf-8")
        self.lector = lambda ruta: json.loads(ruta.read_text(encoding="utf-8"))

    def test_pagina_mas_alla_de_los_veinte_y_exito_antiguo(self):
        primera = listar_historial(self.carpeta, self.lector, 1, 10)
        tercera = listar_historial(self.carpeta, self.lector, 3, 10)
        self.assertEqual((primera["total"], primera["successfulTotal"]), (27, 1))
        self.assertEqual(len(tercera["rows"]), 7)
        self.assertEqual(tercera["rows"][-1]["id"], self.ids[0])
        self.assertNotIn("events", primera["rows"][0])
        self.assertNotIn("cells", primera["rows"][0])

    def test_pagina_positiva_fuera_del_total_esta_vacia(self):
        resultado = listar_historial(self.carpeta, self.lector, 100, 10)
        self.assertEqual(resultado["rows"], [])
        self.assertEqual(resultado["total"], 27)

    def test_argumentos_invalidos(self):
        for pagina, tamano in ((0, 10), (-1, 10), (1, 0), (1, 51), (True, 10), (1, "10"), (1.5, 10)):
            with self.subTest(pagina=pagina, tamano=tamano), self.assertRaises(ValueError):
                listar_historial(self.carpeta, self.lector, pagina, tamano)

    def test_activo_no_aparece_ni_cuenta_como_exito(self):
        resultado = listar_historial(self.carpeta, self.lector, 1, 50, self.ids[0])
        self.assertEqual((resultado["total"], resultado["successfulTotal"]), (26, 0))
        with self.assertRaises(FileNotFoundError):
            obtener_ensayo(self.carpeta, self.lector, self.ids[0], self.ids[0])

    def test_detalle_conserva_eventos_y_celdas(self):
        fila = obtener_ensayo(self.carpeta, self.lector, self.ids[0])
        self.assertEqual(fila["cells"], [{"pci": 0}])
        self.assertEqual(fila["events"], [{"event": "CELDAS"}])

    def test_rutas_y_uuid_no_canonico_rechazados(self):
        for ident in ("../secreto", "C:/secreto", "*", self.ids[0].replace("-", ""), 1):
            with self.subTest(ident=ident), self.assertRaises(ValueError):
                obtener_ensayo(self.carpeta, self.lector, ident)
        with self.assertRaises(FileNotFoundError):
            obtener_ensayo(self.carpeta, self.lector, str(UUID(int=1000)))

    def test_archivo_sin_ensayo_admitido_no_cuenta(self):
        (self.carpeta / "error-sin-usb.jsonl").write_text('{"detail":"Sin placa"}', encoding="utf-8")
        self.assertEqual(listar_historial(self.carpeta, self.lector, 1, 10)["total"], 27)

    def test_directorio_ausente_es_historial_vacio(self):
        resultado = listar_historial(self.carpeta / "ausente", self.lector, 1, 10)
        self.assertEqual((resultado["rows"], resultado["total"], resultado["successfulTotal"]), ([], 0, 0))


if __name__ == "__main__":
    unittest.main()
