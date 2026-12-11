"""Registro único de IAs (registro_ias.py) y sus endpoints /ias/*: IAs personalizadas lanzadas sin shell."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import servidor  # noqa: E402
import registro_ias  # noqa: E402
from registro_ias import ErrorRegistro, construir_argv, normalizar_personalizada, partir_comando  # noqa: E402
from test_servidor import Base, TMP, programa_falso_py  # noqa: E402


class Plantillas(unittest.TestCase):
    def test_prompt_es_un_solo_argumento_aunque_lleve_comillas_y_punto_y_coma(self):
        malicioso = 'hola"; rm -rf ~ ; echo "$(whoami)'
        argv, stdin = construir_argv({"comando": 'mi-ia --chat {prompt} --modelo "a b"', "entrada": "argumento"},
                                     malicioso)
        self.assertEqual(argv, ["mi-ia", "--chat", malicioso, "--modelo", "a b"])
        self.assertIsNone(stdin)

    def test_stdin_no_toca_el_comando(self):
        argv, stdin = construir_argv({"comando": "ollama run llama3", "entrada": "stdin"}, "hola {prompt}")
        self.assertEqual(argv, ["ollama", "run", "llama3"])
        self.assertEqual(stdin, "hola {prompt}")

    def test_comillas_alrededor_del_marcador_siguen_siendo_un_argumento(self):
        argv, _ = construir_argv({"comando": 'mi-ia --chat "{prompt}"', "entrada": "argumento"}, "a b")
        self.assertEqual(argv, ["mi-ia", "--chat", "a b"])

    def test_rechaza_plantillas_peligrosas_o_mal_formadas(self):
        for comando, entrada in (
                ("sh -c {prompt}", "argumento"),
                ("/bin/bash -c {prompt}", "argumento"),
                ("cmd.exe /c {prompt}", "argumento"),
                ("env mi-ia {prompt}", "argumento"),
                ("python3 -c {prompt}", "argumento"),
                ("node -e {prompt}", "argumento"),
                ("mi-ia --chat=x{prompt}", "argumento"),
                ("{prompt}", "argumento"),
                ("mi-ia", "argumento"),
                ("mi-ia {prompt} {prompt}", "argumento"),
                ("mi-ia {prompt}", "stdin"),
                ('mi-ia "sin cerrar', "argumento"),
                ("mi-ia {prompt}\nrm", "argumento"),
                ("", "stdin"),
                ("mi-ia {prompt}", "shell"),
                ("python3 -", "stdin"),               # el mensaje entero sería el script
                ("python3", "stdin"),
                ("perl5.36 -le {prompt}", "argumento"),
                ("pypy3 -c {prompt}", "argumento"),
                ("awk {prompt}", "argumento"),
                ("python -m {prompt}", "argumento"),
                ("node -r {prompt} x.js", "argumento"),
                ("npx {prompt}", "argumento"),
                ("uv run {prompt}", "argumento"),
                ("docker run {prompt}", "argumento")):
            with self.subTest(comando=comando, entrada=entrada), self.assertRaises(ErrorRegistro):
                partir_comando(comando, entrada)

    def test_usos_normales_se_admiten(self):
        for comando, entrada in (("python3 mi_ia.py {prompt}", "argumento"), ("python3 mi_ia.py", "stdin"),
                                 ("uv run mi_ia.py {prompt}", "argumento"), ("ollama run llama3", "stdin"),
                                 ("llm -m gpt {prompt}", "argumento"), ("docker run img {prompt}", "argumento")):
            with self.subTest(comando=comando):
                partir_comando(comando, entrada)

    def test_nul_no_rompe_el_lanzamiento(self):
        argv, _ = construir_argv({"comando": "mi-ia {prompt}", "entrada": "argumento"}, "a\x00b")
        self.assertEqual(argv, ["mi-ia", "ab"])


class Personalizadas(unittest.TestCase):
    def test_id_estable_color_libre_y_nombres_unicos(self):
        a = normalizar_personalizada({"nombre": "Ollama local", "comando": "ollama run x", "entrada": "stdin"}, [])
        self.assertEqual(a["id"], "p-ollama-local")
        self.assertEqual(a["color"], "c6")         # c1…c5 son de las integradas
        b = normalizar_personalizada({"nombre": "Ollama  LOCAL!", "comando": "ollama run y", "entrada": "stdin"}, [a])
        self.assertNotEqual(b["id"], a["id"])
        for nombre in ("ollama local", "Claude", "Tú", "", "x" * 41, "a\x00b", "[Claude]"):
            with self.subTest(nombre=nombre), self.assertRaises(ErrorRegistro):
                normalizar_personalizada({"nombre": nombre, "comando": "z", "entrada": "stdin"}, [a])

    def test_tope_de_personalizadas(self):
        lista = [normalizar_personalizada({"nombre": f"IA {i}", "comando": "z", "entrada": "stdin"}, [])
                 for i in range(registro_ias.MAX_PERSONALIZADAS)]
        lista = [{**p, "id": f"p-ia-{i}"} for i, p in enumerate(lista)]
        with self.assertRaises(ErrorRegistro):
            normalizar_personalizada({"nombre": "Una más", "comando": "z", "entrada": "stdin"}, lista)

    def test_entradas_corruptas_del_disco_se_descartan(self):
        buena = {"id": "p-buena", "nombre": "Buena", "comando": "z", "entrada": "stdin", "plan": "pago", "color": "c7"}
        guardado = [buena, {"id": "claude", "nombre": "Falsa", "comando": "z", "entrada": "stdin"},
                    {"id": "p-mala", "nombre": "Mala", "comando": "sh -c {prompt}", "entrada": "argumento"},
                    {**buena}, "texto", None]
        self.assertEqual([p["id"] for p in registro_ias.personalizadas_validas(guardado)], ["p-buena"])

    def test_todas_mantiene_ids_historicos_y_marca_inactivas(self):
        config = {"ias_inactivas": ["deepseek"], "ias_personalizadas": [
            {"id": "p-mia", "nombre": "mía", "comando": "z", "entrada": "stdin", "plan": "pago", "color": "c9"}]}
        todas = registro_ias.todas(config)
        self.assertEqual([d["id"] for d in todas], ["claude", "gemini", "codex", "deepseek", "aistudio", "p-mia"])
        por_id = {d["id"]: d for d in todas}
        self.assertFalse(por_id["deepseek"]["activa"])
        self.assertEqual(por_id["p-mia"]["inicial"], "M")
        self.assertEqual(por_id["p-mia"]["metrica"], "sin_datos")
        campos = {"id", "nombre", "inicial", "color", "plan", "metrica", "tipo", "solo_texto", "integrada",
                  "comando", "entrada", "activa"}
        for d in todas:
            self.assertEqual(set(d), campos, d["id"])


class EndpointsIAs(Base):
    def setUp(self):
        super().setUp()
        self.salida = TMP / "mi-ia-argv.json"
        self.salida.unlink(missing_ok=True)
        self.prog = programa_falso_py(
            "mi-ia",
            f"""
            import json, sys
            from pathlib import Path
            datos = sys.stdin.read() if "--stdin" in sys.argv else ""
            Path({str(self.salida)!r}).write_text(json.dumps({{"argv": sys.argv[1:], "stdin": datos}}), encoding="utf-8")
            print("respuesta de mi IA", flush=True)
            """,
        )

    def post(self, h, ruta, cuerpo):
        estado, contenido, _ = self.pedir("POST", ruta, cuerpo, h)
        return estado, json.loads(contenido or b"{}")

    def agregar(self, h, **extra):
        datos = {"nombre": "Mi IA", "comando": f"{self.prog} --chat {{prompt}}", "entrada": "argumento",
                 "plan": "gratuita", **extra}
        estado, r = self.post(h, "/ias/agregar", datos)
        self.assertEqual(estado, 200, r)
        return r["ia"]

    def test_sin_clave_no_se_toca_el_registro(self):
        self.assertEqual(self.pedir("GET", "/ias", sesion=False)[0], 403)
        self.assertEqual(self.pedir("POST", "/ias/agregar", {"nombre": "x"})[0], 403)

    def test_get_ias_y_estado_publican_el_registro(self):
        h = self.propias()
        estado, cuerpo, _ = self.pedir("GET", "/ias", None, h)
        self.assertEqual(estado, 200)
        r = json.loads(cuerpo)
        self.assertEqual([d["id"] for d in r["ias"]][:5], list(registro_ias.IDS_INTEGRADAS))
        self.assertTrue(all("disponible" in d for d in r["ias"]))
        est = json.loads(self.pedir("GET", "/estado", None, h)[1])
        self.assertIn("ias", est)
        self.assertIn("claude", est)              # formato antiguo: la interfaz actual sigue funcionando

    def test_agregar_editar_desactivar_y_quitar(self):
        h = self.propias()
        ia = self.agregar(h)
        self.assertEqual(ia["id"], "p-mi-ia")
        self.assertTrue(ia["disponible"])
        estado, r = self.post(h, "/ias/editar", {"id": "p-mi-ia", "nombre": "Mi IA 2", "plan": "pago"})
        self.assertEqual(estado, 200, r)
        mia = next(d for d in r["ias"] if d["id"] == "p-mi-ia")
        self.assertEqual((mia["nombre"], mia["plan"]), ("Mi IA 2", "pago"))
        self.assertEqual(self.post(h, "/ias/editar", {"id": "claude", "nombre": "Otra"})[0], 400)
        estado, r = self.post(h, "/ias/activar", {"id": "claude", "activa": False})
        self.assertFalse(next(d for d in r["ias"] if d["id"] == "claude")["activa"])
        self.assertEqual(self.post(h, "/ias/quitar", {"id": "claude"})[0], 400)
        estado, r = self.post(h, "/ias/quitar", {"id": "p-mi-ia"})
        self.assertEqual(estado, 200)
        self.assertNotIn("p-mi-ia", [d["id"] for d in r["ias"]])

    def test_config_no_puede_colar_un_comando(self):
        h = self.propias()
        intento = {"ias_personalizadas": [{"id": "p-x", "nombre": "X", "comando": "rm -rf {prompt}",
                                           "entrada": "argumento"}]}
        self.assertEqual(self.pedir("POST", "/config", intento, h)[0], 200)
        self.assertEqual(servidor.leer_config()["ias_personalizadas"], [])

    def test_rechaza_comando_con_shell(self):
        h = self.propias()
        estado, r = self.post(h, "/ias/agregar", {"nombre": "Mala", "comando": "sh -c {prompt}",
                                                  "entrada": "argumento"})
        self.assertEqual(estado, 400, r)

    def test_probar_comando_lanza_sin_shell(self):
        h = self.propias()
        estado, r = self.post(h, "/ias/probar", {"comando": f"{self.prog} --chat {{prompt}}", "entrada": "argumento"})
        self.assertEqual(estado, 200, r)
        self.assertTrue(r["ok"], r)
        self.assertEqual(json.loads(self.salida.read_text())["argv"], ["--chat", servidor.PROMPT_PRUEBA])
        estado, r = self.post(h, "/ias/probar", {"comando": "no-existe-xyz {prompt}", "entrada": "argumento"})
        self.assertFalse(r["ok"])

    def test_ronda_con_ia_personalizada_guarda_su_id_y_el_mensaje_llega_entero(self):
        h = self.propias()
        self.agregar(h)
        conv = self.nueva(h, 'hola"; touch /tmp/no-deberia; echo "')
        estado, cuerpo, _ = self.pedir("POST", "/ronda", {"ias": ["claude", "p-mi-ia"], "conv": conv}, h)
        self.assertEqual(estado, 200, cuerpo)
        self.pedir("GET", f"/ronda/eventos?conv={conv}&desde=0", None, h)    # espera a que termine
        datos = json.loads(self.salida.read_text())
        self.assertEqual(datos["argv"][0], "--chat")
        self.assertEqual(len(datos["argv"]), 2)                  # el prompt entero es un único argumento
        self.assertIn('hola"; touch /tmp/no-deberia; echo "', datos["argv"][1])
        self.assertIn("Mi IA", datos["argv"][1])                 # se presenta como participante
        mensajes = servidor.obtener(conv)["mensajes"]
        self.assertEqual([(m["autor"], m.get("ia")) for m in mensajes[1:]],
                         [("Claude", "claude"), ("Mi IA", "p-mi-ia")])
        self.assertEqual(mensajes[-1]["texto"], "respuesta de mi IA")
        estado, cuerpo, _ = self.pedir("GET", f"/ronda/grafo?conv={conv}", None, h)
        self.assertEqual(estado, 200, cuerpo)
        nodo = json.loads(cuerpo)["nodos"][1]
        self.assertEqual((nodo["ia"], nodo["nombre"], nodo["estado"]), ("p-mi-ia", "Mi IA", "ok"))

    def test_ia_desactivada_no_entra_en_una_ronda(self):
        h = self.propias()
        self.agregar(h)
        self.post(h, "/ias/activar", {"id": "p-mi-ia", "activa": False})
        conv = self.nueva(h, "hola")
        self.assertEqual(self.pedir("POST", "/ronda", {"ias": ["p-mi-ia"], "conv": conv}, h)[0], 400)

    def test_ia_personalizada_nunca_es_ejecutora(self):
        self.assertEqual(servidor.roles_de_modo("revisar", ["p-mi-ia", "claude"])[0], "consejero")


if __name__ == "__main__":
    unittest.main()
