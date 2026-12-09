"""Validación, persistencia y UI de carpetas de skills y dictado por micrófono."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_servidor import Base, servidor  # noqa: E402


class ValidacionSkillsCarpetas(unittest.TestCase):
    def setUp(self):
        self._old = (servidor.INFO_SKILLS, servidor.SKILLS)
        servidor.INFO_SKILLS = [
            {"nombre": "pdf", "descripcion": "PDF", "ruta": "/tmp/pdf/SKILL.md", "origen": "personal"},
            {"nombre": "docx", "descripcion": "DOCX", "ruta": "/tmp/docx/SKILL.md", "origen": "personal"},
            {"nombre": "ponytail", "descripcion": "Simple", "ruta": "/tmp/ponytail/SKILL.md", "origen": "personal"},
        ]
        servidor.SKILLS = [s["nombre"] for s in servidor.INFO_SKILLS]

    def tearDown(self):
        servidor.INFO_SKILLS, servidor.SKILLS = self._old

    def test_acepta_mapa_valido_y_vacio(self):
        self.assertIsNone(servidor.validar_config({"skills_carpetas": {}}))
        self.assertIsNone(servidor.validar_config({"skills_carpetas": {"Documentos": ["pdf", "docx"], "Código": []}}))

    def test_rechaza_estructuras_invalidas(self):
        casos = [
            [],
            "Documentos",
            {"": ["pdf"]},
            {" Diseño": ["pdf"]},
            {"a" * (servidor.MAX_NOMBRE_CARPETA_SKILL + 1): []},
            {"Malo\nNombre": []},
            {"Diseño": ["pdf"], "diseño": ["docx"]},
            {"Diseño": "pdf"},
            {"Diseño": [123]},
            {"Diseño": ["no-existe"]},
            {"Diseño": ["pdf", "pdf"]},
            {"A": ["pdf"], "B": ["pdf"]},
            {f"C{i}": [] for i in range(servidor.MAX_CARPETAS_SKILLS + 1)},
        ]
        for malo in casos:
            with self.subTest(malo=malo):
                self.assertIsNotNone(servidor.validar_config({"skills_carpetas": malo}))

    def test_leer_config_no_comparte_referencias_y_filtra_skills_borradas(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "config.json"
            cfg.write_text(json.dumps({"skills_carpetas": {"Docs": ["pdf", "borrada"]}}), encoding="utf-8")
            with mock.patch.object(servidor, "ARCHIVO_CONFIG", cfg):
                leido = servidor.leer_config()
                self.assertEqual(leido["skills_carpetas"], {"Docs": ["pdf"]})
                leido["skills_carpetas"]["Docs"].append("docx")
                self.assertEqual(servidor.CONFIG_INICIAL["skills_carpetas"], {})


class HTTPSkillsCarpetas(Base):
    def setUp(self):
        super().setUp()
        self._old = (servidor.INFO_SKILLS, servidor.SKILLS)
        servidor.INFO_SKILLS = [
            {"nombre": "pdf", "descripcion": "PDF", "ruta": "/tmp/pdf/SKILL.md", "origen": "personal"},
            {"nombre": "docx", "descripcion": "DOCX", "ruta": "/tmp/docx/SKILL.md", "origen": "personal"},
        ]
        servidor.SKILLS = ["pdf", "docx"]

    def tearDown(self):
        servidor.INFO_SKILLS, servidor.SKILLS = self._old
        super().tearDown()

    def test_persiste_y_devuelve_en_estado(self):
        estado, cuerpo, _ = self.pedir("POST", "/config", {"skills_carpetas": {"Oficina": ["pdf"]}}, self.propias())
        self.assertEqual(estado, 200, cuerpo)
        self.assertEqual(json.loads(cuerpo)["skills_carpetas"], {"Oficina": ["pdf"]})

        estado, cuerpo, _ = self.pedir("GET", "/estado", cabeceras=self.propias())
        self.assertEqual(estado, 200, cuerpo)
        self.assertEqual(json.loads(cuerpo)["config"]["skills_carpetas"], {"Oficina": ["pdf"]})

    def test_rechaza_config_invalida_con_400(self):
        estado, _, _ = self.pedir("POST", "/config", {"skills_carpetas": {"Mala": ["inexistente"]}}, self.propias())
        self.assertEqual(estado, 400)


class HTMLYScriptsNuevos(unittest.TestCase):
    def test_ids_existen_en_html(self):
        html = (RAIZ / "index.html").read_text(encoding="utf-8")
        for id_ in (
            "skill-carpeta-nueva", "skill-carpeta-btn", "skills-carpetas-lista",
            "skills-carpetas-opciones", "skills-carpetas-error",
            "dictar", "dictar-menu-btn", "dictar-popover",
            "microfono-select", "microfono-refrescar", "dictar-estado",
        ):
            with self.subTest(id=id_):
                self.assertIn(f'id="{id_}"', html)

    @unittest.skipUnless(shutil.which("node"), "node no está instalado")
    def test_sintaxis_js_valida(self):
        for nombre in ("microfono.js", "skills-carpetas.js", "app.js", "i18n.js"):
            with self.subTest(nombre=nombre):
                r = subprocess.run(["node", "--check", str(RAIZ / nombre)], capture_output=True, text=True, timeout=15)
                self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()
