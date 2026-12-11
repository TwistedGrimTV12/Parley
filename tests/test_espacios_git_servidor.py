"""Espacios Git conectados al servidor: rutas /espacio-git, turnos en el worktree, Mejor de N y borrado de chats."""
import itertools
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import servidor  # noqa: E402
from test_servidor import Base, programa_falso_py  # noqa: E402

SIN_GIT = not shutil.which("git")
_IDS = itertools.count(int(time.time() * 1000) % 10**9 + 1_700_000_000_000)


def git(*args, cwd):
    return subprocess.run(["git", *args], cwd=str(cwd), check=True, capture_output=True, text=True).stdout.strip()


@unittest.skipIf(SIN_GIT, "sin git")
class EspacioGitServidor(Base):
    def setUp(self):
        super().setUp()
        self.h = self.propias()
        # estado y carpeta de espacios propios de cada prueba
        self.tmp = Path(tempfile.mkdtemp(prefix="parley-test-egs-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.estado_previo = servidor.ESTADO
        servidor.ESTADO = self.tmp / "estado"
        servidor.ESTADO.mkdir()
        servidor._registro_espacios = None
        self.addCleanup(self._restaurar)
        previo = os.environ.get("CHAT_IAS_ESPACIOS")
        os.environ["CHAT_IAS_ESPACIOS"] = str(self.tmp / "espacios")
        self.addCleanup(lambda: os.environ.pop("CHAT_IAS_ESPACIOS", None) if previo is None
                        else os.environ.__setitem__("CHAT_IAS_ESPACIOS", previo))
        self.proyecto = servidor.TRABAJO / "demo"
        shutil.rmtree(self.proyecto, ignore_errors=True)
        self.proyecto.mkdir(parents=True)
        (self.proyecto / "app.py").write_text("print('hola')\n", encoding="utf-8")
        git("init", "-q", cwd=self.proyecto)
        git("config", "user.name", "Tester", cwd=self.proyecto)
        git("config", "user.email", "t@example.com", cwd=self.proyecto)
        git("add", "-A", cwd=self.proyecto)
        git("commit", "-qm", "inicial", cwd=self.proyecto)
        self.addCleanup(shutil.rmtree, self.proyecto, True)
        self.addCleanup(self._cerrar_espacios)

    def _restaurar(self):
        servidor._registro_espacios = None
        servidor.ESTADO = self.estado_previo

    def _cerrar_espacios(self):
        try:
            for rec in list(servidor.registro_espacios().datos.values()):
                try:
                    servidor.espacios_git.cerrar(rec, borrar_rama=True)
                except Exception:
                    pass
        finally:
            servidor._registro_espacios = None

    # --- utilidades ---
    def post(self, ruta, cuerpo):
        estado, contenido, _ = self.pedir("POST", ruta, cuerpo, self.h)
        return estado, json.loads(contenido or b"{}")

    def get(self, ruta):
        estado, contenido, _ = self.pedir("GET", ruta, None, self.h)
        return estado, json.loads(contenido or b"{}")

    def consultar(self, conv_id):
        """Lo mismo que devuelve GET /espacio-git, sin pasar por HTTP (ver test_get_http_*)."""
        rec = servidor.espacio_de(conv_id)
        return {"espacio": servidor._vista_espacio(rec) if rec else None}

    def diff(self, conv_id, ruta):
        """(código, cuerpo) de lo que respondería GET /espacio-git/diff."""
        try:
            return 200, servidor.diff_espacio_git(conv_id, ruta)
        except servidor.ErrorPeticion as e:
            return e.codigo, {"error": str(e)}

    def conv(self):
        id_ = str(next(_IDS))
        with servidor.candado:
            servidor.conversaciones[id_] = {"id": id_, "creada": time.time(),
                                            "mensajes": [{"autor": "Tú", "texto": "Arregla el login"}]}
        return servidor.conversaciones[id_]

    def crear(self, conv=None, **extra):
        conv = conv or self.conv()
        estado, r = self.post("/espacio-git", {"conv": conv["id"], "proyecto": "demo", **extra})
        self.assertEqual(estado, 200, r)
        return conv, r["espacio"]

    def agregar(self, nombre, codigo):
        prog = programa_falso_py("ia-" + nombre.lower(), codigo)
        estado, r = self.post("/ias/agregar", {"nombre": nombre, "comando": f"{prog} {{prompt}}",
                                               "entrada": "argumento", "plan": "gratuita"})
        self.assertEqual(estado, 200, r)
        ia = r["ia"]["id"]
        self.addCleanup(lambda: self.post("/ias/quitar", {"id": ia}))
        return ia

    def ia_espia(self):
        self.addCleanup((servidor.TRABAJO / "hecho-por-ia.txt").unlink, True)
        return self.agregar("Espia", """
            import os, sys
            from pathlib import Path
            Path("hecho-por-ia.txt").write_text("x", encoding="utf-8")
            print("cwd=" + os.getcwd(), flush=True)
            """)

    # --- rutas ---
    def test_crear_y_consultar(self):
        conv, esp = self.crear(nombre="Arreglar login")
        self.assertRegex(esp["rama"], r"^parley/arreglar-login-[0-9a-f]{6}$")
        self.assertEqual((esp["proyecto"], esp["repo"], esp["existe"]), ("", "demo", True))
        self.assertNotIn("gitdir", esp)
        self.assertNotIn("base", esp)
        self.assertEqual(esp["cambios"], [])
        self.assertEqual(esp["commits"], [])
        self.assertTrue(Path(esp["ruta"]).is_dir())
        self.assertTrue(str(Path(esp["ruta"]).parent).startswith(str(self.tmp / "espacios")))
        # el proyecto del usuario sigue limpio
        self.assertEqual(git("status", "--porcelain", cwd=self.proyecto), "")
        # cambios en el worktree se ven en GET
        (Path(esp["ruta"]) / "app.py").write_text("v2\n")
        (Path(esp["ruta"]) / "nuevo.txt").write_text("n\n")
        r = self.consultar(conv["id"])
        self.assertEqual(r["espacio"]["rama"], esp["rama"])
        self.assertEqual(r["espacio"]["cambios"], [{"ruta": "app.py", "estado": "modificado"},
                                                   {"ruta": "nuevo.txt", "estado": "nuevo"}])
        self.assertEqual(r["espacio"]["commits"], [])
        self.assertEqual((self.proyecto / "app.py").read_text(), "print('hola')\n")
        # el registro se guardó en ESTADO, no en el estado real
        archivo = servidor.ESTADO / "espacios-git.json"
        self.assertIn(conv["id"], json.loads(archivo.read_text()))

    def test_get_sin_espacio(self):
        self.assertEqual(self.consultar(self.conv()["id"]), {"espacio": None})

    def test_get_http_espacio_git(self):
        # GET /espacio-git debe estar en la lista blanca de _get (servidor.py ~4054): hoy da 404 «No existe.»
        conv, esp = self.crear()
        estado, r = self.get(f"/espacio-git?conv={conv['id']}")
        self.assertEqual(estado, 200, r)
        self.assertEqual(r["espacio"]["rama"], esp["rama"])
        self.assertEqual(self.get(f"/espacio-git?conv={self.conv()['id']}"), (200, {"espacio": None}))

    def test_get_http_diff(self):
        conv, esp = self.crear()
        (Path(esp["ruta"]) / "app.py").write_text("v2\n")
        self.assertEqual(self.get(f"/espacio-git/diff?conv={conv['id']}&ruta=app.py"),
                         (200, {"antes": "print('hola')\n", "despues": "v2\n"}))
        self.assertEqual(self.get(f"/espacio-git/diff?conv={conv['id']}&ruta=..%2Fx")[0], 400)

    def test_el_registro_sobrevive_a_un_reinicio(self):
        conv, esp = self.crear()
        servidor._registro_espacios = None      # como arrancar de nuevo
        r = self.consultar(conv["id"])
        self.assertEqual(r["espacio"]["rama"], esp["rama"])

    def test_segundo_post_da_409(self):
        conv, esp = self.crear()
        estado, r = self.post("/espacio-git", {"conv": conv["id"], "proyecto": "demo"})
        self.assertEqual(estado, 409, r)
        self.assertEqual(len(servidor.registro_espacios().datos), 1)
        self.assertEqual(len(git("worktree", "list", cwd=self.proyecto).splitlines()), 2)

    def test_proyecto_invalido_da_400(self):
        (servidor.TRABAJO / ".oculto").mkdir(exist_ok=True)
        self.addCleanup(shutil.rmtree, servidor.TRABAJO / ".oculto", True)
        fuera = self.tmp / "fuera"
        fuera.mkdir()
        conv = self.conv()
        for proyecto in (".oculto", "../", str(fuera), "no-existe", "", None, "demo/../../x", 5):
            with self.subTest(proyecto=proyecto):
                estado, r = self.post("/espacio-git", {"conv": conv["id"], "proyecto": proyecto})
                self.assertEqual(estado, 400, r)
        self.assertEqual(servidor.registro_espacios().datos, {})

    def test_repo_fuera_de_trabajo_da_400(self):
        # carpeta dentro de TRABAJO que no es repo propio: el repo que la contiene está fuera de TRABAJO
        sub = servidor.TRABAJO / "sin-repo"
        sub.mkdir(exist_ok=True)
        self.addCleanup(shutil.rmtree, sub, True)
        estado, r = self.post("/espacio-git", {"conv": self.conv()["id"], "proyecto": "sin-repo"})
        self.assertEqual(estado, 400, r)
        self.assertEqual(servidor.registro_espacios().datos, {})

    def test_conversacion_inexistente_o_ausente(self):
        self.assertEqual(self.post("/espacio-git", {"conv": "1700000000999", "proyecto": "demo"})[0], 404)
        self.assertEqual(self.post("/espacio-git", {"proyecto": "demo"})[0], 400)

    def test_commit(self):
        conv, esp = self.crear()
        (Path(esp["ruta"]) / "app.py").write_text("v2\n")
        mensaje = "Arregla el login\n\nDetalle ñ"
        estado, r = self.post("/espacio-git/commit", {"conv": conv["id"], "mensaje": mensaje})
        self.assertEqual(estado, 200, r)
        self.assertEqual(git("log", "-1", "--format=%B", esp["rama"], cwd=self.proyecto), mensaje)
        self.assertEqual(r["sha"], git("rev-parse", esp["rama"], cwd=self.proyecto))
        self.assertEqual(r["espacio"]["cambios"], [])
        self.assertEqual([c["titulo"] for c in r["espacio"]["commits"]], ["Arregla el login"])
        self.assertNotIn("gitdir", r["espacio"])

    def test_commit_errores(self):
        conv, esp = self.crear()
        self.assertEqual(self.post("/espacio-git/commit", {"conv": conv["id"], "mensaje": "x"})[0], 400)   # sin cambios
        (Path(esp["ruta"]) / "app.py").write_text("v2\n")
        for mensaje in ("", "  ", None, 5, ["x"]):
            with self.subTest(mensaje=mensaje):
                self.assertEqual(self.post("/espacio-git/commit", {"conv": conv["id"], "mensaje": mensaje})[0], 400)
        self.assertEqual(self.post("/espacio-git/commit", {"conv": self.conv()["id"], "mensaje": "x"})[0], 404)

    def test_diff(self):
        conv, esp = self.crear()
        (Path(esp["ruta"]) / "app.py").write_text("v2\n")
        (Path(esp["ruta"]) / "bin.dat").write_bytes(b"\0\0\0")
        c = conv["id"]
        self.assertEqual(self.diff(c, "app.py"),
                         (200, {"antes": "print('hola')\n", "despues": "v2\n"}))
        self.assertEqual(self.diff(c, "bin.dat"),
                         (200, {"binario": True, "tamano_antes": 0, "tamano_despues": 3}))
        for ruta in ("../x", "../../etc/passwd", "sin-cambios.txt", "", ".git/config"):
            with self.subTest(ruta=ruta):
                self.assertEqual(self.diff(c, "{ruta}")[0], 400)
        self.assertEqual(self.diff(self.conv()['id'], "app.py")[0], 404)

    def test_cerrar_vacia_el_registro_y_conserva_la_rama(self):
        conv, esp = self.crear()
        (Path(esp["ruta"]) / "app.py").write_text("v2\n")
        self.post("/espacio-git/commit", {"conv": conv["id"], "mensaje": "trabajo"})
        self.assertEqual(self.post("/espacio-git/cerrar", {"conv": conv["id"]}), (200, {"ok": True}))
        self.assertFalse(Path(esp["ruta"]).exists())
        self.assertEqual(servidor.registro_espacios().datos, {})
        self.assertEqual(json.loads((servidor.ESTADO / "espacios-git.json").read_text()), {})
        self.assertEqual(self.consultar(conv["id"]), {"espacio": None})
        self.assertIn(esp["rama"], git("branch", "--list", cwd=self.proyecto))
        self.assertEqual(self.post("/espacio-git/cerrar", {"conv": conv["id"]})[0], 404)

    def test_cerrar_borrando_la_rama(self):
        conv, esp = self.crear()
        # solo el valor booleano true borra la rama
        self.assertEqual(self.post("/espacio-git/cerrar", {"conv": conv["id"], "borrar_rama": "true"})[0], 200)
        self.assertIn(esp["rama"], git("branch", "--list", cwd=self.proyecto))
        conv2, esp2 = self.crear()
        self.assertEqual(self.post("/espacio-git/cerrar", {"conv": conv2["id"], "borrar_rama": True})[0], 200)
        self.assertEqual(git("branch", "--list", esp2["rama"], cwd=self.proyecto), "")

    def test_cerrar_si_el_worktree_ya_no_esta_basta_con_olvidarlo(self):
        conv, esp = self.crear()
        shutil.rmtree(esp["ruta"])
        r = self.consultar(conv["id"])
        self.assertFalse(r["espacio"]["existe"])
        self.assertEqual(self.post("/espacio-git/cerrar", {"conv": conv["id"]}), (200, {"ok": True}))
        self.assertEqual(servidor.registro_espacios().datos, {})

    def test_commit_con_el_worktree_borrado_da_409(self):
        conv, esp = self.crear()
        shutil.rmtree(esp["ruta"])
        self.assertEqual(self.post("/espacio-git/commit", {"conv": conv["id"], "mensaje": "x"})[0], 409)

    def test_pr_sin_commits_da_400(self):
        conv, _ = self.crear()
        self.assertEqual(self.post("/espacio-git/pr", {"conv": conv["id"], "titulo": "T"})[0], 400)

    # --- turnos ---
    def test_correr_turno_trabaja_en_el_worktree_y_el_prompt_lo_dice(self):
        ia = self.ia_espia()
        conv, esp = self.crear()
        eventos = []
        r = servidor.correr_turno(conv, ia, eventos.append)
        self.assertFalse(r.get("error"), r)
        self.assertIn("cwd=" + str(Path(esp["ruta"]).resolve()), r["texto"])
        self.assertTrue((Path(esp["ruta"]) / "hecho-por-ia.txt").exists())
        self.assertFalse((self.proyecto / "hecho-por-ia.txt").exists())
        self.assertFalse((servidor.TRABAJO / "hecho-por-ia.txt").exists())
        # tras el turno, el contexto vuelve a TRABAJO y el cambio se ve como cambio sin commit
        self.assertEqual(servidor.trabajo_turno(), servidor.TRABAJO)
        self.assertIsNone(servidor._ESPACIO_GIT.get())
        d = self.consultar(conv["id"])
        self.assertIn({"ruta": "hecho-por-ia.txt", "estado": "nuevo"}, d["espacio"]["cambios"])

    def test_prompt_real_de_claude_menciona_el_espacio_git(self):
        from test_servidor import TMP
        archivo = TMP / "claude-prompt.txt"
        archivo.unlink(missing_ok=True)
        conv, esp = self.crear()
        r = servidor.correr_turno(conv, "claude", lambda e: None)
        self.assertFalse(r.get("error"), r)
        prompt = archivo.read_text(encoding="utf-8")
        self.assertIn("ESPACIO GIT", prompt)
        self.assertIn(esp["rama"], prompt)
        self.assertIn(esp["ruta"], prompt)
        archivo.unlink()
        servidor.correr_turno(self.conv(), "claude", lambda e: None)      # otra conversación: sin espacio
        self.assertNotIn("ESPACIO GIT", archivo.read_text(encoding="utf-8"))

    def test_trabajo_turno_y_prompt_dentro_de_correr_turno(self):
        conv, esp = self.crear()
        visto = {}

        def falso(c, ia, salida, *a, **k):
            visto["trabajo"] = servidor.trabajo_turno()
            visto["prompt"] = servidor.armar_prompt("Claude", {}, [{"autor": "Tú", "texto": "hola"}])
            return {"texto": "", "error": False}
        original = servidor._correr_turno
        servidor._correr_turno = falso
        try:
            servidor.correr_turno(conv, "claude", lambda e: None)
        finally:
            servidor._correr_turno = original
        self.assertEqual(visto["trabajo"], Path(esp["ruta"]))
        self.assertIn("ESPACIO GIT", visto["prompt"])
        self.assertIn(esp["rama"], visto["prompt"])
        self.assertNotIn("ESPACIO GIT", servidor.armar_prompt("Claude", {}, [{"autor": "Tú", "texto": "hola"}]))

    def test_conversacion_sin_espacio_sigue_en_trabajo(self):
        ia = self.ia_espia()
        r = servidor.correr_turno(self.conv(), ia, lambda e: None)
        self.assertIn("cwd=" + str(servidor.TRABAJO), r["texto"])

    def test_worktree_borrado_da_error_sin_tocar_trabajo(self):
        ia = self.ia_espia()
        conv, esp = self.crear()
        shutil.rmtree(esp["ruta"])
        antes = sorted(p.name for p in servidor.TRABAJO.iterdir())
        eventos = []
        r = servidor.correr_turno(conv, ia, eventos.append)
        self.assertTrue(r["error"])
        self.assertEqual(r["texto"], "")
        self.assertTrue(any(e.get("t") == "error" and "ya no existe" in e.get("v", "") for e in eventos), eventos)
        self.assertFalse((servidor.TRABAJO / "hecho-por-ia.txt").exists())
        self.assertFalse((self.proyecto / "hecho-por-ia.txt").exists())
        self.assertEqual(sorted(p.name for p in servidor.TRABAJO.iterdir()), antes)
        self.assertFalse(any(m.get("ia") == ia for m in conv["mensajes"]))

    # --- Mejor de N y borrado ---
    def test_mejor_de_n_en_conversacion_con_espacio_da_409(self):
        a = self.agregar("Alfa", 'print("a", flush=True)')
        b = self.agregar("Beta", 'print("b", flush=True)')
        conv, _ = self.crear()
        estado, r = self.post("/mejor-de-n", {"conv": conv["id"], "ias": [a, b], "proyecto": "demo", "texto": "x"})
        self.assertEqual(estado, 409, r)
        self.assertIn("espacio Git", r["error"])
        self.assertEqual(servidor.mejores, {})
        # sin espacio, otra conversación sí puede
        estado, r = self.post("/mejor-de-n", {"conv": self.conv()["id"], "ias": [a, b], "proyecto": "demo", "texto": "x"})
        self.assertEqual(estado, 200, r)
        self.addCleanup(self._descartar_mejores)

    def _descartar_mejores(self):
        fin = time.monotonic() + 20
        while time.monotonic() < fin and any(not r.terminada for r in list(servidor.rondas.values())):
            time.sleep(0.05)
        for id_ in list(servidor.mejores):
            servidor.descartar_mejor_de_n(id_)

    def test_borrar_la_conversacion_cierra_el_espacio_y_conserva_la_rama(self):
        conv, esp = self.crear()
        (Path(esp["ruta"]) / "app.py").write_text("v2\n")
        self.post("/espacio-git/commit", {"conv": conv["id"], "mensaje": "trabajo"})
        estado, r = self.post("/borrar-conversacion", {"id": conv["id"]})
        self.assertEqual(estado, 200, r)
        self.assertFalse(Path(esp["ruta"]).exists())
        self.assertEqual(servidor.registro_espacios().datos, {})
        self.assertIn(esp["rama"], git("branch", "--list", cwd=self.proyecto))
        self.assertEqual(git("log", "-1", "--format=%s", esp["rama"], cwd=self.proyecto), "trabajo")
        self.assertNotIn(conv["id"], servidor.conversaciones)
        self.assertNotIn(esp["ruta"], git("worktree", "list", cwd=self.proyecto))

    def test_borrar_con_cambios_sin_commit_pide_confirmar(self):
        conv, esp = self.crear()
        (Path(esp["ruta"]) / "app.py").write_text("sin commit\n")
        estado, r = self.post("/borrar-conversacion", {"id": conv["id"]})
        self.assertEqual(estado, 409, r)
        self.assertEqual(r.get("codigo"), "cambios_sin_commit")
        self.assertIn(conv["id"], servidor.conversaciones)
        self.assertTrue(Path(esp["ruta"]).is_dir())
        estado, r = self.post("/borrar-conversacion", {"id": conv["id"], "descartar_cambios": True})
        self.assertEqual(estado, 200, r)
        self.assertFalse(Path(esp["ruta"]).exists())

    def test_commit_con_huella_vieja_da_400(self):
        conv, esp = self.crear()
        (Path(esp["ruta"]) / "app.py").write_text("v2\n")
        huella = servidor._vista_espacio(servidor.espacio_de(conv["id"]))["huella"]
        (Path(esp["ruta"]) / "colado.txt").write_text("después de revisar\n")
        estado, r = self.post("/espacio-git/commit", {"conv": conv["id"], "mensaje": "x", "huella": huella})
        self.assertEqual(estado, 400, r)
        self.assertIn("cambiaron", r["error"])
        huella = servidor._vista_espacio(servidor.espacio_de(conv["id"]))["huella"]
        estado, r = self.post("/espacio-git/commit", {"conv": conv["id"], "mensaje": "x", "huella": huella})
        self.assertEqual(estado, 200, r)

    def test_borrar_una_conversacion_sin_espacio_no_toca_los_demas(self):
        conv, esp = self.crear()
        otra = self.conv()
        self.assertEqual(self.post("/borrar-conversacion", {"id": otra["id"]})[0], 200)
        self.assertTrue(Path(esp["ruta"]).is_dir())
        self.assertIn(conv["id"], servidor.registro_espacios().datos)


if __name__ == "__main__":
    unittest.main()
