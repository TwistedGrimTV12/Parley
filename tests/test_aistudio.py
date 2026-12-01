"""Gemini AI Studio como cuarto colega (solo texto, vía OmniRoute), con una API falsa: no se gasta cuota ni se sale a internet.

Ejecutar desde la carpeta del proyecto:  python3 -m unittest discover -s tests -v
"""

import json
import subprocess
import unittest
from unittest import mock

from test_deepseek import CLAVE_FALSA, MODO, PETICIONES, BaseDeepSeek
from test_servidor import servidor

SALIDA_CLI = """  \x1b[2m📋 Loaded env from /home/x/.omniroute/.env\x1b[0m
{"providers": [{"id": "1", "provider": "openrouter", "isActive": true},
               {"id": "2", "provider": "gemini", "isActive": true}]}
"""


class BaseAiStudio(BaseDeepSeek):
    def setUp(self):
        super().setUp()
        servidor.USO["aistudio"].update(tokens=0, turnos=0)
        servidor.guardar_config({"aistudio_modelo": "", "aistudio_esfuerzo": ""})


class Respuesta(BaseAiStudio):
    def test_responde_con_el_modelo_gratuito_por_defecto_y_sin_parametros_de_deepseek(self):
        h = self.propias()
        conv = self.nueva(h, "¿qué falla?")
        r = self.responder(h, conv, "aistudio")
        evs = self.eventos(r)
        self.assertEqual("".join(e["v"] for e in evs if e["t"] == "texto"), "Revisa el índice.")
        c = PETICIONES[0]["cuerpo"]
        self.assertEqual(PETICIONES[0]["ruta"], "/chat/completions")
        self.assertEqual(c["model"], "gemini/gemini-3.1-flash-lite")
        self.assertTrue(c["stream"])
        for ajeno in ("thinking", "reasoning_effort", "tools"):
            self.assertNotIn(ajeno, c, f"«{ajeno}» no se manda a Gemini AI Studio por defecto")
        m = self.ultimo(conv)
        self.assertEqual((m["autor"], m["texto"]), ("Gemini AI Studio", "Revisa el índice."))
        inicio = next(e for e in evs if e["t"] == "inicio")
        self.assertEqual(inicio["modelo"], "gemini/gemini-3.1-flash-lite")      # el pedido; ✓ real lo pone la API

    def test_modelo_y_esfuerzo_salen_de_la_configuracion(self):
        h = self.propias()
        self.pedir("POST", "/config", {"aistudio_modelo": "gemini/gemini-2.5-flash", "aistudio_esfuerzo": "low"}, h)
        conv = self.nueva(h, "hola")
        self.responder(h, conv, "aistudio")
        c = PETICIONES[0]["cuerpo"]
        self.assertEqual((c["model"], c["reasoning_effort"]), ("gemini/gemini-2.5-flash", "low"))
        self.assertNotIn("thinking", c)
        self.assertTrue(self.ultimo(conv)["modelo"].endswith("razonamiento low"))

    def test_el_esfuerzo_none_se_manda_tal_cual(self):
        h = self.propias()
        self.pedir("POST", "/config", {"aistudio_esfuerzo": "none"}, h)
        self.responder(h, self.nueva(h, "hola"), "aistudio")
        self.assertEqual(PETICIONES[0]["cuerpo"]["reasoning_effort"], "none")

    def test_el_uso_se_apunta_sin_coste(self):
        h = self.propias()
        self.responder(h, self.nueva(h, "hola"), "aistudio")
        self.assertEqual(servidor.USO["aistudio"], {"tokens": 140, "turnos": 1})
        self.assertEqual(servidor.USO["deepseek"]["turnos"], 0)

    def test_no_edita_archivos_ni_toma_instantanea(self):
        h = self.propias()
        conv = self.nueva(h, "hola")
        self.responder(h, conv, "aistudio")
        self.assertNotIn("documentos", self.ultimo(conv))


class Errores(BaseAiStudio):
    def test_cuota_agotada_lo_explica_con_el_nombre_correcto(self):
        texto = servidor.error_deepseek(429, b"{}", CLAVE_FALSA, servidor.NOMBRE_AISTUDIO)
        self.assertIn("Gemini AI Studio", texto)
        self.assertIn("cuota gratuita", texto)
        self.assertNotIn("OpenRouter", texto)

    def test_clave_invalida_no_filtra_la_clave(self):
        MODO["v"] = "401"
        h = self.propias()
        conv = self.nueva(h, "hola")
        self.responder(h, conv, "aistudio")
        texto = self.ultimo(conv)["texto"]
        self.assertIn("401", texto)
        self.assertNotIn(CLAVE_FALSA, texto)

    def test_omniroute_apagado_nombra_a_gemini_ai_studio(self):
        h = self.propias()
        viva = servidor.DEEPSEEK_URL
        try:
            servidor.DEEPSEEK_URL = "http://127.0.0.1:1"
            conv = self.nueva(h, "hola")
            self.responder(h, conv, "aistudio")
            texto = self.ultimo(conv)["texto"]
        finally:
            servidor.DEEPSEEK_URL = viva
        self.assertIn("OmniRoute no responde", texto)
        self.assertIn("Gemini AI Studio no puede contestar", texto)

    def test_openrouter_free_sigue_igual(self):
        h = self.propias()
        self.responder(h, self.nueva(h, "hola"), "deepseek")
        c = PETICIONES[0]["cuerpo"]
        self.assertEqual((c["model"], c["reasoning_effort"], c["thinking"]),
                         ("openrouter/openrouter/free", "high", {"type": "enabled"}))
        self.assertEqual(servidor.USO["aistudio"]["turnos"], 0)


class ConfiguracionEstadoYModelos(BaseAiStudio):
    def test_esfuerzos_validos_e_invalidos(self):
        h = self.propias()
        for bueno in ("", "none", "minimal", "low"):
            self.assertEqual(self.pedir("POST", "/config", {"aistudio_esfuerzo": bueno}, h)[0], 200, bueno)
        for malo in ("high", "max", "enorme"):
            self.assertEqual(self.pedir("POST", "/config", {"aistudio_esfuerzo": malo}, h)[0], 400, malo)
        self.assertEqual(self.pedir("POST", "/config", {"aistudio_modelo": "--opcion"}, h)[0], 400)

    def test_estado_dice_si_aistudio_esta_conectado(self):
        h = self.propias()
        try:
            servidor._estado_omniroute = (0.0, False)
            for conectado in (True, False):
                with mock.patch.object(servidor, "aistudio_conectado", return_value=conectado):
                    _, c, _ = self.pedir("GET", "/estado", cabeceras=h)
                    datos = json.loads(c)
                    self.assertIs(datos["aistudio"], conectado)
                    self.assertTrue(datos["deepseek"])
                    self.assertIn("aistudio", datos["uso"])
        finally:
            servidor._estado_omniroute = (0.0, False)

    def test_estado_sin_omniroute_no_lanza_el_cli(self):
        h = self.propias()
        viva = servidor.DEEPSEEK_URL
        try:
            servidor.DEEPSEEK_URL = "http://127.0.0.1:1"
            servidor._estado_omniroute = (0.0, True)
            with mock.patch.object(servidor, "aistudio_conectado") as cli:
                self.assertIs(json.loads(self.pedir("GET", "/estado", cabeceras=h)[1])["aistudio"], False)
                cli.assert_not_called()
        finally:
            servidor.DEEPSEEK_URL = viva
            servidor._estado_omniroute = (0.0, False)

    def test_la_lista_de_modelos_empieza_por_el_gratuito_recomendado(self):
        ids = [m["id"] for m in servidor.modelos("aistudio")]
        self.assertEqual(ids[0], "gemini/gemini-3.1-flash-lite")
        self.assertIn("gemini/gemini-2.5-flash", ids)
        self.assertFalse([i for i in ids if "pro" in i], "los Pro no tienen cuota gratuita")

    def test_el_icono_esta_en_la_lista_blanca(self):
        self.assertIn("/iconos/ias/aistudio.svg", servidor.LOGOS_IA)


class ConexionConOmniRoute(unittest.TestCase):
    def setUp(self):
        servidor._estado_aistudio = (0.0, False)

    def tearDown(self):
        servidor._estado_aistudio = (0.0, False)

    def con_salida(self, stdout, returncode=0):
        return mock.patch.object(servidor.subprocess, "run", return_value=subprocess.CompletedProcess([], returncode, stdout, ""))

    def test_detecta_el_proveedor_gemini_aunque_el_cli_escriba_antes_de_el_json(self):
        with self.con_salida(SALIDA_CLI):
            self.assertTrue(servidor.aistudio_conectado())

    def test_sin_proveedor_gemini_no_esta_conectado(self):
        with self.con_salida('{"providers": [{"provider": "openrouter", "isActive": true}]}'):
            self.assertFalse(servidor.aistudio_conectado())

    def test_un_proveedor_gemini_desactivado_no_cuenta(self):
        with self.con_salida('{"providers": [{"provider": "gemini", "isActive": false}]}'):
            self.assertFalse(servidor.aistudio_conectado())

    def test_el_cli_roto_o_ausente_no_rompe_nada(self):
        for fallo in (OSError("no existe"), subprocess.TimeoutExpired("omniroute", 8)):
            servidor._estado_aistudio = (0.0, False)
            with mock.patch.object(servidor.subprocess, "run", side_effect=fallo):
                self.assertFalse(servidor.aistudio_conectado())
        for salida, codigo in (("basura", 0), ("{", 0), ('{"providers": [1, null]}', 0), (SALIDA_CLI, 1)):
            servidor._estado_aistudio = (0.0, False)
            with self.con_salida(salida, codigo):
                self.assertFalse(servidor.aistudio_conectado(), salida)

    def test_se_cachea_para_no_lanzar_el_cli_en_cada_estado(self):
        with self.con_salida(SALIDA_CLI) as run:
            self.assertTrue(servidor.aistudio_conectado())
            self.assertTrue(servidor.aistudio_conectado())
            self.assertEqual(run.call_count, 1)


class RolesYPrompt(BaseAiStudio):
    MSG = [{"autor": "Tú", "texto": "hola", "chips": []}]

    def test_nunca_es_ejecutor(self):
        self.assertEqual(servidor.roles_de_modo("revisar", ["aistudio", "claude"]), ["consejero", "revisor"])
        self.assertEqual(servidor.roles_de_modo("revisar", ["claude", "aistudio"]), ["ejecutor", "revisor"])
        self.assertEqual(servidor.roles_de_modo("consejo", ["claude", "gemini", "deepseek", "aistudio"]),
                         ["consejero", "consejero", "consejero", "sintesis"])

    def test_sabe_que_es_solo_texto_y_conoce_a_los_otros_tres(self):
        p = servidor.armar_prompt("Gemini AI Studio", {}, self.MSG)
        self.assertIn("Tú eres Gemini AI Studio", p)
        self.assertIn("SOLO TEXTO", p)
        self.assertNotIn("puedes leer, crear y editar archivos", p)
        for otro in ("Claude", "Gemini", "OpenRouter free"):
            self.assertIn(otro, p)

    def test_las_otras_ias_conocen_al_cuarto_colega_y_su_limite(self):
        p = servidor.armar_prompt("Claude", {}, self.MSG)
        self.assertIn("Gemini AI Studio", p)
        self.assertIn("son colegas de solo texto", p)
        self.assertIn("OpenRouter free (modelo variable)", p)

    def test_con_un_solo_colega_de_texto_la_nota_va_en_singular(self):
        p = servidor.armar_prompt("OpenRouter free", {}, self.MSG)
        self.assertIn("Gemini AI Studio es un colega de solo texto", p)

    def test_una_ronda_acepta_aistudio_y_rechaza_ias_desconocidas(self):
        h = self.propias()
        conv = self.nueva(h, "hola")
        self.assertEqual(self.pedir("POST", "/ronda", {"conv": conv, "ias": ["aistudio"]}, h)[0], 200)
        self.assertEqual(self.pedir("POST", "/ronda", {"conv": conv, "ias": ["otra"]}, h)[0], 400)


if __name__ == "__main__":
    unittest.main()
