"""Pruebas del actualizador sin red: se le dan zips construidos a mano.

Ejecutar:  python3 -m unittest discover -s tests -v
"""

import io
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import actualizador as a  # noqa: E402


def hacer_zip(archivos, prefijo=""):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for nombre, contenido in archivos.items():
            z.writestr(prefijo + nombre, contenido)
    return b.getvalue()


NUEVO = {"servidor.py": "print('nuevo')", "VERSION": "0.2.0\n", "config.json": "PISADO",
         "conversaciones/x.json": "PISADO", "app.js": "// nuevo"}


class Versiones(unittest.TestCase):
    def test_comparacion(self):
        self.assertTrue(a.es_mas_nueva("v0.10.0", "0.9.9"))
        self.assertTrue(a.es_mas_nueva("1.0", "0.9.9"))
        self.assertFalse(a.es_mas_nueva("0.1.0", "0.1.0"))
        self.assertFalse(a.es_mas_nueva("0.1", "0.1.0"))
        self.assertFalse(a.es_mas_nueva("0.0.9", "0.1.0"))


class Aplicar(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.dir = Path(self.t.name)
        (self.dir / "servidor.py").write_text("viejo")
        (self.dir / "VERSION").write_text("0.1.0\n")
        (self.dir / "config.json").write_text("MIO")
        (self.dir / "conversaciones").mkdir()
        (self.dir / "conversaciones" / "x.json").write_text("MIO")

    def tearDown(self):
        self.t.cleanup()

    def comprobar(self, prefijo):
        a.aplicar_zip(hacer_zip(NUEVO, prefijo), self.dir)
        self.assertEqual((self.dir / "servidor.py").read_text(), "print('nuevo')")
        self.assertEqual(a.version_actual(self.dir), "0.2.0")
        self.assertEqual((self.dir / "app.js").read_text(), "// nuevo")
        self.assertEqual((self.dir / "config.json").read_text(), "MIO")
        self.assertEqual((self.dir / "conversaciones" / "x.json").read_text(), "MIO")
        self.assertFalse(list(self.dir.rglob("*.nuevo")))

    def test_zip_plano(self):
        self.comprobar("")

    def test_zip_de_github_con_carpeta_superior(self):
        self.comprobar("usuario-Parley-abc123/")

    def test_zip_invalido_no_toca_nada(self):
        with self.assertRaises(a.ErrorActualizacion):
            a.aplicar_zip(b"no soy un zip", self.dir)
        with self.assertRaises(a.ErrorActualizacion):
            a.aplicar_zip(hacer_zip({"otra_cosa.txt": "x"}), self.dir)
        self.assertEqual((self.dir / "servidor.py").read_text(), "viejo")

    def test_zip_slip(self):
        malo = dict(NUEVO)
        malo["../escapado.txt"] = "x"
        with self.assertRaises(a.ErrorActualizacion):
            a.aplicar_zip(hacer_zip(malo), self.dir)
        self.assertFalse((self.dir.parent / "escapado.txt").exists())
        self.assertEqual((self.dir / "servidor.py").read_text(), "viejo")

    def test_sin_repo_configurado(self):
        with self.assertRaises(a.ErrorActualizacion):
            a.ultimo_release("")


if __name__ == "__main__":
    unittest.main()
