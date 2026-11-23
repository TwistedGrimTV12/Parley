import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
# «servidor» se importa dentro de cada prueba, no aquí: test_servidor.py redirige HOME a una carpeta temporal
# antes de importarlo, y si este archivo (que va antes por orden alfabético) lo importara primero, rompería esa redirección.

SALIDA = (
    "Gemini Models\tWeekly Limit Remaining\t79%\t2026-11-28T15:29:36Z\n"
    "Gemini Models\tFive Hour Limit Remaining\t81.5%\t2026-11-23T23:33:12Z\n"
    "Claude and GPT models\tWeekly Limit Remaining\t100%\t2026-11-30T20:10:04Z\n"
    "linea de ruido sin tabuladores\n"
)


class CuotasGemini(unittest.TestCase):
    def correr(self, salida):
        import servidor
        r = mock.Mock(stdout=salida)
        with mock.patch.object(servidor, "AGY", "/bin/agy"), mock.patch.object(servidor.subprocess, "run", return_value=r):
            return servidor.cuotas_gemini()

    def test_agrupa_y_convierte(self):
        d = self.correr(SALIDA)
        self.assertTrue(d["ok"])
        self.assertEqual([g["grupo"] for g in d["grupos"]], ["Gemini Models", "Claude and GPT models"])
        l = d["grupos"][0]["limites"]
        self.assertEqual((l[0]["restante"], l[1]["restante"]), (79.0, 81.5))
        self.assertIsInstance(l[0]["reinicia"], float)

    def test_sin_datos_da_error_legible(self):
        d = self.correr("no hay sesión\n")
        self.assertFalse(d["ok"])
        self.assertIn("error", d)

    def test_sin_agy(self):
        import servidor
        with mock.patch.object(servidor, "AGY", None):
            self.assertFalse(servidor.cuotas_gemini()["ok"])


if __name__ == "__main__":
    unittest.main()
