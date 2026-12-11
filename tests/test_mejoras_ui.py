"""Skills fijas, idioma de las IAs y coherencia de los scripts nuevos de la interfaz clásica."""

import json
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import os
os.environ.setdefault("CHAT_IAS_SIN_AISLAMIENTO", "1")   # las IAs falsas viven en /tmp, que bwrap oculta; el aislamiento real se prueba en test_aislamiento
import servidor  # noqa: E402

MSG = [{"autor": "Tú", "texto": "hola"}]
SKILL = {"nombre": "optimizar-prompt", "descripcion": "x", "ruta": "/tmp/optimizar-prompt/SKILL.md", "origen": "personal"}
OTRA = {"nombre": "pdf", "descripcion": "y", "ruta": "/tmp/pdf/SKILL.md", "origen": "personal"}


class ConSkills(unittest.TestCase):
    def setUp(self):
        self._old = (servidor.INFO_SKILLS, servidor.SKILLS)
        servidor.INFO_SKILLS = [SKILL, OTRA]
        servidor.SKILLS = [SKILL["nombre"], OTRA["nombre"]]

    def tearDown(self):
        servidor.INFO_SKILLS, servidor.SKILLS = self._old


class ValidacionConfig(ConSkills):
    def test_acepta_lista_valida_y_vacia(self):
        self.assertIsNone(servidor.validar_config({"skills_fijas": ["optimizar-prompt"]}))
        self.assertIsNone(servidor.validar_config({"skills_fijas": []}))

    def test_rechaza_lo_que_no_es_una_lista_de_skills_conocidas(self):
        for malo in ("optimizar-prompt", [1], ["optimizar-prompt", "optimizar-prompt"], ["no-existe"], None):
            with self.subTest(malo=malo):
                self.assertIsNotNone(servidor.validar_config({"skills_fijas": malo}))

    def test_limite_de_skills_fijas(self):
        nombres = [f"s{i}" for i in range(servidor.MAX_SKILLS_FIJAS + 1)]
        servidor.SKILLS = nombres
        self.assertIn("máximo", servidor.validar_config({"skills_fijas": nombres}))
        self.assertIsNone(servidor.validar_config({"skills_fijas": nombres[:servidor.MAX_SKILLS_FIJAS]}))

    def test_idioma_de_las_ias(self):
        self.assertIsNone(servidor.validar_config({"idioma_ias": "en"}))
        self.assertIsNone(servidor.validar_config({"idioma_ias": ""}))
        self.assertIsNotNone(servidor.validar_config({"idioma_ias": "fr"}))
        self.assertIsNotNone(servidor.validar_config({"idioma_ias": True}))

    def test_el_valor_por_defecto_no_se_comparte_entre_lecturas(self):
        servidor.leer_config()["skills_fijas"].append("x")
        self.assertEqual(servidor.CONFIG_INICIAL["skills_fijas"], [])


class PromptConSkillsFijas(ConSkills):
    def test_claude_y_gemini_reciben_la_skill_fija(self):
        for ia in ("Claude", "Gemini"):
            with self.subTest(ia=ia):
                p = servidor.armar_prompt(ia, {"skills_fijas": ["optimizar-prompt"], "sin_permisos": True}, MSG)
                self.assertIn('fijada la skill "optimizar-prompt"', p)
                self.assertIn(SKILL["ruta"], p)

    def test_sin_skills_fijas_no_se_menciona(self):
        self.assertNotIn("fijada la skill", servidor.armar_prompt("Claude", {}, MSG))

    def test_si_ya_la_invoco_con_barra_no_se_repite(self):
        msg = [{"autor": "Tú", "texto": "/optimizar-prompt mejora esto"}]
        p = servidor.armar_prompt("Claude", {"skills_fijas": ["optimizar-prompt", "pdf"]}, msg)
        self.assertIn('invocó la skill "optimizar-prompt"', p)
        self.assertNotIn('fijada la skill "optimizar-prompt"', p)
        self.assertIn('fijada la skill "pdf"', p)

    def test_las_ias_de_solo_texto_no_usan_skills(self):
        for ia in ("OpenRouter free", "Gemini AI Studio"):
            with self.subTest(ia=ia):
                self.assertNotIn("fijada la skill", servidor.armar_prompt(ia, {"skills_fijas": ["pdf"]}, MSG))

    def test_una_skill_fija_que_ya_no_existe_se_ignora(self):
        p = servidor.armar_prompt("Claude", {"skills_fijas": ["borrada"]}, MSG)
        self.assertNotIn("fijada la skill", p)

    def test_idioma_ingles_para_todas_las_ias(self):
        for ia in ("Claude", "Gemini", "OpenRouter free", "Gemini AI Studio"):
            with self.subTest(ia=ia):
                self.assertIn("Responde en inglés", servidor.armar_prompt(ia, {"idioma_ias": "en"}, MSG))
                self.assertNotIn("Responde en inglés", servidor.armar_prompt(ia, {}, MSG))


class ScriptsDeLaInterfaz(unittest.TestCase):
    def test_cada_script_del_html_esta_en_la_lista_blanca_y_existe(self):
        html = (RAIZ / "index.html").read_text(encoding="utf-8")
        cargados = set(re.findall(r'<script src="/([\w.\-]+\.js)"', html))
        for nombre in cargados:
            with self.subTest(nombre=nombre):
                self.assertIn(nombre, servidor.SCRIPTS_PROPIOS)
                self.assertTrue((RAIZ / nombre).is_file())

    def test_toda_la_lista_blanca_se_usa_y_existe(self):
        html = (RAIZ / "index.html").read_text(encoding="utf-8")
        for nombre in servidor.SCRIPTS_PROPIOS:
            with self.subTest(nombre=nombre):
                self.assertTrue((RAIZ / nombre).is_file())
                self.assertIn(f'/{nombre}"', html)

    def test_i18n_i18n_es_i18n_el_orden_de_carga(self):
        html = (RAIZ / "index.html").read_text(encoding="utf-8")
        pos = lambda n: html.index(f'src="/{n}"')   # noqa: E731
        self.assertLess(pos("i18n.js"), pos("avisos-uso.js"))
        self.assertLess(pos("avisos-uso.js"), pos("app.js"))
        for despues in ("apariencia.js", "skills-fijas.js", "quien-chips.js"):
            self.assertLess(pos("app.js"), pos(despues))   # usan post() y mostrarToast() de app.js

    def test_los_ids_que_usan_los_scripts_existen_en_el_html(self):
        html = (RAIZ / "index.html").read_text(encoding="utf-8")
        for id_ in ("ancho-ajustes", "fuente-ajustes", "idioma-ajustes", "idioma-ias-ajustes", "skills-fijas-lista",
                    "skills-fijas-nueva", "skills-fijas-opciones", "skills-fijas-error", "skills-fijas-barra",
                    "quien", "quien-chips"):
            with self.subTest(id=id_):
                self.assertIn(f'id="{id_}"', html)


class PermisosYCapacidadesUI(unittest.TestCase):
    def test_todas_las_claves_de_permisos_estan_en_la_ui_y_en_casillas(self):
        html = (RAIZ / "index.html").read_text(encoding="utf-8")
        app_js = (RAIZ / "app.js").read_text(encoding="utf-8")
        for clave in servidor.CLAVES_PERMISOS:
            with self.subTest(clave=clave):
                self.assertIn(f'id="{clave}"', html)
                self.assertIn(f'"{clave}"', app_js)

    def test_ids_de_capacidades_y_avisos_existen_en_el_html(self):
        html = (RAIZ / "index.html").read_text(encoding="utf-8")
        for id_ in ("fila-windows-shell", "windows_permitir_shell", "bloque-capacidades", "lista-capacidades",
                    "capacidades-pendiente", "aviso-gemini-plan", "aviso-aislamiento", "mr-gemini-plan"):
            with self.subTest(id=id_):
                self.assertIn(f'id="{id_}"', html)

    def test_app_consume_capacidades_es_windows_y_refresca_tras_guardar(self):
        app_js = (RAIZ / "app.js").read_text(encoding="utf-8")
        self.assertIn("d.capacidades", app_js)
        self.assertIn("AISLAMIENTO.es_windows", app_js)
        guardar = app_js.split('$("guardar-ajustes").onclick', 1)[1].split("cargarModelos", 1)[0]
        self.assertIn("refrescarEstado()", guardar)

    def test_css_define_reglas_de_capacidades(self):
        css = (RAIZ / "estilos.css").read_text(encoding="utf-8")
        for selector in (".aj-capacidades", ".cap-fila", ".cap-chip.bloqueada", ".cap-chip.peligro"):
            with self.subTest(selector=selector):
                self.assertIn(selector, css)

    def test_app_contempla_degradacion_gemini_sin_aislamiento(self):
        app_js = (RAIZ / "app.js").read_text(encoding="utf-8")
        html = (RAIZ / "index.html").read_text(encoding="utf-8")
        css = (RAIZ / "estilos.css").read_text(encoding="utf-8")
        self.assertIn('AISLAMIENTO.motor !== "desactivado"', app_js)
        self.assertIn("degradadaSinAislamiento", app_js)
        self.assertIn("🔒 Edita", app_js)
        self.assertIn("falta el aislamiento del sistema (bubblewrap)", app_js)
        self.assertIn("en Windows no hay aislamiento del sistema", app_js)
        self.assertIn('id="aviso-gemini-plan" role="status"', html)
        self.assertIn(".aj-permisos .aj-aviso", css)

    def test_el_ancho_y_la_fuente_tienen_su_regla_css(self):
        css = (RAIZ / "tokens.css").read_text(encoding="utf-8")
        for valor in ("estrecho", "ancho", "completo"):
            self.assertIn(f':root[data-ancho="{valor}"]', css)
        for valor in ("sistema", "serif", "mono"):
            self.assertIn(f':root[data-fuente="{valor}"]', css)


@unittest.skipUnless(shutil.which("node"), "node no está instalado")
class DiccionarioIngles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        r = subprocess.run(["node", "-e", "const m=require(process.argv[1]);process.stdout.write(JSON.stringify(m.EN))",
                            str(RAIZ / "i18n.js")], capture_output=True, text=True, encoding="utf-8", timeout=30, cwd=RAIZ)
        assert r.returncode == 0, r.stderr
        cls.EN = json.loads(r.stdout)

    def test_las_claves_estan_normalizadas(self):
        for k in self.EN:
            with self.subTest(k=k[:50]):
                self.assertEqual(k, " ".join(k.split()))

    def test_las_variables_coinciden_en_los_dos_idiomas(self):
        for es, en in self.EN.items():
            with self.subTest(es=es[:50]):
                self.assertEqual(set(re.findall(r"\{(\w+)\}", es)), set(re.findall(r"\{(\w+)\}", en)))

    def test_los_textos_estaticos_de_ajustes_estan_traducidos(self):
        html = (RAIZ / "index.html").read_text(encoding="utf-8")
        for texto in ("Skills fijas", "Ancho del chat", "Idioma de la interfaz", "Las IAs responden en", "Recursos del equipo",
                      "Permisos", "Qué puede hacer cada IA ahora", "Apariencia", "Guardar", "Enviar"):
            with self.subTest(texto=texto):
                self.assertIn(texto, html)
                self.assertIn(texto, self.EN)


class PrimerUsoYBienvenidaUI(unittest.TestCase):
    def test_app_js_incluye_bienvenida_y_bloqueo_sin_ias(self):
        app_js = (RAIZ / "app.js").read_text(encoding="utf-8")
        for marcador in ("bienvenida-chat", "PROMPTS_BIENVENIDA", "actualizarEstadoSinIAs", "listo_para_chatear"):
            with self.subTest(marcador=marcador):
                self.assertIn(marcador, app_js)

    def test_instalador_angular_usa_listo_para_chatear(self):
        tpl = (RAIZ / "web" / "src" / "app" / "instalador" / "instalador.component.html").read_text(encoding="utf-8")
        self.assertIn("listo_para_chatear", tpl)

    @unittest.skipUnless(shutil.which("node"), "node no está instalado")
    def test_sintaxis_js_valida(self):
        for nombre in ("app.js", "quien-chips.js"):
            with self.subTest(nombre=nombre):
                r = subprocess.run(["node", "--check", str(RAIZ / nombre)], capture_output=True, text=True, timeout=15)
                self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()
