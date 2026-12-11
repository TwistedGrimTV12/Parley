"""Gemini en modo plan (agy) no tiene ninguna herramienta, ni para leer. Antes recibía igual la lista de skills,
«puedes leer, crear y editar archivos» y los avisos de tiempo y subagentes: ~1.500 tokens de órdenes imposibles."""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("CHAT_IAS_SIN_AISLAMIENTO", "1")
import servidor  # noqa: E402

MSG = [{"autor": "Tú", "texto": "/pdf revisa esto", "chips": []}]
EDITA = {"sin_permisos": True}


class GeminiEnModoPlan(unittest.TestCase):
    def test_misma_regla_que_el_lanzador(self):
        self.assertTrue(servidor.gemini_solo_lectura({}))
        self.assertTrue(servidor.gemini_solo_lectura(EDITA, "revisor"))
        self.assertFalse(servidor.gemini_solo_lectura(EDITA))

    def test_sin_skills_ni_avisos_ni_permiso_de_editar(self):
        for config, rol in (({}, None), (EDITA, "consejero"), ({**EDITA, "acceso_pc": True}, "auditor")):
            with self.subTest(config=config, rol=rol):
                p = servidor.armar_prompt("Gemini", {**config, "skills_fijas": ["pdf"]}, MSG, rol=rol)
                self.assertNotIn("SKILL.md", p)
                self.assertNotIn("Límite de tiempo", p)
                self.assertNotIn("manage_subagents", p)
                self.assertNotIn("crear y editar", p)
                self.assertNotIn("toda la carpeta del usuario", p)
                self.assertIn("no tienes herramientas", p)

    def test_es_mas_corto(self):
        plan = servidor.armar_prompt("Gemini", {}, MSG)
        edita = servidor.armar_prompt("Gemini", EDITA, MSG)
        if servidor.SKILLS:
            self.assertLess(len(plan), len(edita) - 1000)

    def test_gemini_que_edita_no_cambia(self):
        p = servidor.armar_prompt("Gemini", EDITA, MSG)
        self.assertIn("crear y editar", p)
        self.assertIn("Límite de tiempo", p)
        self.assertIn("manage_subagents", p)

    def test_codex_no_cambia(self):
        p = servidor.armar_prompt("Codex", {}, MSG)
        self.assertIn("Límite de tiempo", p)
        self.assertNotIn("no tienes herramientas", p)


if __name__ == "__main__":
    unittest.main()
