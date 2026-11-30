"""El usuario elige qué IAs trabajan juntas en la ronda: cada una tiene que saberlo, y Codex recibe las skills."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import os
os.environ.setdefault("CHAT_IAS_SIN_AISLAMIENTO", "1")   # las IAs falsas viven en /tmp, que bwrap oculta; el aislamiento real se prueba en test_aislamiento
import servidor  # noqa: E402

MSG = [{"autor": "Tú", "texto": "avanzad con el orquestador", "chips": []}]


class PromptConEquipo(unittest.TestCase):
    def test_sin_equipo_el_prompt_no_cambia(self):
        p = servidor.armar_prompt("Claude", {}, MSG)
        self.assertNotIn("eligió para esta ronda", p)
        for ia in ("Gemini", "Codex", "OpenRouter free", "Gemini AI Studio"):
            self.assertIn(ia, p)

    def test_con_equipo_solo_se_nombran_los_elegidos(self):
        p = servidor.armar_prompt("Claude", {}, MSG, equipo=["Claude", "Codex"])
        self.assertIn("entre el usuario (\"Tú\"), Claude y Codex.", p)
        self.assertIn("El usuario eligió para esta ronda a: Claude, Codex.", p)
        self.assertIn("Gemini, OpenRouter free, Gemini AI Studio no intervienen ahora", p)
        self.assertNotIn("las otras IAs", p)          # con un solo colega se le nombra, no es «otra IA del chat»

    def test_el_equipo_incluye_siempre_a_quien_habla(self):
        p = servidor.armar_prompt("Gemini", {}, MSG, equipo=["Claude", "Codex"])
        self.assertIn("El usuario eligió para esta ronda a: Claude, Codex, Gemini.", p)

    def test_un_equipo_de_uno_no_espera_a_otras_ias(self):
        p = servidor.armar_prompt("Claude", {}, MSG, equipo=["Claude"])
        self.assertIn('entre el usuario ("Tú"), Claude.', p)
        self.assertIn("El usuario eligió para esta ronda a: Claude.", p)
        self.assertNotIn("las demás esperarán", p)

    def test_el_prompt_conserva_el_orden_del_equipo(self):
        p = servidor.armar_prompt("Codex", {}, MSG, equipo=["Codex", "Gemini", "Claude"])
        self.assertIn("El usuario eligió para esta ronda a: Codex, Gemini, Claude.", p)

    def test_cada_ia_ve_a_sus_colegas_del_equipo_como_colegas(self):
        p = servidor.armar_prompt("Codex", {}, MSG, equipo=["Gemini", "Codex"])
        self.assertIn("Lo que Gemini te pida", p)


class CodexUsaSkillsYTiempo(unittest.TestCase):
    def test_codex_recibe_las_skills_de_claude(self):
        with mock.patch.object(servidor, "SKILLS", ["optimizar-prompt", "pdf"]):
            p = servidor.armar_prompt("Codex", {}, MSG)
        self.assertIn("Puedes usar las skills de Claude", p)
        self.assertIn("optimizar-prompt, pdf", p)

    def test_codex_conoce_el_limite_de_tiempo_pero_no_las_reglas_de_agy(self):
        p = servidor.armar_prompt("Codex", {}, MSG)
        self.assertIn(f"{servidor.TIEMPO_MAXIMO // 60} minutos", p)
        self.assertNotIn("manage_subagents", p)

    def test_claude_sigue_sin_ese_bloque(self):
        with mock.patch.object(servidor, "SKILLS", ["pdf"]):
            self.assertNotIn("Puedes usar las skills de Claude", servidor.armar_prompt("Claude", {}, MSG))


class EquipoEnLaRonda(unittest.TestCase):
    def test_la_ronda_pasa_los_nombres_en_orden_de_turno(self):
        llamadas = []

        def falso(conv, ia, salida, al_guardar=None, rol=None, equipo=None):
            llamadas.append((ia, equipo))
            return {"texto": "ok", "detenido": False, "error": None, "documentos": []}

        ronda = servidor.Ronda("c", ["codex", "claude"], "libre")
        with mock.patch.object(servidor, "correr_turno", side_effect=falso):
            servidor.ejecutar_ronda(ronda, {"id": "c"})
        self.assertEqual(llamadas, [("codex", ["Codex", "Claude"]), ("claude", ["Codex", "Claude"])])

    def test_una_sola_ia_recibe_su_seleccion(self):
        llamadas = []

        def falso(conv, ia, salida, al_guardar=None, rol=None, equipo=None):
            llamadas.append(equipo)
            return {"texto": "ok", "detenido": False, "error": None, "documentos": []}

        with mock.patch.object(servidor, "correr_turno", side_effect=falso):
            servidor.ejecutar_ronda(servidor.Ronda("c", ["claude"], "libre"), {"id": "c"})
        self.assertEqual(llamadas, [["Claude"]])

    def test_el_primero_que_se_elige_es_el_ejecutor(self):
        self.assertEqual(servidor.roles_de_modo("revisar", ["codex", "claude"]), ["ejecutor", "revisor"])


from test_codex import BaseCodex, TMP


class PermisosDeRonda(BaseCodex):
    def terminar_ronda(self, h, conv):
        estado, cuerpo, _ = self.pedir('GET', f'/ronda/eventos?conv={conv}', None, h)
        self.assertEqual(estado, 200)
        return self.eventos(cuerpo)

    def test_reintento_conserva_rol_guardado_tras_reinicio(self):
        h = self.propias()
        for rol in ('revisor', 'consejero', 'sintesis', 'ejecutor'):
            with self.subTest(rol=rol):
                conv = self.nueva(h, 'continua')
                c = servidor.obtener(conv)
                c['mensajes'].append({'autor': 'Codex', 'texto': '⚠️ error', 'rol': rol,
                                      'equipo': ['Claude', 'Codex']})
                servidor.guardar(c)
                servidor.rondas.clear()
                servidor.conversaciones.clear()  # obliga a recuperar el rol desde el disco
                status, _, _ = self.pedir('POST', '/ronda', {'conv': conv, 'ias': ['codex'],
                                                          'reintentar': True, 'modo': 'libre'}, h)
                self.assertEqual(status, 200)
                ev = self.terminar_ronda(h, conv)
                self.assertEqual([e['rol'] for e in ev if e['t'] == 'turno'], [rol])
                self.assertEqual(self.ultimo(conv).get('rol'), rol)
                self.assertEqual(self.ultimo(conv).get('equipo'), ['Claude', 'Codex'])
                args = (TMP / 'codex-args.txt').read_text(encoding="utf-8").splitlines()
                self.assertEqual(args[args.index('--sandbox') + 1],
                                 'workspace-write' if rol == 'ejecutor' else 'read-only')
                self.assertIn('Claude, Codex.', (TMP / 'codex-prompt.txt').read_text(encoding="utf-8"))

    def test_revisar_rechaza_primero_sin_herramientas(self):
        h = self.propias()
        for ia in ('deepseek', 'aistudio'):
            conv = self.nueva(h, 'revisa')
            status, _, _ = self.pedir('POST', '/ronda', {'conv': conv, 'ias': [ia, 'codex'],
                                                       'modo': 'revisar'}, h)
            if status == 200:
                self.terminar_ronda(h, conv)
            self.assertEqual(status, 400)
            self.assertEqual(len(servidor.obtener(conv)['mensajes']), 1)

    def test_responder_consejo_conserva_solo_lectura(self):
        h = self.propias()
        conv = self.nueva(h, 'opina')
        status, _, _ = self.pedir('POST', '/responder', {'conv': conv, 'ia': 'codex', 'modo': 'consejo'}, h)
        self.assertEqual(status, 200)
        self.assertEqual(self.ultimo(conv).get('rol'), 'consejero')
        args = (TMP / 'codex-args.txt').read_text(encoding="utf-8").splitlines()
        self.assertEqual(args[args.index('--sandbox') + 1], 'read-only')

    def test_responder_no_elude_una_ronda_con_roles(self):
        h = self.propias()
        conv = self.nueva(h, 'opina')
        self.pedir('POST', '/ronda', {'conv': conv, 'ias': ['codex'], 'modo': 'consejo'}, h)
        self.terminar_ronda(h, conv)
        status, _, _ = self.pedir('POST', '/responder', {'conv': conv, 'ia': 'codex'}, h)
        self.assertEqual(status, 409)
        servidor.rondas.clear()
        servidor.conversaciones.clear()
        status, _, _ = self.pedir('POST', '/responder', {'conv': conv, 'ia': 'codex'}, h)
        self.assertEqual(status, 409)


if __name__ == "__main__":
    unittest.main()
