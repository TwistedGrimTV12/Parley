"""Claude puede delegar en sus subagentes (`Explore`, de lectura, e `implementer`, de escritura) desde Parley.
Claude Code ya los carga solo (--setting-sources user); aquí se le explica cuándo usarlos. La pauta solo menciona
los que existen en ~/.claude/agents/ (la máquina de otro usuario puede no tenerlos) y `implementer` solo si
Claude puede editar en esa ronda."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("CHAT_IAS_SIN_AISLAMIENTO", "1")   # las IAs falsas viven en /tmp, que bwrap oculta; el aislamiento real se prueba en test_aislamiento
import servidor  # noqa: E402

MSG = [{"autor": "Tú", "texto": "revisa el proyecto", "chips": []}]
PUEDE_EDITAR = {"claude_puede_editar": True}


class ConAgentes(unittest.TestCase):
    """Un HOME falso con (o sin) los archivos de agentes."""

    def hogar(self, *agentes):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        carpeta = Path(tmp.name) / ".claude" / "agents"
        carpeta.mkdir(parents=True)
        for nombre in agentes:
            (carpeta / f"{nombre}.md").write_text("---\nname: x\n---\n", encoding="utf-8")
        p = mock.patch.object(servidor, "HOME", Path(tmp.name))
        p.start()
        self.addCleanup(p.stop)


class PautaDeSubagentes(ConAgentes):
    def test_claude_con_ambos_agentes_y_edicion_los_conoce(self):
        self.hogar("implementer", "explore")
        p = servidor.armar_prompt("Claude", PUEDE_EDITAR, MSG)
        self.assertIn("Explore", p)
        self.assertIn("implementer", p)
        self.assertIn("de uno en uno", p)         # AGENTS.md: sin subagentes en paralelo (equipo del usuario justo de RAM)

    def test_sin_permiso_de_edicion_solo_se_ofrece_explore(self):
        self.hogar("implementer", "explore")
        p = servidor.armar_prompt("Claude", {}, MSG)
        self.assertIn("Explore", p)
        self.assertNotIn("implementer", p)

    def test_un_revisor_no_recibe_al_implementador(self):
        self.hogar("implementer", "explore")
        p = servidor.armar_prompt("Claude", PUEDE_EDITAR, MSG, rol="revisor")
        self.assertIn("Explore", p)
        self.assertNotIn("implementer", p)

    def test_solo_se_nombran_los_agentes_que_existen(self):
        self.hogar("explore")
        p = servidor.armar_prompt("Claude", PUEDE_EDITAR, MSG)
        self.assertIn("Explore", p)
        self.assertNotIn("implementer", p)

    def test_sin_agentes_instalados_el_prompt_no_cambia(self):
        self.hogar()
        p = servidor.armar_prompt("Claude", PUEDE_EDITAR, MSG)
        self.assertNotIn("Subagentes", p)
        self.assertNotIn("Explore", p)

    def test_el_nombre_del_archivo_no_distingue_mayusculas(self):
        self.hogar("Explore")
        p = servidor.armar_prompt("Claude", {}, MSG)
        self.assertIn("Subagentes", p)

    def test_las_demas_ias_no_reciben_la_pauta(self):
        self.hogar("implementer", "explore")
        for ia in ("Gemini", "Codex", "OpenRouter free"):
            p = servidor.armar_prompt(ia, PUEDE_EDITAR, MSG)
            self.assertNotIn("Subagentes de Claude", p, ia)
            self.assertNotIn("implementer", p, ia)

    def test_la_pauta_da_una_regla_concreta_y_nombra_la_herramienta(self):
        # En una ronda real (Opus, 12 archivos por leer) Claude no delegó: «lo pequeño hazlo tú» sin umbral
        # le dejaba juzgar solo, y «la herramienta de subagentes» no le decía cuál era (se llama Agent o Task).
        self.hogar("explore")
        p = servidor.armar_prompt("Claude", {}, MSG)
        self.assertIn("más de 5 archivos", p)
        self.assertIn("`Agent`", p)
        self.assertIn("`Task`", p)

    def test_con_solo_implementer_no_se_promete_explore(self):
        self.hogar("implementer")
        p = servidor.armar_prompt("Claude", PUEDE_EDITAR, MSG)
        self.assertIn("implementer", p)
        self.assertNotIn("Explore", p)

    def test_la_pauta_pide_verificar_lo_que_devuelven(self):
        self.hogar("implementer", "explore")
        p = servidor.armar_prompt("Claude", PUEDE_EDITAR, MSG)
        self.assertIn("no afirmes", p)

    def test_con_edicion_se_ofrece_tester(self):
        self.hogar("implementer", "explore", "tester")
        p = servidor.armar_prompt("Claude", PUEDE_EDITAR, MSG)
        self.assertIn("`tester`", p)

    def test_sin_edicion_no_se_ofrece_tester(self):
        self.hogar("explore", "tester")
        p = servidor.armar_prompt("Claude", {}, MSG)
        self.assertNotIn("tester", p)

    def test_security_reviewer_se_ofrece_aunque_no_pueda_editar(self):
        self.hogar("explore", "security-reviewer")
        p = servidor.armar_prompt("Claude", {}, MSG)
        self.assertIn("`security-reviewer`", p)

    def test_investigator_se_ofrece_aunque_no_pueda_editar(self):
        self.hogar("explore", "investigator")
        p = servidor.armar_prompt("Claude", {}, MSG)
        self.assertIn("`investigator`", p)

    def test_un_revisor_recibe_los_agentes_de_lectura_pero_no_el_tester(self):
        self.hogar("explore", "security-reviewer", "investigator", "tester")
        p = servidor.armar_prompt("Claude", PUEDE_EDITAR, MSG, rol="revisor")
        self.assertIn("`security-reviewer`", p)
        self.assertIn("`investigator`", p)
        self.assertNotIn("tester", p)

    def test_solo_se_nombran_los_nuevos_agentes_que_existen(self):
        self.hogar("explore")
        p = servidor.armar_prompt("Claude", PUEDE_EDITAR, MSG)
        self.assertNotIn("security-reviewer", p)
        self.assertNotIn("investigator", p)
        self.assertNotIn("tester", p)


if __name__ == "__main__":
    unittest.main()
