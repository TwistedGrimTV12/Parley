"""Codex CLI como colega con herramientas en Parley, usando un binario falso: sin llamadas reales ni gasto.

Ejecutar desde la carpeta del proyecto:  python3 -m unittest discover -s tests -v
"""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_servidor import Base, TMP, programa_falso_py, servidor  # noqa: E402


class BaseCodex(Base):
    def setUp(self):
        super().setUp()
        self._codex_orig = servidor.CODEX
        self.addCleanup(setattr, servidor, "CODEX", self._codex_orig)
        servidor.USO["codex"].update(tokens=0, turnos=0)
        servidor._modelos["codex"] = (0, [])
        args_path = repr(str(TMP / "codex-args.txt"))
        prompt_path = repr(str(TMP / "codex-prompt.txt"))
        servidor.CODEX = programa_falso_py(
            "codex",
            f"""
            import sys
            from pathlib import Path
            Path({args_path}).write_text("\\n".join(sys.argv[1:]) + ("\\n" if sys.argv[1:] else ""), encoding="utf-8")
            Path({prompt_path}).write_text(sys.stdin.read(), encoding="utf-8")
            """
            + """
            for linea in (
                '{"type":"thread.started","thread_id":"t1"}',
                '{"type":"turn.started"}',
                '{"type":"item.completed","item":{"id":"i0","type":"reasoning","text":"Analizo el módulo."}}',
                '{"type":"item.started","item":{"id":"i1","type":"command_execution","command":"/usr/bin/bash -lc pytest -q","status":"in_progress"}}',
                '{"type":"item.completed","item":{"id":"i1","type":"command_execution","command":"/usr/bin/bash -lc pytest -q","exit_code":0,"status":"completed"}}',
                '{"type":"item.completed","item":{"id":"i2","type":"file_change","changes":[{"path":"/tmp/ejemplo.py","kind":"update"}]}}',
                '{"type":"item.completed","item":{"id":"i3","type":"agent_message","text":"Listo, revisé los tests."}}',
                '{"type":"turn.completed","usage":{"input_tokens":120,"cached_input_tokens":80,"output_tokens":30}}',
            ):
                print(linea, flush=True)
            """,
        )

    def eventos(self, cuerpo):
        return [json.loads(l) for l in cuerpo.decode().splitlines() if l.strip()]

    def ultimo(self, conv):
        return servidor.leer_conversacion(conv)["mensajes"][-1]


class RespuestaCodex(BaseCodex):
    def test_responde_con_streaming_chips_razonamiento_y_uso(self):
        h = self.propias()
        conv = self.nueva(h, "¿cómo están los tests?")
        estado, cuerpo, _ = self.responder(h, conv, "codex")
        self.assertEqual(estado, 200)
        evs = self.eventos(cuerpo)

        self.assertEqual("".join(e["v"] for e in evs if e["t"] == "texto"), "Listo, revisé los tests.")
        self.assertEqual("".join(e["v"] for e in evs if e["t"] == "razonamiento"), "Analizo el módulo.")
        chips = [e["v"] for e in evs if e["t"] == "chip"]
        self.assertEqual(chips, ["Bash: pytest -q", "Archivo: ejemplo.py"])

        self.assertEqual(servidor.USO["codex"], {"tokens": 150, "turnos": 1})
        m = self.ultimo(conv)
        self.assertEqual(m["autor"], "Codex")
        self.assertEqual(m["texto"], "Listo, revisé los tests.")
        self.assertEqual(m["razonamiento"], "Analizo el módulo.")
        self.assertIn("¿cómo están los tests?", (TMP / "codex-prompt.txt").read_text(encoding="utf-8"))

    def test_pasa_modelo_esfuerzo_y_flags_base_por_stdin(self):
        h = self.propias()
        self.pedir("POST", "/config", {"codex_modelo": "gpt-6.2-sol", "codex_esfuerzo": "high"}, h)
        conv = self.nueva(h, "hola")
        self.responder(h, conv, "codex")

        args = (TMP / "codex-args.txt").read_text(encoding="utf-8").splitlines()
        self.assertEqual(args[:4], ["exec", "--json", "--ephemeral", "--skip-git-repo-check"])
        self.assertIn("-C", args)
        self.assertEqual(args[args.index("-C") + 1], str(servidor.TRABAJO))
        self.assertIn("-m", args)
        self.assertEqual(args[args.index("-m") + 1], "gpt-6.2-sol")
        self.assertIn("-c", args)
        self.assertEqual(args[args.index("-c") + 1], 'model_reasoning_effort="high"')
        self.assertIn("--sandbox", args)
        self.assertEqual(args[args.index("--sandbox") + 1], "workspace-write")
        self.assertEqual(args[-1], "-")
        self.assertEqual(self.ultimo(conv)["modelo"], "gpt-6.2-sol · esfuerzo alto")

    def test_acceso_pc_y_permisos_en_ejecucion_y_solo_lectura(self):
        h = self.propias()
        self.pedir("POST", "/config", {"codex_puede_editar": False, "acceso_pc": True}, h)
        self.responder(h, self.nueva(h, "lee"), "codex")
        args = (TMP / "codex-args.txt").read_text(encoding="utf-8").splitlines()
        self.assertEqual(args[args.index("--sandbox") + 1], "read-only")
        self.assertNotIn("--add-dir", args)

        self.pedir("POST", "/config", {"codex_puede_editar": True, "sin_permisos": False, "acceso_pc": True}, h)
        self.responder(h, self.nueva(h, "edita-pc"), "codex")
        args = (TMP / "codex-args.txt").read_text(encoding="utf-8").splitlines()
        self.assertEqual(args[args.index("--sandbox") + 1], "workspace-write")
        self.assertIn("--add-dir", args)
        self.assertEqual(args[args.index("--add-dir") + 1], str(servidor.HOME))

        self.pedir("POST", "/config", {"codex_puede_editar": True, "sin_permisos": True, "acceso_pc": False}, h)
        self.responder(h, self.nueva(h, "edita"), "codex")
        args = (TMP / "codex-args.txt").read_text(encoding="utf-8").splitlines()
        self.assertIn("--dangerously-bypass-approvals-and-sandbox", args)
        self.assertNotIn("--sandbox", args)

    def test_revisor_y_consejo_fuerzan_read_only_incluso_sin_permisos(self):
        h = self.propias()
        self.pedir("POST", "/config", {"codex_puede_editar": True, "sin_permisos": True, "acceso_pc": True}, h)
        conv = self.nueva(h, "opina")
        self.assertEqual(self.pedir("POST", "/ronda", {"ias": ["codex"], "conv": conv, "modo": "consejo"}, h)[0], 200)
        _, cuerpo, _ = self.pedir("GET", f"/ronda/eventos?conv={conv}&desde=0", None, h)
        evs = self.eventos(cuerpo)
        self.assertEqual(evs[-1], {"t": "ronda_fin", "motivo": "fin"})

        args = (TMP / "codex-args.txt").read_text(encoding="utf-8").splitlines()
        self.assertIn("--sandbox", args)
        self.assertEqual(args[args.index("--sandbox") + 1], "read-only")
        self.assertNotIn("--dangerously-bypass-approvals-and-sandbox", args)
        self.assertNotIn("--add-dir", args)


class ErroresCodex(BaseCodex):
    def test_sin_binario_da_aviso_claro(self):
        servidor.CODEX = None
        h = self.propias()
        conv = self.nueva(h, "hola")
        self.responder(h, conv, "codex")
        texto = self.ultimo(conv)["texto"]
        self.assertIn("Codex CLI", texto)
        self.assertIn("codex --version", texto)

    def test_turn_failed_reporta_error(self):
        servidor.CODEX = programa_falso_py(
            "codex-fail",
            """
            import sys
            sys.stdin.read()
            print('{"type":"turn.failed","error":{"message":"cuota agotada"}}', flush=True)
            sys.exit(1)
            """,
        )
        h = self.propias()
        conv = self.nueva(h, "hola")
        self.responder(h, conv, "codex")
        texto = self.ultimo(conv)["texto"]
        self.assertTrue(texto.startswith("⚠️ Codex"))
        self.assertIn("cuota agotada", texto)

    def test_error_transitorio_no_tapa_respuesta_si_termino_bien(self):
        servidor.CODEX = programa_falso_py(
            "codex-rec",
            """
            import sys
            sys.stdin.read()
            print('{"type":"error","message":"Reconnecting... 1/5"}', flush=True)
            print('{"type":"item.completed","item":{"id":"i1","type":"agent_message","text":"Todo bien."}}', flush=True)
            """,
        )
        h = self.propias()
        conv = self.nueva(h, "hola")
        self.responder(h, conv, "codex")
        self.assertEqual(self.ultimo(conv)["texto"], "Todo bien.")


class ConfigEstadoModelosYRoles(BaseCodex):
    def test_esfuerzos_y_modelo_se_validan(self):
        h = self.propias()
        for bueno in ("", "low", "medium", "high", "xhigh", "max", "ultra"):
            self.assertEqual(self.pedir("POST", "/config", {"codex_esfuerzo": bueno}, h)[0], 200, bueno)
        for malo in ("none", "minimal", "turbo"):
            self.assertEqual(self.pedir("POST", "/config", {"codex_esfuerzo": malo}, h)[0], 400, malo)
        self.assertEqual(self.pedir("POST", "/config", {"codex_modelo": "--opcion"}, h)[0], 400)
        self.assertEqual(self.pedir("POST", "/config", {"codex_puede_editar": "si"}, h)[0], 400)

    def test_estado_informa_binario_y_uso_de_codex(self):
        h = self.propias()
        datos = json.loads(self.pedir("GET", "/estado", cabeceras=h)[1])
        self.assertTrue(datos["codex"])
        self.assertIn("codex", datos["uso"])
        servidor.CODEX = None
        datos = json.loads(self.pedir("GET", "/estado", cabeceras=h)[1])
        self.assertFalse(datos["codex"])

    def test_modelos_lee_models_cache_y_filtra_ocultos(self):
        cache = servidor.HOME / ".codex" / "models_cache.json"
        cache.parent.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: cache.unlink(missing_ok=True))
        cache.write_text(json.dumps({
            "models": [
                {"slug": "gpt-reserve", "display_name": "Reserve", "visibility": "hide", "priority": 0},
                {"slug": "gpt-6.2-sol", "display_name": "GPT-6.2-Sol", "description": "Rápido",
                 "visibility": "list", "priority": 1,
                 "supported_reasoning_levels": [{"effort": "low"}, {"effort": "high"}]},
            ]
        }), encoding="utf-8")

        lista = servidor.modelos("codex", refrescar=True)
        self.assertEqual(len(lista), 1)
        self.assertEqual(lista[0]["id"], "gpt-6.2-sol")
        self.assertEqual(lista[0]["nombre"], "GPT-6.2-Sol")
        self.assertEqual(lista[0]["niveles"], ["low", "high"])

    def test_roles_prompt_ronda_y_logo(self):
        self.assertEqual(servidor.roles_de_modo("revisar", ["codex", "claude"]), ["ejecutor", "revisor"])
        self.assertEqual(servidor.roles_de_modo("consejo", ["claude", "codex", "gemini"]),
                         ["consejero", "consejero", "sintesis"])

        msg = [{"autor": "Tú", "texto": "hola", "chips": []}]
        p_codex = servidor.armar_prompt("Codex", {}, msg)
        self.assertIn("Tú eres Codex", p_codex)
        self.assertIn("puedes leer, crear y editar archivos", p_codex)
        for otro in ("Claude", "Gemini", "OpenRouter free"):
            self.assertIn(otro, p_codex)

        self.assertIn("Codex", servidor.armar_prompt("Claude", {}, msg))
        self.assertIn("Codex", servidor.armar_prompt("OpenRouter free", {}, msg))
        self.assertIn("/iconos/ias/codex.svg", servidor.LOGOS_IA)

        h = self.propias()
        conv = self.nueva(h, "hola")
        self.assertEqual(self.pedir("POST", "/ronda", {"ias": ["codex"], "conv": conv}, h)[0], 200)
        self.pedir("GET", f"/ronda/eventos?conv={conv}&desde=0", None, h)


if __name__ == "__main__":
    unittest.main()
