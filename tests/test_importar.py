"""El importador no debe traer los resúmenes de compactación de Claude Code como si fueran tuyos."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("importar", RAIZ / "importar-claude.py")
importar = importlib.util.module_from_spec(spec)
spec.loader.exec_module(importar)


class Importar(unittest.TestCase):
    def test_se_saltan_los_resumenes_de_compactacion(self):
        lineas = [
            {"type": "user", "message": {"content": "hola"}, "timestamp": "2026-11-20T10:00:00Z"},
            {"type": "assistant", "message": {"content": [{"type": "text", "text": "buenas"}]}},
            {"type": "user", "isCompactSummary": True,
             "message": {"content": "This session is being continued from a previous conversation..."}},
            {"type": "user", "message": {"content": "This session is being continued from a previous conversation x"}},
            {"type": "user", "message": {"content": "sigue"}},
        ]
        with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False) as f:
            f.write("\n".join(json.dumps(l) for l in lineas))
        mensajes, _, _ = importar.leer_sesion(f.name)
        self.assertEqual([m["texto"] for m in mensajes], ["hola", "buenas", "sigue"])


if __name__ == "__main__":
    unittest.main()
