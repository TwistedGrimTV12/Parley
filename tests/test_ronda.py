"""La cola de turnos vive en el servidor: /ronda arranca, /ronda/eventos se puede cortar y reenganchar."""
import json
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import os
os.environ.setdefault("CHAT_IAS_SIN_AISLAMIENTO", "1")   # las IAs falsas viven en /tmp, que bwrap oculta; el aislamiento real se prueba en test_aislamiento
import servidor  # noqa: E402
from test_servidor import Base, TMP, programa_falso_py  # noqa: E402


class Rondas(Base):
    def eventos(self, h, conv, desde=0):
        estado, cuerpo, _ = self.pedir("GET", f"/ronda/eventos?conv={conv}&desde={desde}", None, h)
        self.assertEqual(estado, 200, cuerpo)
        return [json.loads(l) for l in cuerpo.decode().splitlines() if l.strip()]

    def test_sin_clave_no_hay_ronda(self):
        self.assertEqual(self.pedir("POST", "/ronda", {"ias": ["claude"]})[0], 403)
        self.assertEqual(self.pedir("GET", "/ronda/eventos?conv=x")[0], 403)

    def test_ias_no_validas(self):
        h = self.propias()
        conv = self.nueva(h, "hola")
        for ias in ([], "claude", ["pepe"], ["claude"] * 7):
            self.assertEqual(self.pedir("POST", "/ronda", {"ias": ias, "conv": conv}, h)[0], 400)
        self.assertEqual(self.pedir("POST", "/ronda", {"ias": ["claude"]}, h)[0], 400)

    def test_rechaza_ias_repetidas_sin_iniciar_ronda(self):
        h = self.propias()
        conv = self.nueva(h, "hola")
        datos = {"ias": ["claude", "gemini", "claude"], "conv": conv}
        estado, cuerpo, _ = self.pedir("POST", "/ronda", datos, h)
        self.assertEqual(estado, 400, cuerpo)
        self.assertIsNone(servidor.ronda_de(conv))

    def test_ronda_completa_en_orden_y_guarda_todo(self):
        h = self.propias()
        conv = self.nueva(h, "hola")
        self.assertEqual(self.pedir("POST", "/ronda", {"ias": ["claude", "gemini"], "conv": conv}, h)[0], 200)
        ev = self.eventos(h, conv)
        self.assertEqual([e["ia"] for e in ev if e["t"] == "turno"], ["claude", "gemini"])
        self.assertEqual(ev[-1], {"t": "ronda_fin", "motivo": "fin"})
        self.assertEqual([a for a, _ in self.mensajes(conv)], ["Tú", "Claude", "Gemini"])

    def test_se_puede_reenganchar_desde_un_indice(self):
        h = self.propias()
        conv = self.nueva(h, "hola")
        self.pedir("POST", "/ronda", {"ias": ["claude"], "conv": conv}, h)
        todo = self.eventos(h, conv)
        resto = self.eventos(h, conv, desde=2)
        self.assertEqual(resto, todo[2:])

    def test_una_pregunta_detiene_la_ronda(self):
        claude_orig = servidor.CLAUDE
        self.addCleanup(setattr, servidor, "CLAUDE", claude_orig)
        servidor.CLAUDE = programa_falso_py(
            "claude-pregunta",
            """
            import sys
            sys.stdin.read()
            print('{"type":"result","result":"❓ ¿Cuál?"}', flush=True)
            """,
        )
        h = self.propias()
        conv = self.nueva(h, "hola")
        self.pedir("POST", "/ronda", {"ias": ["claude", "gemini"], "conv": conv}, h)
        ev = self.eventos(h, conv)
        self.assertEqual(ev[-1]["motivo"], "pregunta")
        self.assertEqual([e["ia"] for e in ev if e["t"] == "turno"], ["claude"])
        self.assertEqual([a for a, _ in self.mensajes(conv)], ["Tú", "Claude"])

    def test_no_se_lanzan_dos_rondas_a_la_vez(self):
        h = self.propias()
        conv = self.nueva(h, "hola")
        self.pedir("POST", "/ronda", {"ias": ["gemini"], "conv": conv}, h)   # agy falso tarda 1,5 s
        self.assertEqual(self.pedir("POST", "/ronda", {"ias": ["claude"], "conv": conv}, h)[0], 409)
        self.eventos(h, conv)

    def test_parar_corta_el_turno_y_cancela_los_siguientes(self):
        h = self.propias()
        conv = self.nueva(h, "hola")
        self.pedir("POST", "/ronda", {"ias": ["gemini", "claude"], "conv": conv}, h)
        time.sleep(0.4)
        self.assertTrue(json.loads(self.pedir("POST", "/parar", {"conv": conv}, h)[1])["parado"])
        ev = self.eventos(h, conv)
        self.assertEqual(ev[-1]["motivo"], "parada")
        self.assertEqual([e["ia"] for e in ev if e["t"] == "turno"], ["gemini"])
        self.assertIn("Detenido", self.mensajes(conv)[-1][1])

    def test_reanudar_informa_de_la_ronda(self):
        h = self.propias()
        conv = self.nueva(h, "hola")
        self.pedir("POST", "/ronda", {"ias": ["gemini"], "conv": conv}, h)
        time.sleep(0.4)
        r = json.loads(self.pedir("POST", "/reanudar", {"id": conv}, h)[1])["ronda"]
        self.assertTrue(r["activa"])
        self.eventos(h, conv)
        r = json.loads(self.pedir("POST", "/reanudar", {"id": conv}, h)[1])["ronda"]
        self.assertFalse(r["activa"])
        self.assertEqual(r["motivo"], "fin")

    def test_ronda_inexistente_da_json_404_no_corta_el_socket(self):
        h = self.propias()
        estado, cuerpo, _ = self.pedir("GET", "/ronda/eventos?conv=nada", None, h)
        self.assertEqual(estado, 404)
        self.assertIn("error", json.loads(cuerpo))
        self.assertEqual(self.pedir("GET", "/ronda/eventos?conv=x&desde=abc", None, h)[0], 400)

    def test_tiempo_por_ia_en_fin_y_en_reanudar(self):
        h = self.propias()
        conv = self.nueva(h, "hola")
        self.pedir("POST", "/ronda", {"ias": ["claude", "gemini"], "conv": conv}, h)
        fines = [e for e in self.eventos(h, conv) if e["t"] == "fin"]
        self.assertTrue(all(e["segundos"] >= 0 for e in fines))
        self.assertEqual(set(fines[-1]["tiempos"]), {"Claude", "Gemini"})
        r = json.loads(self.pedir("POST", "/reanudar", {"id": conv}, h)[1])
        self.assertEqual(r["tiempos"], fines[-1]["tiempos"])
        self.assertGreaterEqual(r["tiempos"]["Gemini"], 1.0)   # el agy falso tarda 1,5 s

    def test_reanudar_tras_guardar_no_repite_el_turno(self):
        """Con el mensaje ya en el historial, `desde` tiene que apuntar después de él (sin duplicar burbuja)."""
        h = self.propias()
        conv = self.nueva(h, "hola")
        self.pedir("POST", "/ronda", {"ias": ["claude", "gemini"], "conv": conv}, h)
        self.eventos(h, conv)
        r = json.loads(self.pedir("POST", "/reanudar", {"id": conv}, h)[1])
        ev = self.eventos(h, conv)
        self.assertEqual(ev[r["ronda"]["desde"]:][-1]["t"], "ronda_fin")
        self.assertNotIn("texto", [e["t"] for e in ev[r["ronda"]["desde"]:]])


class Modos(Base):
    def eventos(self, h, conv):
        estado, cuerpo, _ = self.pedir("GET", f"/ronda/eventos?conv={conv}&desde=0", None, h)
        self.assertEqual(estado, 200, cuerpo)
        return [json.loads(l) for l in cuerpo.decode().splitlines() if l.strip()]

    def test_roles_por_modo(self):
        self.assertEqual(servidor.roles_de_modo("libre", ["claude", "gemini"]), [None, None])
        self.assertEqual(servidor.roles_de_modo("revisar", ["claude"]), [None])
        self.assertEqual(servidor.roles_de_modo("revisar", ["claude", "gemini", "deepseek"]),
                         ["ejecutor", "revisor", "revisor"])
        # OpenRouter free no tiene herramientas: nunca ejecuta
        self.assertEqual(servidor.roles_de_modo("revisar", ["deepseek", "claude"]), ["consejero", "revisor"])
        self.assertEqual(servidor.roles_de_modo("consejo", ["claude", "gemini", "deepseek"]),
                         ["consejero", "consejero", "sintesis"])
        self.assertEqual(servidor.roles_de_modo("consejo", ["claude"]), ["consejero"])

    def test_prompt_lleva_el_rol(self):
        m = [{"autor": "Tú", "texto": "hola", "chips": []}]
        self.assertIn("REVISOR", servidor.armar_prompt("Gemini", {}, m, None, "revisor"))
        self.assertIn("tú ejecutas", servidor.armar_prompt("Claude", {}, m, None, "ejecutor"))
        self.assertNotIn("MODO DE TRABAJO", servidor.armar_prompt("Claude", {}, m))
        # OpenRouter free es solo texto: el rol revisor no le pide leer archivos
        p_or = servidor.armar_prompt("OpenRouter free", {}, m, None, "revisor")
        self.assertIn("REVISOR", p_or)
        self.assertNotIn("lee los archivos", p_or)

    def test_modo_no_valido(self):
        h = self.propias()
        conv = self.nueva(h, "hola")
        self.assertEqual(self.pedir("POST", "/ronda", {"ias": ["claude"], "conv": conv, "modo": "pepe"}, h)[0], 400)

    def test_revisar_sin_cambios_omite_al_revisor(self):
        h = self.propias()
        conv = self.nueva(h, "hola")
        self.assertEqual(self.pedir("POST", "/ronda", {"ias": ["claude", "gemini"], "conv": conv, "modo": "revisar"}, h)[0], 200)
        ev = self.eventos(h, conv)
        self.assertEqual([e["ia"] for e in ev if e["t"] == "turno"], ["claude"])
        self.assertEqual([e["ia"] for e in ev if e["t"] == "omitido"], ["gemini"])
        self.assertEqual(ev[-1], {"t": "ronda_fin", "motivo": "fin"})
        self.assertEqual([a for a, _ in self.mensajes(conv)], ["Tú", "Claude"])
        self.assertEqual(servidor.leer_conversacion(conv)["mensajes"][-1]["rol"], "ejecutor")

    def test_revisar_con_cambios_llama_al_revisor_en_solo_lectura(self):
        log_claude = TMP / "args_claude.txt"
        log_agy = TMP / "args_agy.txt"
        claude_orig, agy_orig = servidor.CLAUDE, servidor.AGY
        self.addCleanup(setattr, servidor, "CLAUDE", claude_orig)
        self.addCleanup(setattr, servidor, "AGY", agy_orig)
        self.addCleanup(lambda: (servidor.TRABAJO / "nuevo_mod.py").unlink(missing_ok=True))
        servidor.CLAUDE = programa_falso_py(
            "claude-crea",
            f"""
            import sys
            from pathlib import Path
            Path({repr(str(log_claude))}).write_text("\\n".join(sys.argv[1:]) + ("\\n" if sys.argv[1:] else ""), encoding="utf-8")
            """
            + """
            sys.stdin.read()
            Path("nuevo_mod.py").write_text("print(1)\\n", encoding="utf-8")
            print('{"type":"result","result":"Creé nuevo_mod.py."}', flush=True)
            """,
        )
        servidor.AGY = programa_falso_py(
            "agy-revisa",
            f"""
            import sys
            from pathlib import Path
            Path({repr(str(log_agy))}).write_text("\\n".join(sys.argv[1:]) + ("\\n" if sys.argv[1:] else ""), encoding="utf-8")
            """
            + """
            sys.stdin.read()
            print('{"event":"result","result":{"status":"SUCCESS","response":"✓ Sin objeciones."}}', flush=True)
            """,
        )
        servidor.ARCHIVO_CONFIG.write_text(json.dumps({"sin_permisos": True}), encoding="utf-8")
        h = self.propias()
        conv = self.nueva(h, "crea nuevo_mod.py")
        self.assertEqual(self.pedir("POST", "/ronda", {"ias": ["claude", "gemini"], "conv": conv, "modo": "revisar"}, h)[0], 200)
        ev = self.eventos(h, conv)
        self.assertEqual([(e["ia"], e["rol"]) for e in ev if e["t"] == "turno"],
                         [("claude", "ejecutor"), ("gemini", "revisor")])
        self.assertEqual([e for e in ev if e["t"] == "omitido"], [])
        args_agy = log_agy.read_text(encoding="utf-8").splitlines()
        self.assertIn("--mode", args_agy)
        self.assertIn("plan", args_agy)
        self.assertNotIn("--dangerously-skip-permissions", args_agy)

    def test_claude_revisor_bloquea_edicion_y_bash_incluso_sin_permisos(self):
        log_claude = TMP / "args_claude_ro.txt"
        claude_orig = servidor.CLAUDE
        self.addCleanup(setattr, servidor, "CLAUDE", claude_orig)
        servidor.CLAUDE = programa_falso_py(
            "claude-ro",
            f"""
            import sys
            from pathlib import Path
            Path({repr(str(log_claude))}).write_text("\\n".join(sys.argv[1:]) + ("\\n" if sys.argv[1:] else ""), encoding="utf-8")
            """
            + """
            sys.stdin.read()
            print('{"type":"result","result":"✓ Sin objeciones."}', flush=True)
            """,
        )
        servidor.ARCHIVO_CONFIG.write_text(json.dumps({"sin_permisos": True}), encoding="utf-8")
        h = self.propias()
        conv = self.nueva(h, "opina")
        self.assertEqual(self.pedir("POST", "/ronda", {"ias": ["claude"], "conv": conv, "modo": "consejo"}, h)[0], 200)
        self.eventos(h, conv)
        args = log_claude.read_text(encoding="utf-8").splitlines()
        self.assertIn("--permission-mode", args)
        self.assertIn("plan", args)
        self.assertIn("--disallowedTools", args)
        self.assertIn("Bash", args)
        self.assertIn("Edit", args)
        self.assertIn("Write", args)
        self.assertNotIn("--dangerously-skip-permissions", args)

    def test_consejo_habla_todo_el_mundo_con_rol(self):
        h = self.propias()
        conv = self.nueva(h, "hola")
        self.pedir("POST", "/ronda", {"ias": ["claude", "gemini"], "conv": conv, "modo": "consejo"}, h)
        ev = self.eventos(h, conv)
        self.assertEqual([(e["ia"], e["rol"]) for e in ev if e["t"] == "turno"],
                         [("claude", "consejero"), ("gemini", "sintesis")])


if __name__ == "__main__":
    unittest.main()
