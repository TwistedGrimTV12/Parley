"""Gemini (agy) se pasaba los 600 s: ejecutaba flujos completos de skills con subagentes en cada mensaje y el
servidor lo mataba mostrando solo «interrupted». Ahora se le pide acotar el turno y, si se corta, se explica."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import os
os.environ.setdefault("CHAT_IAS_SIN_AISLAMIENTO", "1")   # las IAs falsas viven en /tmp, que bwrap oculta; el aislamiento real se prueba en test_aislamiento
import servidor  # noqa: E402

MSG = [{"autor": "Tú", "texto": "audita el proyecto", "chips": []}]
EDITA = {"sin_permisos": True}   # con la config vacía Gemini va en modo plan y no recibe estos avisos


class PresupuestoDeTiempo(unittest.TestCase):
    def test_gemini_sabe_su_limite_y_que_debe_repartir(self):
        p = servidor.armar_prompt("Gemini", EDITA, MSG)
        self.assertIn(f"{servidor.TIEMPO_MAXIMO // 60} minutos", p)
        self.assertIn("reparte", p)

    def test_gemini_no_lanza_subagentes_ni_flujos_completos_sin_que_se_lo_pidan(self):
        p = servidor.armar_prompt("Gemini", EDITA, MSG)
        self.assertIn("subagentes", p)

    def test_las_demas_ias_no_cambian(self):
        # El bloque propio de Gemini (límite de tiempo + herramientas de subagentes de agy) no llega a las demás.
        # (La palabra «subagentes» sola ya no sirve: la pauta de recursos también la usa.)
        for ia in ("Claude", "OpenRouter free"):
            p = servidor.armar_prompt(ia, {}, MSG)
            self.assertNotIn("manage_subagents", p)
            self.assertNotIn("Límite de tiempo", p)


class CorteporTiempo(unittest.TestCase):
    def test_correr_marca_el_tiempo_agotado(self):
        marcha = {"proc": None, "detenido": False}
        antes = servidor.TIEMPO_MAXIMO
        servidor.TIEMPO_MAXIMO = 0.3
        try:
            servidor.correr([sys.executable, "-c", "import time; time.sleep(5)"], None, lambda e: None, lambda l: None, marcha=marcha)
        finally:
            servidor.TIEMPO_MAXIMO = antes
        self.assertTrue(marcha.get("tiempo_agotado"))
        self.assertFalse(marcha["detenido"])

    def test_proceso_normal_no_marca_tiempo_agotado(self):
        marcha = {"proc": None, "detenido": False}
        servidor.correr([sys.executable, "-c", ""], None, lambda e: None, lambda l: None, marcha=marcha)
        self.assertFalse(marcha.get("tiempo_agotado"))

    def test_aviso_explica_el_corte(self):
        aviso = servidor.aviso_tiempo_agotado("Gemini")
        self.assertIn("Gemini", aviso)
        self.assertIn(f"{servidor.TIEMPO_MAXIMO // 60} minutos", aviso)
        self.assertIn("más pequeño", aviso)


if __name__ == "__main__":
    unittest.main()
