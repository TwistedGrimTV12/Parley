"""La cola de turnos vive en el servidor: /ronda arranca, /ronda/eventos se puede cortar y reenganchar."""
import json
import sys
import time
import unittest
from unittest.mock import patch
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

    def test_orquestado_entrega_la_tarea_y_publica_el_plan(self):
        h = self.propias()
        conv = self.nueva(h, "Documenta la instalación")
        plan = [{"tarea": "Explicar los requisitos", "depende_de": []}]
        salida = json.dumps({"type": "result", "result": json.dumps(plan)})
        cli = programa_falso_py("planificador", f"print({salida!r})")
        with patch.object(servidor, "CLAUDE", cli):
            estado, cuerpo, _ = self.pedir("POST", "/ronda", {
                "conv": conv, "ias": ["claude", "gemini"], "modo": "orquestado"}, h)
            self.assertEqual(estado, 200, cuerpo)
            self.assertEqual(self.eventos(h, conv)[-1]["motivo"], "fin")
        g = servidor.ronda_de(conv).grafo()
        self.assertEqual([n["rol"] for n in g["nodos"]], ["planificador", "constructor"])
        self.assertEqual(g["nodos"][1]["tarea"], plan[0]["tarea"])
        self.assertIn("Ejecuta esta parte del pedido del usuario: Explicar los requisitos",
                      (TMP / "agy-prompt.txt").read_text())

    def test_auditoria_publica_solo_veredictos_comprobados(self):
        h = self.propias()
        conv = self.nueva(h, "Revisa el cambio")
        plan = json.dumps([{"tarea": "Documentar el cambio", "depende_de": []}])
        servidor.TRABAJO.mkdir(exist_ok=True)
        (servidor.TRABAJO / "fuente.txt").write_text("entrada\nresultado\n")
        informe = {"veredicto": "PASS", "motivo": "La salida está documentada.",
                   "citas": [{"archivo": "fuente.txt", "linea": 2, "texto": "resultado"}]}
        datos = {"conv": conv, "ias": ["claude", "gemini", "codex"], "modo": "auditado"}
        with patch.object(servidor, "responder_claude", return_value=(plan, None, None)), \
             patch.object(servidor, "CODEX", "codex"), \
             patch.object(servidor, "responder_gemini", return_value=("Listo", None, None)), \
             patch.object(servidor, "responder_codex", return_value=(json.dumps(informe), None, None)):
            estado, cuerpo, _ = self.pedir("POST", "/ronda", datos, h)
            self.assertEqual(estado, 200, cuerpo)
            self.assertEqual(self.eventos(h, conv)[-1]["motivo"], "fin")
        auditor = servidor.ronda_de(conv).grafo()["nodos"][-1]
        self.assertEqual(auditor["rol"], "auditor")
        self.assertIn("PASS", auditor["nota"])
        self.assertIn("fuente.txt:2", self.mensajes(conv)[-1][1])
        informe["veredicto"] = "FAIL"
        self.assertTrue(servidor.orquestado.comprobar_auditoria(json.dumps(informe), servidor.TRABAJO).startswith("FAIL"))
        for ruta, linea, texto in [("fuente.txt", 3, "resultado"), ("fuente.txt", 2, "inventado"),
                                   ("../fuente.txt", 2, "resultado"), ("C:/fuente.txt", 1, "entrada")]:
            informe["citas"] = [{"archivo": ruta, "linea": linea, "texto": texto}]
            with self.subTest(ruta=ruta, linea=linea), self.assertRaises(ValueError):
                servidor.orquestado.comprobar_auditoria(json.dumps(informe), servidor.TRABAJO)

    def test_orquestado_rechaza_plan_invalido_antes_de_ejecutar(self):
        h = self.propias()
        conv = self.nueva(h, "Organiza el trabajo")
        datos = {"conv": conv, "ias": ["claude"], "modo": "orquestado"}
        self.assertEqual(self.pedir("POST", "/ronda", datos, h)[0], 400)
        datos["ias"].append("gemini")
        self.assertEqual(self.pedir("POST", "/ronda", datos, h)[0], 200)
        self.assertEqual(self.eventos(h, conv)[-1]["motivo"], "error")  # el CLI falso responde «hola»
        nodos = servidor.ronda_de(conv).grafo()["nodos"]
        self.assertEqual([n["estado"] for n in nodos], ["error", "sin_turno"])
        self.assertIn("JSON", nodos[0]["nota"])

    def test_orquestado_omite_dependientes_y_conserva_tareas_independientes(self):
        plan = [{"tarea": f"Paso {n}", "depende_de": deps}
                for n, deps in enumerate([[], [1], []], 1)]
        r = servidor.Ronda("prueba", ["deepseek", "claude", "gemini", "codex"], "orquestado")
        def turno(conv, ia, emitir, **kw):
            emitir({"t": "fin", "error": ia == "claude", "segundos": 1})
            return {"texto": json.dumps(plan) if ia == "deepseek" else "resultado",
                    "error": ia == "claude", "detenido": False}
        with patch.object(servidor, "correr_turno", side_effect=turno) as correr:
            servidor.ejecutar_ronda(r, {"id": "prueba"})
        self.assertEqual([c.args[1] for c in correr.call_args_list], ["deepseek", "claude", "codex"])
        self.assertEqual([n["estado"] for n in r.grafo()["nodos"]], ["ok", "error", "omitido", "ok"])
        self.assertEqual(r.motivo, "error")
        for deps in ([1], [True], [2], [-1], "1"):
            with self.subTest(deps=deps), self.assertRaises(ValueError):
                servidor.orquestado.leer_plan(json.dumps([{"tarea": "Trabajo", "depende_de": deps}]), 1)

    def test_grafo_de_la_ronda_pide_clave_y_refleja_el_orden(self):
        self.assertEqual(self.pedir("GET", "/ronda/grafo?conv=x")[0], 403)
        h = self.propias()
        self.assertEqual(self.pedir("GET", "/ronda/grafo?conv=no-existe", None, h)[0], 404)
        conv = self.nueva(h, "hola")
        self.assertEqual(self.pedir("POST", "/ronda", {"ias": ["claude", "gemini"], "conv": conv}, h)[0], 200)
        self.eventos(h, conv)      # espera a que termine
        estado, cuerpo, _ = self.pedir("GET", f"/ronda/grafo?conv={conv}", None, h)
        self.assertEqual(estado, 200, cuerpo)
        g = json.loads(cuerpo)
        self.assertFalse(g["activa"])
        self.assertEqual(g["motivo"], "fin")
        self.assertEqual([n["ia"] for n in g["nodos"]], ["claude", "gemini"])
        self.assertEqual([n["estado"] for n in g["nodos"]], ["ok", "ok"])

    def test_grafo_estados_con_eventos_a_mano(self):
        r = servidor.Ronda({"id": "g"}, ["claude", "gemini", "codex"], modo="revisar")
        r.emitir({"t": "turno", "ia": "claude", "n": 0, "de": 3, "rol": "ejecutor"})
        r.emitir({"t": "chip", "tipo": "herramienta", "v": "Bash"})
        g = r.grafo()
        self.assertTrue(g["activa"])
        self.assertEqual([n["estado"] for n in g["nodos"]], ["curso", "espera", "espera"])
        self.assertEqual(g["nodos"][0]["herramientas"], 1)
        r.emitir({"t": "fin", "texto": "x", "modelo": "m", "error": False, "detenido": False, "segundos": 4.5})
        r.emitir({"t": "omitido", "ia": "gemini", "motivo": "No hubo cambios que revisar."})
        r.emitir({"t": "turno", "ia": "codex", "n": 2, "de": 3, "rol": "revisor"})
        r.emitir({"t": "fin", "texto": "⚠️", "modelo": "", "error": True, "detenido": False, "segundos": 1})
        r.terminar("fin")
        n = r.grafo()["nodos"]
        self.assertEqual([x["estado"] for x in n], ["ok", "omitido", "error"])
        self.assertEqual(n[0]["segundos"], 4.5)
        self.assertEqual(n[0]["modelo"], "m")
        self.assertIn("revisar", n[1]["nota"])

    def test_grafo_conserva_cero_y_acumula_tiempo_hasta_el_error(self):
        r = servidor.Ronda({"id": "g"}, ["claude"])
        with patch.object(servidor.time, "monotonic", side_effect=[10, 14, 20, 23]):
            r.emitir({"t": "turno", "n": 0})
            en_curso = r.grafo()["nodos"][0]
            r.emitir({"t": "fin", "segundos": 0})
            self.assertEqual(r.grafo()["nodos"][0]["segundos"], 0)
            r.emitir({"t": "turno", "n": 0, "continuacion": 1})
            r.emitir({"t": "error", "v": "falló el proceso"})
            r.terminar("error")
        self.assertEqual((en_curso["estado"], en_curso["segundos"]), ("curso", 4))
        final = r.grafo()["nodos"][0]
        self.assertEqual((final["estado"], final["segundos"], final["continuaciones"]), ("error", 3, 1))

    def test_grafo_ronda_parada_marca_lo_que_no_llego(self):
        r = servidor.Ronda({"id": "g"}, ["claude", "gemini"])
        r.emitir({"t": "turno", "ia": "claude", "n": 0, "de": 2, "rol": ""})
        r.terminar("parada")
        g = r.grafo()
        self.assertEqual([n["estado"] for n in g["nodos"]], ["detenido", "sin_turno"])
        self.assertEqual(g["motivo"], "parada")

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
