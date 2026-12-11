"""Espacios Git (espacios_git.py): rama y worktree por conversación, cambios, diff, commit, publicar, cerrar y registro."""
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import espacios_git as eg  # noqa: E402
from mejor_de_n import ErrorEspacio  # noqa: E402

SIN_GIT = not shutil.which("git")


def git(*args, cwd, entrada=None):
    r = subprocess.run(["git", *args], cwd=str(cwd), check=True, capture_output=True, text=True, input=entrada)
    return r.stdout.strip()


def repo_con_commit(ruta: Path, archivos=None):
    ruta.mkdir(parents=True, exist_ok=True)
    git("init", "-q", cwd=ruta)
    git("config", "user.name", "Tester", cwd=ruta)
    git("config", "user.email", "t@example.com", cwd=ruta)
    for nombre, contenido in (archivos or {"app.py": "print('hola')\n", "borrar.txt": "x\n"}).items():
        p = ruta / nombre
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(contenido, encoding="utf-8")
    git("add", "-A", cwd=ruta)
    git("commit", "-qm", "inicial", cwd=ruta)
    return ruta


@unittest.skipIf(SIN_GIT, "sin git")
class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="parley-test-eg-")).resolve()
        self.repo = repo_con_commit(self.tmp / "repo")
        self.carpeta = self.tmp / "espacios"
        self.recs = []

    def tearDown(self):
        for rec in self.recs:
            try:
                eg.cerrar(rec, borrar_rama=True)
            except Exception:
                pass
        # algunos tests dejan carpetas sin permisos
        shutil.rmtree(self.tmp, ignore_errors=True)

    def crear(self, titulo="Mi tarea", conv="1700000000000", proyecto=None, **kw):
        rec = eg.crear(proyecto or self.repo, conv, titulo, carpeta=self.carpeta, **kw)
        self.recs.append(rec)
        return rec

    def ruta(self, rec, rel):
        return Path(rec["ruta"]) / rel


class Crear(Base):
    def test_rama_worktree_y_registro(self):
        rec = self.crear("Arreglar login")
        self.assertRegex(rec["rama"], r"^parley/arreglar-login-[0-9a-f]{6}$")
        self.assertTrue(Path(rec["ruta"]).is_dir())
        self.assertTrue((Path(rec["ruta"]) / "app.py").is_file())
        self.assertEqual(Path(rec["ruta"]).parent, self.carpeta.resolve())
        self.assertEqual(rec["base"], git("rev-parse", "HEAD", cwd=self.repo))
        self.assertEqual(rec["repo"], str(self.repo))
        self.assertEqual(rec["conv"], "1700000000000")
        self.assertEqual(rec["proyecto"], "")
        self.assertFalse(rec["sucio_al_crear"])
        self.assertIsNone(rec["pr_url"])
        gitdir = Path(rec["gitdir"])
        self.assertTrue(gitdir.is_dir())
        self.assertIn((self.repo / ".git").resolve(), gitdir.parents)
        self.assertEqual(git("rev-parse", "--git-dir", cwd=rec["ruta"]), str(gitdir))
        self.assertIn(rec["rama"], git("branch", "--list", "parley/*", cwd=self.repo))
        self.assertTrue(eg.existe(rec))
        self.assertTrue(eg._registro_valido(rec))

    def test_slug_con_acentos_y_enie(self):
        rec = self.crear("Añadir menú rápido ¡ya!")
        self.assertRegex(rec["rama"], r"^parley/anadir-menu-rapido-ya-[0-9a-f]{6}$")

    def test_slug_sin_letras_usa_tarea(self):
        rec = self.crear("¡¿?!")
        self.assertRegex(rec["rama"], r"^parley/tarea-[0-9a-f]{6}$")
        rec2 = self.crear("")
        self.assertRegex(rec2["rama"], r"^parley/tarea-[0-9a-f]{6}$")

    def test_dos_espacios_del_mismo_repo_son_distintos(self):
        a, b = self.crear("x"), self.crear("x")
        self.assertNotEqual(a["rama"], b["rama"])
        self.assertNotEqual(a["ruta"], b["ruta"])

    def test_subcarpeta_del_proyecto(self):
        repo = repo_con_commit(self.tmp / "otro", {"sub/a.txt": "a\n"})
        rec = self.crear("sub", proyecto=repo / "sub")
        self.assertEqual(rec["proyecto"], "sub")
        self.assertEqual(eg.carpeta_ia(rec), Path(rec["ruta"]) / "sub")
        self.assertEqual(eg.carpeta_ia({"ruta": "/x", "proyecto": ""}), Path("/x"))

    def test_sucio_al_crear_con_cambios_seguidos(self):
        (self.repo / "app.py").write_text("cambio sin commit\n")
        rec = self.crear()
        self.assertTrue(rec["sucio_al_crear"])
        # el worktree parte de HEAD, no de los cambios sin commit
        self.assertEqual(self.ruta(rec, "app.py").read_text(), "print('hola')\n")

    def test_archivo_sin_seguir_no_cuenta_como_sucio(self):
        (self.repo / "nuevo.txt").write_text("n")
        self.assertFalse(self.crear()["sucio_al_crear"])

    def test_carpeta_sin_git(self):
        plano = self.tmp / "plano"
        plano.mkdir()
        with self.assertRaisesRegex(ErrorEspacio, "repo Git"):
            eg.crear(plano, "1", "x", carpeta=self.carpeta)

    def test_carpeta_inexistente(self):
        with self.assertRaisesRegex(ErrorEspacio, "no existe"):
            eg.crear(self.tmp / "nada", "1", "x", carpeta=self.carpeta)

    def test_repo_sin_commits(self):
        vacio = self.tmp / "vacio"
        vacio.mkdir()
        git("init", "-q", cwd=vacio)
        with self.assertRaisesRegex(ErrorEspacio, "ningún commit"):
            eg.crear(vacio, "1", "x", carpeta=self.carpeta)
        self.assertEqual(list(self.carpeta.glob("*")) if self.carpeta.exists() else [], [])

    def test_repo_fuera_de_la_raiz_permitida(self):
        raiz = self.tmp / "raiz"
        raiz.mkdir()
        with self.assertRaisesRegex(ErrorEspacio, "fuera de la carpeta de trabajo"):
            eg.crear(self.repo, "1", "x", raiz_permitida=raiz, carpeta=self.carpeta)

    def test_repo_dentro_de_la_raiz_permitida(self):
        rec = self.crear(raiz_permitida=self.tmp)
        self.assertTrue(eg.existe(rec))

    def test_repo_igual_a_la_raiz_permitida(self):
        self.assertTrue(eg.existe(self.crear(raiz_permitida=self.repo)))

    def test_repo_que_ya_es_un_worktree(self):
        rec = self.crear()
        with self.assertRaisesRegex(ErrorEspacio, "worktree|submódulo"):
            eg.crear(rec["ruta"], "2", "x", carpeta=self.carpeta)

    def test_config_peligrosa_se_rechaza(self):
        casos = {
            "core.fsmonitor": "/bin/true",
            "filter.x.clean": "cat",
            "diff.x.textconv": "cat",
            "remote.origin.receivepack": "/bin/true",
        }
        for clave, valor in casos.items():
            with self.subTest(clave=clave):
                repo = repo_con_commit(self.tmp / ("peligro-" + clave.replace(".", "-")))
                git("config", clave, valor, cwd=repo)
                with self.assertRaisesRegex(ErrorEspacio, "configuración del repo"):
                    eg.crear(repo, "1", "x", carpeta=self.carpeta)

    def test_config_inocua_se_acepta(self):
        git("config", "user.signingkey", "nada", cwd=self.repo)
        git("config", "remote.origin.url", "https://github.com/o/r.git", cwd=self.repo)
        self.assertTrue(eg.existe(self.crear()))


class Cambios(Base):
    def test_sin_cambios(self):
        self.assertEqual(eg.cambios(self.crear()), [])

    def test_nuevo_modificado_borrado(self):
        rec = self.crear()
        self.ruta(rec, "app.py").write_text("print('otro')\n")
        self.ruta(rec, "borrar.txt").unlink()
        self.ruta(rec, "nuevo.txt").write_text("n\n")
        self.assertEqual(eg.cambios(rec), [{"ruta": "app.py", "estado": "modificado"},
                                           {"ruta": "borrar.txt", "estado": "borrado"},
                                           {"ruta": "nuevo.txt", "estado": "nuevo"}])

    def test_subcarpetas_nombres_con_espacios_y_acentos(self):
        rec = self.crear()
        for rel in ("a/b/c.txt", "con espacio/hola mundo.txt", "ñandú/canción.md", "sin sub.txt"):
            p = self.ruta(rec, rel)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("x")
        self.assertEqual([c["ruta"] for c in eg.cambios(rec)],
                         sorted(["a/b/c.txt", "con espacio/hola mundo.txt", "ñandú/canción.md", "sin sub.txt"]))
        self.assertTrue(all(c["estado"] == "nuevo" for c in eg.cambios(rec)))

    def test_archivo_nuevo_anadido_al_indice_cuenta_como_nuevo(self):
        rec = self.crear()
        self.ruta(rec, "n.txt").write_text("n")
        git("--git-dir", rec["gitdir"], "--work-tree", rec["ruta"], "add", "n.txt", cwd=rec["ruta"])
        self.assertEqual(eg.cambios(rec), [{"ruta": "n.txt", "estado": "nuevo"}])

    def test_no_usa_el_gitignore_para_ocultar_nada_sin_seguir(self):
        rec = self.crear()
        self.ruta(rec, "x.txt").write_text("x")
        self.assertEqual([c["ruta"] for c in eg.cambios(rec)], ["x.txt"])

    def test_config_peligrosa_anadida_despues_lanza_error(self):
        rec = self.crear()
        git("config", "core.fsmonitor", "/bin/true", cwd=self.repo)
        with self.assertRaises(ErrorEspacio):
            eg.cambios(rec)
        with self.assertRaises(ErrorEspacio):
            eg.commits(rec)
        with self.assertRaises(ErrorEspacio):
            eg.commit(rec, "x")

    def test_config_peligrosa_de_filtro_anadida_despues(self):
        rec = self.crear()
        git("config", "filter.x.clean", "cat", cwd=self.repo)
        with self.assertRaises(ErrorEspacio):
            eg.cambios(rec)


class Diff(Base):
    def test_texto_antes_y_despues(self):
        rec = self.crear()
        self.ruta(rec, "app.py").write_text("print('nuevo')\n")
        self.assertEqual(eg.diff(rec, "app.py"), {"antes": "print('hola')\n", "despues": "print('nuevo')\n"})

    def test_archivo_nuevo_antes_vacio(self):
        rec = self.crear()
        (self.ruta(rec, "d")).mkdir()
        self.ruta(rec, "d/n ñ.txt").write_text("contenido ñ\n")
        self.assertEqual(eg.diff(rec, "d/n ñ.txt"), {"antes": "", "despues": "contenido ñ\n"})

    def test_archivo_borrado_despues_vacio(self):
        rec = self.crear()
        self.ruta(rec, "borrar.txt").unlink()
        self.assertEqual(eg.diff(rec, "borrar.txt"), {"antes": "x\n", "despues": ""})

    def test_binario(self):
        rec = self.crear()
        self.ruta(rec, "b.bin").write_bytes(b"\0\1\2\3\4")
        self.assertEqual(eg.diff(rec, "b.bin"), {"binario": True, "tamano_antes": 0, "tamano_despues": 5})

    def test_binario_modificado_y_no_utf8(self):
        rec = self.crear()
        self.ruta(rec, "app.py").write_bytes(b"\xff\xfe\xfd")
        self.assertEqual(eg.diff(rec, "app.py"),
                         {"binario": True, "tamano_antes": len("print('hola')\n"), "tamano_despues": 3})

    def test_demasiado_grande_se_trata_como_binario(self):
        rec = self.crear()
        self.ruta(rec, "grande.txt").write_text("a" * (eg.LIMITE_DIFF + 1))
        d = eg.diff(rec, "grande.txt")
        self.assertTrue(d["binario"])
        self.assertEqual(d["tamano_despues"], eg.LIMITE_DIFF + 1)

    def test_ruta_sin_cambios(self):
        with self.assertRaisesRegex(ErrorEspacio, "no tiene cambios"):
            eg.diff(self.crear(), "app.py")

    def test_rutas_invalidas(self):
        rec = self.crear()
        for ruta in ("../repo/app.py", "a/../app.py", "/etc/passwd", "", ".git/config", "./app.py", "a//b"):
            with self.subTest(ruta=ruta):
                with self.assertRaises(ErrorEspacio):
                    eg.diff(rec, ruta)

    def test_enlace_a_archivo_fuera_no_se_lee(self):
        rec = self.crear()
        secreto = self.tmp / "secreto.txt"
        secreto.write_text("CLAVE-SECRETA")
        self.ruta(rec, "enlace.txt").symlink_to(secreto)
        self.assertEqual([c["ruta"] for c in eg.cambios(rec)], ["enlace.txt"])
        d = eg.diff(rec, "enlace.txt")
        self.assertNotIn("CLAVE-SECRETA", json.dumps(d))
        self.assertEqual(d["despues"], str(secreto))      # se enseña el destino del enlace, no su contenido
        self.assertIn("enlace simbólico", d["aviso"])

    def test_enlace_a_carpeta_fuera_en_medio_no_se_lee(self):
        rec = self.crear()
        fuera = self.tmp / "fuera"
        fuera.mkdir()
        (fuera / "s.txt").write_text("CLAVE-SECRETA")
        self.ruta(rec, "dir").symlink_to(fuera)
        # git ve «dir» como un enlace; aunque se pida dir/s.txt no figura en los cambios
        with self.assertRaises(ErrorEspacio):
            eg.diff(rec, "dir/s.txt")

    def test_archivo_tracked_cambiado_por_enlace_no_se_lee(self):
        rec = self.crear()
        secreto = self.tmp / "secreto.txt"
        secreto.write_text("CLAVE-SECRETA")
        self.ruta(rec, "app.py").unlink()
        self.ruta(rec, "app.py").symlink_to(secreto)
        d = eg.diff(rec, "app.py")
        self.assertNotIn("CLAVE-SECRETA", json.dumps(d))
        self.assertEqual(d["antes"], "print('hola')\n")


class Commit(Base):
    def test_commit_con_mensaje_exacto_multilinea(self):
        rec = self.crear()
        self.ruta(rec, "app.py").write_text("v2\n")
        (self.ruta(rec, "nuevo")).mkdir()
        self.ruta(rec, "nuevo/sub.txt").write_text("s\n")
        mensaje = "Título del commit\n\nCuerpo con ñ y «comillas»\n- punto uno\n- punto dos"
        sha = eg.commit(rec, "  " + mensaje + "\n\n")
        self.assertRegex(sha, r"^[0-9a-f]{40}$")
        self.assertEqual(git("log", "-1", "--format=%B", sha, cwd=self.repo).strip(), mensaje)
        self.assertEqual(git("rev-parse", rec["rama"], cwd=self.repo), sha)
        self.assertEqual(eg.cambios(rec), [])
        lista = eg.commits(rec)
        self.assertEqual(lista, [{"sha": sha, "titulo": "Título del commit"}])
        # la rama principal del usuario no se movió
        self.assertEqual(git("rev-parse", "HEAD", cwd=self.repo), rec["base"])

    def test_commits_del_mas_nuevo_al_mas_viejo(self):
        rec = self.crear()
        self.assertEqual(eg.commits(rec), [])
        for i in (1, 2, 3):
            self.ruta(rec, "app.py").write_text(f"v{i}\n")
            eg.commit(rec, f"cambio {i}")
        self.assertEqual([c["titulo"] for c in eg.commits(rec)], ["cambio 3", "cambio 2", "cambio 1"])

    def test_commit_incluye_nuevos_y_borrados(self):
        rec = self.crear()
        self.ruta(rec, "borrar.txt").unlink()
        self.ruta(rec, "z.txt").write_text("z")
        eg.commit(rec, "x")
        tree = git("ls-tree", "-r", "--name-only", rec["rama"], cwd=self.repo).splitlines()
        self.assertEqual(sorted(tree), ["app.py", "z.txt"])

    def test_sin_cambios(self):
        with self.assertRaisesRegex(ErrorEspacio, "No hay cambios"):
            eg.commit(self.crear(), "mensaje")

    def test_mensaje_vacio_o_invalido(self):
        rec = self.crear()
        self.ruta(rec, "app.py").write_text("v2\n")
        for msg in ("", "   \n\t", None, "a\0b", "x" * (eg.MAX_MENSAJE + 1)):
            with self.subTest(msg=msg):
                with self.assertRaises(ErrorEspacio):
                    eg.commit(rec, msg)
        self.assertEqual(eg.commits(rec), [])
        self.assertEqual(len(eg.cambios(rec)), 1)

    def test_hook_pre_commit_no_se_ejecuta(self):
        testigo = self.tmp / "testigo-hook"
        for nombre in ("pre-commit", "commit-msg", "post-commit", "prepare-commit-msg", "post-checkout"):
            hook = self.repo / ".git" / "hooks" / nombre
            hook.write_text(f"#!/bin/sh\ntouch {testigo}\n")
            hook.chmod(0o755)
        rec = self.crear()
        self.ruta(rec, "app.py").write_text("v2\n")
        eg.commit(rec, "con hooks")
        self.assertFalse(testigo.exists(), "se ejecutó un hook del repo")
        self.assertEqual(len(eg.commits(rec)), 1)


class Seguridad(Base):
    def atacante(self, rec):
        """Cambia el .git del worktree para que apunte a un gitdir con core.fsmonitor ejecutable."""
        testigo = self.tmp / "testigo-fsmonitor"
        script = self.tmp / "monitor.sh"
        script.write_text(f"#!/bin/sh\ntouch {testigo}\nexit 0\n")
        script.chmod(0o755)
        malo = self.tmp / "malo"
        malo.mkdir()
        git("init", "-q", cwd=malo)
        git("config", "core.fsmonitor", str(script), cwd=malo)
        git("config", "core.hooksPath", str(self.tmp), cwd=malo)
        (malo / ".git" / "HEAD").write_text("ref: refs/heads/master\n")
        (Path(rec["ruta"]) / ".git").write_text(f"gitdir: {malo / '.git'}\n")
        return testigo

    def test_git_del_worktree_manipulado_no_ejecuta_nada(self):
        rec = self.crear()
        testigo = self.atacante(rec)
        self.ruta(rec, "app.py").write_text("v2\n")
        self.assertEqual(eg.cambios(rec), [{"ruta": "app.py", "estado": "modificado"}])
        self.assertFalse(testigo.exists(), "cambios() ejecutó el fsmonitor del atacante")
        sha = eg.commit(rec, "seguro")
        self.assertFalse(testigo.exists(), "commit() ejecutó el fsmonitor del atacante")
        # el commit fue al gitdir real
        self.assertEqual(git("rev-parse", rec["rama"], cwd=self.repo), sha)
        self.assertEqual(eg.commits(rec), [{"sha": sha, "titulo": "seguro"}])
        self.assertFalse(testigo.exists())

    def test_git_manipulado_apuntando_a_otro_repo_no_cambia_el_resultado(self):
        rec = self.crear()
        self.atacante(rec)
        self.ruta(rec, "x.txt").write_text("x")
        self.assertEqual(eg.cambios(rec), [{"ruta": "x.txt", "estado": "nuevo"}])
        self.assertEqual(eg.diff(rec, "x.txt"), {"antes": "", "despues": "x"})

    def test_git_borrado_del_worktree_sigue_funcionando(self):
        rec = self.crear()
        (Path(rec["ruta"]) / ".git").unlink()
        self.ruta(rec, "x.txt").write_text("x")
        self.assertEqual([c["ruta"] for c in eg.cambios(rec)], ["x.txt"])


class Publicar(Base):
    def con_commit(self):
        rec = self.crear()
        self.ruta(rec, "app.py").write_text("v2\n")
        eg.commit(rec, "cambio")
        return rec

    def test_sin_commits(self):
        with self.assertRaisesRegex(ErrorEspacio, "no tiene commits nuevos"):
            eg.publicar(self.crear(), "Título")

    def test_titulo_invalido(self):
        rec = self.con_commit()
        for t in ("", "   ", None, "x" * 301, "a\0b"):
            with self.subTest(t=t):
                with self.assertRaisesRegex(ErrorEspacio, "título"):
                    eg.publicar(rec, t)

    def test_cuerpo_demasiado_largo(self):
        with self.assertRaisesRegex(ErrorEspacio, "demasiado larga"):
            eg.publicar(self.con_commit(), "T", "x" * 20001)

    def test_sin_remoto(self):
        rec = self.con_commit()
        self.assertIsNone(eg.remoto(rec))
        with self.assertRaisesRegex(ErrorEspacio, "remoto"):
            eg.publicar(rec, "Título")

    def test_remoto_file_o_ruta_local_se_rechaza(self):
        destino = self.tmp / "destino.git"
        subprocess.run(["git", "init", "-q", "--bare", str(destino)], check=True)
        for url in (f"file://{destino}", str(destino), "./relativo.git"):
            with self.subTest(url=url):
                rec = self.crear()
                self.ruta(rec, "app.py").write_text("v2\n")
                eg.commit(rec, "cambio")
                if "origin" in git("remote", cwd=self.repo).split():
                    git("remote", "remove", "origin", cwd=self.repo)
                git("remote", "add", "origin", url, cwd=self.repo)
                with self.assertRaisesRegex(ErrorEspacio, "Solo se sube por https o ssh"):
                    eg.publicar(rec, "Título")
                self.assertEqual(git("--git-dir", str(destino), "branch", "--list", cwd=self.tmp), "")

    def test_remoto_ext_se_rechaza(self):
        rec = self.con_commit()
        testigo = self.tmp / "testigo-ext"
        git("remote", "add", "origin", f"ext::sh -c 'touch {testigo}'", cwd=self.repo)
        with self.assertRaises(ErrorEspacio):      # lo frena _protocolo_permitido y, además, git (protocol.allow=never)
            eg.publicar(rec, "Título")
        self.assertFalse(testigo.exists(), "el push ejecutó un comando del remoto ext::")

    def test_protocolo_permitido_rechaza_ext(self):
        self.assertFalse(eg._protocolo_permitido("ext::sh -c id"))

    def test_remoto_devuelve_url_sin_credenciales(self):
        rec = self.crear()
        git("remote", "add", "origin", "https://usuario:ghp_TOKEN@github.com/o/r.git", cwd=self.repo)
        r = eg.remoto(rec)
        self.assertEqual(r, {"nombre": "origin", "url": "https://github.com/o/r.git"})
        self.assertNotIn("TOKEN", json.dumps(r))

    def test_remoto_unico_sin_nombre_origin(self):
        rec = self.crear()
        git("remote", "add", "otro", "https://github.com/o/r.git", cwd=self.repo)
        self.assertEqual(eg.remoto(rec)["nombre"], "otro")
        git("remote", "add", "dos", "https://github.com/o/r2.git", cwd=self.repo)
        self.assertIsNone(eg.remoto(rec))

    def test_repo_github(self):
        casos = {
            "https://github.com/o/r.git": "o/r",
            "https://github.com/o/r": "o/r",
            "https://user:tok@github.com/o/r.git": "o/r",
            "https://github.com/o/r/": "o/r",
            "ssh://git@github.com/o/r.git": "o/r",
            "ssh://git@ssh.github.com:443/o/r.git": "o/r",
            "git@github.com:o/r.git": "o/r",
            "git@github.com:o/r": "o/r",
            "https://GitHub.com/O/R.git": "O/R",
            "https://gitlab.com/o/r.git": None,
            "git@gitlab.com:o/r.git": None,
            "https://github.com.evil.com/o/r.git": None,
            "https://evil.com/github.com/o/r.git": None,
            "ssh://git@bitbucket.org/o/r.git": None,
            "https://github.com/o": None,
            "https://github.com/o/r/extra": None,
            "https://github.com/o/r s": None,
            "/ruta/local/repo.git": None,
            "": None,
        }
        for url, esperado in casos.items():
            with self.subTest(url=url):
                self.assertEqual(eg._repo_github(url), esperado)

    def test_url_publica_quita_usuario_y_token(self):
        self.assertEqual(eg._url_publica("https://u:tok@github.com/o/r.git"), "https://github.com/o/r.git")
        self.assertEqual(eg._url_publica("https://tok@example.com:8443/o/r.git"), "https://example.com:8443/o/r.git")
        self.assertEqual(eg._url_publica("ssh://git@github.com/o/r.git"), "ssh://github.com/o/r.git")
        self.assertEqual(eg._url_publica("git@github.com:o/r.git"), "git@github.com:o/r.git")
        self.assertEqual(eg._url_publica("/ruta/local"), "/ruta/local")

    def test_protocolo_permitido(self):
        for url in ("https://x.com/a/b", "ssh://git@x.com/a/b", "HTTPS://x.com/a", "git@github.com:o/r.git"):
            self.assertTrue(eg._protocolo_permitido(url), url)
        for url in ("file:///tmp/x", "/tmp/x", "./x", "git://x.com/a", "http://x.com/a"):
            self.assertFalse(eg._protocolo_permitido(url), url)


class Cerrar(Base):
    def test_quita_el_worktree_y_conserva_la_rama(self):
        rec = self.crear()
        self.ruta(rec, "app.py").write_text("v2\n")
        eg.commit(rec, "trabajo")
        eg.cerrar(rec)
        self.assertFalse(Path(rec["ruta"]).exists())
        self.assertFalse(eg.existe(rec))
        self.assertNotIn(rec["ruta"], git("worktree", "list", cwd=self.repo))
        self.assertEqual(git("branch", "--list", rec["rama"], cwd=self.repo).lstrip("+* "), rec["rama"])

    def test_borrar_rama(self):
        rec = self.crear()
        self.ruta(rec, "app.py").write_text("v2\n")
        eg.commit(rec, "trabajo")
        eg.cerrar(rec, borrar_rama=True)
        self.assertFalse(Path(rec["ruta"]).exists())
        self.assertEqual(git("branch", "--list", rec["rama"], cwd=self.repo), "")

    def test_cerrar_con_cambios_sin_commit(self):
        rec = self.crear()
        self.ruta(rec, "nuevo.txt").write_text("n")
        eg.cerrar(rec, borrar_rama=True)
        self.assertFalse(Path(rec["ruta"]).exists())

    def test_cerrar_dos_veces_o_con_carpeta_ya_borrada(self):
        rec = self.crear()
        shutil.rmtree(rec["ruta"])
        eg.cerrar(rec, borrar_rama=True)
        eg.cerrar(rec, borrar_rama=True)
        self.assertEqual(git("branch", "--list", rec["rama"], cwd=self.repo), "")
        self.assertNotIn(rec["ruta"], git("worktree", "list", cwd=self.repo))

    def test_no_toca_la_copia_del_usuario(self):
        rec = self.crear()
        (self.repo / "app.py").write_text("del usuario\n")
        eg.cerrar(rec, borrar_rama=True)
        self.assertEqual((self.repo / "app.py").read_text(), "del usuario\n")


class RegistroPrueba(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="parley-test-reg-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.archivo = self.tmp / "estado" / "espacios-git.json"

    def rec(self, conv="1"):
        return {"conv": conv, "repo": "/r", "rama": "parley/x-abc123", "base": "a" * 40, "ruta": "/w", "gitdir": "/r/.git/worktrees/w",
                "proyecto": "", "pr_url": None}

    def test_ida_y_vuelta(self):
        reg = eg.Registro(self.archivo)
        self.assertEqual(reg.datos, {})
        reg.datos["1"] = self.rec("1")
        reg.datos["2"] = {**self.rec("2"), "proyecto": "sub", "sucio_al_crear": True}
        reg.guardar()
        nuevo = eg.Registro(self.archivo)
        self.assertEqual(nuevo.datos, reg.datos)

    @unittest.skipIf(os.name == "nt", "permisos POSIX")
    def test_permisos_0600(self):
        reg = eg.Registro(self.archivo)
        reg.datos["1"] = self.rec()
        reg.guardar()
        self.assertEqual(stat.S_IMODE(self.archivo.stat().st_mode), 0o600)
        reg.guardar()      # sobrescribir mantiene los permisos
        self.assertEqual(stat.S_IMODE(self.archivo.stat().st_mode), 0o600)
        self.assertEqual([p.name for p in self.archivo.parent.iterdir()], ["espacios-git.json"])

    def test_ignora_entradas_invalidas(self):
        self.archivo.parent.mkdir(parents=True)
        bueno = self.rec("1")
        sin_ruta = {k: v for k, v in self.rec("2").items() if k != "ruta"}
        self.archivo.write_text(json.dumps({
            "1": bueno, "2": sin_ruta, "3": "texto", "4": [1], "5": {**self.rec("5"), "gitdir": ""},
            "6": {**self.rec("6"), "rama": 5}, "7": {**self.rec("7"), "proyecto": 3}, "8": None}))
        self.assertEqual(list(eg.Registro(self.archivo).datos), ["1"])

    def test_archivo_corrupto_o_de_otro_tipo(self):
        self.archivo.parent.mkdir(parents=True)
        for contenido in ("{no es json", "[1,2]", "", "null", "\xff"):
            with self.subTest(contenido=contenido):
                self.archivo.write_text(contenido, encoding="utf-8")
                self.assertEqual(eg.Registro(self.archivo).datos, {})

    def test_archivo_inexistente(self):
        self.assertEqual(eg.Registro(self.tmp / "nada.json").datos, {})


class CarpetaPorDefecto(unittest.TestCase):
    def test_variable_de_entorno(self):
        antes = os.environ.get("CHAT_IAS_ESPACIOS")
        os.environ["CHAT_IAS_ESPACIOS"] = "/tmp/esp-prueba"
        try:
            self.assertEqual(eg.carpeta_por_defecto(), Path("/tmp/esp-prueba"))
        finally:
            if antes is None:
                os.environ.pop("CHAT_IAS_ESPACIOS", None)
            else:
                os.environ["CHAT_IAS_ESPACIOS"] = antes

    def test_slug(self):
        self.assertEqual(eg._slug("Ñandú Rápido"), "nandu-rapido")
        self.assertEqual(eg._slug("a" * 100), "a" * 32)
        self.assertEqual(eg._slug("---"), "tarea")
        self.assertEqual(eg._slug(None), "tarea")
        self.assertTrue(re.fullmatch(r"[a-z0-9-]+", eg._slug("¿Qué/hace esto? ..\\x")))


if __name__ == "__main__":
    unittest.main()


class Endurecimiento(Base):
    """Arreglos de la revisión de seguridad de Espacios Git."""

    def test_worktree_config_bloquea(self):
        rec = self.crear()
        (Path(rec["gitdir"]) / "config.worktree").write_text("[filter \"x\"]\n\tclean = false\n")
        with self.assertRaises(ErrorEspacio):
            eg.cambios(rec)

    def test_extensions_worktreeconfig_es_peligrosa(self):
        rec = self.crear()
        git("config", "extensions.worktreeConfig", "true", cwd=self.repo)
        with self.assertRaises(ErrorEspacio):
            eg.cambios(rec)

    def test_enlace_simbolico_se_marca_y_se_ve_su_destino(self):
        rec = self.crear()
        os.symlink("/etc/passwd", self.ruta(rec, "enlace"))
        c = {x["ruta"]: x for x in eg.cambios(rec)}
        self.assertEqual(c["enlace"].get("tipo"), "enlace")
        d = eg.diff(rec, "enlace")
        self.assertEqual(d["despues"], "/etc/passwd")
        self.assertIn("enlace simbólico", d["aviso"])

    def test_repo_anidado_impide_commit(self):
        rec = self.crear()
        repo_con_commit(self.ruta(rec, "otro"))
        c = {x["ruta"]: x for x in eg.cambios(rec)}
        self.assertEqual(c["otro/"].get("tipo"), "repo")
        with self.assertRaisesRegex(ErrorEspacio, "propio repo"):
            eg.commit(rec, "con repo dentro")

    def test_huella_distinta_impide_commit(self):
        rec = self.crear()
        self.ruta(rec, "app.py").write_text("v1\n")
        h = eg.huella(rec, eg.cambios(rec))
        self.ruta(rec, "colado.txt").write_text("tras revisar\n")
        with self.assertRaisesRegex(ErrorEspacio, "cambiaron"):
            eg.commit(rec, "msg", h)
        h = eg.huella(rec, eg.cambios(rec))
        self.assertTrue(eg.commit(rec, "msg", h))

    def test_diff_de_blob_grande_no_lo_carga(self):
        self.repo.joinpath("grande.txt").write_text("a" * (eg.LIMITE_DIFF + 10))
        git("add", "-A", cwd=self.repo)
        git("commit", "-qm", "grande", cwd=self.repo)
        rec = self.crear()
        self.ruta(rec, "grande.txt").write_text("b\n")
        d = eg.diff(rec, "grande.txt")
        self.assertTrue(d["binario"])
        self.assertEqual(d["tamano_antes"], eg.LIMITE_DIFF + 10)

    def test_worktree_bloqueado_sobrevive_a_prune(self):
        rec = self.crear()
        self.assertIn("locked", git("worktree", "list", "--porcelain", cwd=self.repo))
        git("worktree", "prune", cwd=self.repo)
        self.assertTrue(Path(rec["gitdir"]).is_dir())
        eg.cerrar(rec, borrar_rama=True)
        self.recs.remove(rec)
        self.assertFalse(Path(rec["ruta"]).exists())
        self.assertEqual(git("branch", "--list", rec["rama"], cwd=self.repo), "")

    def test_cerrar_no_borra_ruta_ajena(self):
        rec = self.crear()
        ajena = self.tmp / "ajena"
        ajena.mkdir()
        (ajena / "dato").write_text("no tocar")
        falso = dict(rec, ruta=str(ajena))
        eg.cerrar(falso)
        self.assertTrue((ajena / "dato").exists())

    def test_registro_rechaza_rama_y_gitdir_ajenos(self):
        rec = self.crear()
        self.assertTrue(eg._registro_valido(rec))
        self.assertFalse(eg._registro_valido(dict(rec, rama="main")))
        self.assertFalse(eg._registro_valido(dict(rec, gitdir=str(self.tmp))))

    def test_errores_sin_credenciales(self):
        r = subprocess.CompletedProcess([], 1, b"", b"fatal: unable to access 'https://yo:ghp_x@github.com/o/r.git/'")
        self.assertNotIn("ghp_x", str(eg._error_git(r, "git push")))
