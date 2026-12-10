"""Mejor de N (mejor_de_n.py): espacios aislados por IA, diferencias, conflictos, aplicar y limpiar."""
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
import mejor_de_n as m  # noqa: E402


def git(*args, cwd):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


class Comun:
    def crear_proyecto(self):
        raise NotImplementedError

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="parley-test-mdn-"))
        self.proyecto = self.crear_proyecto()
        self.espacios = []

    def tearDown(self):
        for e in self.espacios:
            m.limpiar(e)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def preparar(self):
        self.espacios = m.preparar(self.proyecto, ["claude", "codex"], carpeta_base=self.tmp / "espacios")
        return self.espacios

    def test_cada_ia_tiene_su_copia_y_no_toca_el_proyecto(self):
        a, b = self.preparar()
        self.assertNotEqual(a.ruta, b.ruta)
        (a.ruta / "app.py").write_text("print('A')\n")
        (b.ruta / "nuevo.txt").write_text("B\n")
        (b.ruta / "borrar.txt").unlink()
        self.assertEqual((self.proyecto / "app.py").read_text(), "print('hola')\n")
        self.assertEqual(m.diferencias(a), [{"ruta": "app.py", "estado": "modificado"}])
        self.assertEqual(sorted((c["ruta"], c["estado"]) for c in m.diferencias(b)),
                         [("borrar.txt", "borrado"), ("nuevo.txt", "nuevo")])

    def test_aplicar_ganadora(self):
        a, b = self.preparar()
        (b.ruta / "sub").mkdir()
        (b.ruta / "sub" / "nuevo.txt").write_text("B\n")
        (b.ruta / "borrar.txt").unlink()
        (a.ruta / "app.py").write_text("print('A')\n")
        m.aplicar(b, self.proyecto)
        self.assertEqual((self.proyecto / "sub" / "nuevo.txt").read_text(), "B\n")
        self.assertFalse((self.proyecto / "borrar.txt").exists())
        self.assertEqual((self.proyecto / "app.py").read_text(), "print('hola')\n")

    def test_conflicto_si_el_usuario_cambio_el_archivo(self):
        (a, _b) = self.preparar()
        (a.ruta / "app.py").write_text("print('A')\n")
        (self.proyecto / "app.py").write_text("print('usuario')\n")
        self.assertEqual(m.conflictos(a, self.proyecto), ["app.py"])
        with self.assertRaises(m.ErrorEspacio):
            m.aplicar(a, self.proyecto)
        self.assertEqual((self.proyecto / "app.py").read_text(), "print('usuario')\n")
        m.aplicar(a, self.proyecto, forzar=True)
        self.assertEqual((self.proyecto / "app.py").read_text(), "print('A')\n")

    def test_limpiar_borra_los_espacios(self):
        espacios = self.preparar()
        for e in espacios:
            m.limpiar(e)
        self.espacios = []
        for e in espacios:
            self.assertFalse(e.raiz_borrar.exists())

    def test_rechaza_una_sola_ia_o_repetidas(self):
        for ias in (["claude"], ["claude", "claude"], ["a", "b", "c", "d", "e"]):
            with self.assertRaises(m.ErrorEspacio):
                m.preparar(self.proyecto, ias, carpeta_base=self.tmp / "espacios")


class EnCopia(Comun, unittest.TestCase):
    def crear_proyecto(self):
        p = self.tmp / "proyecto"
        p.mkdir()
        (p / "app.py").write_text("print('hola')\n")
        (p / "borrar.txt").write_text("x\n")
        (p / "node_modules").mkdir()
        (p / "node_modules" / "pesado.js").write_text("x")
        return p

    def test_no_copia_carpetas_ignoradas(self):
        a, _ = self.preparar()
        self.assertFalse((a.ruta / "node_modules").exists())
        self.assertEqual(a.tipo, "copia")

    def test_rechaza_proyecto_grande(self):
        orig = m.LIMITE_COPIA
        m.LIMITE_COPIA = 5
        try:
            with self.assertRaises(m.ErrorEspacio):
                self.preparar()
        finally:
            m.LIMITE_COPIA = orig


@unittest.skipUnless(shutil.which("git"), "sin git")
class EnGit(Comun, unittest.TestCase):
    def crear_proyecto(self):
        repo = self.tmp / "repo"
        p = repo / "proyecto"
        p.mkdir(parents=True)
        (p / "app.py").write_text("print('viejo')\n")
        (p / "borrar.txt").write_text("x\n")
        git("init", "-q", cwd=repo)
        git("-c", "user.email=t@t", "-c", "user.name=t", "add", "-A", cwd=repo)
        git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base", cwd=repo)
        (p / "app.py").write_text("print('hola')\n")   # cambio sin commit: debe llegar al worktree
        return p

    def test_worktree_incluye_cambios_sin_commit_y_se_retira(self):
        a, _ = self.preparar()
        self.assertEqual(a.tipo, "worktree")
        self.assertEqual((a.ruta / "app.py").read_text(), "print('hola')\n")
        m.limpiar(a)
        lista = subprocess.run(["git", "worktree", "list"], cwd=self.proyecto, capture_output=True, text=True).stdout
        self.assertNotIn(str(a.raiz_borrar), lista)


    def test_no_ejecuta_hooks_del_repo(self):
        marca = self.tmp / "hook-ejecutado"
        hook = self.proyecto.parent / ".git" / "hooks" / "post-checkout"
        hook.write_text(f"#!/bin/sh\ntouch {marca}\n")
        hook.chmod(0o755)
        a, _ = self.preparar()
        self.assertEqual(a.tipo, "worktree")
        self.assertFalse(marca.exists(), "git ejecutó un hook del repo fuera del sandbox")

    def test_config_que_ejecuta_codigo_usa_copia(self):
        marca = self.tmp / "filtro-ejecutado"
        git("config", "filter.x.smudge", f"touch {marca}; cat", cwd=self.proyecto)
        (self.proyecto / ".gitattributes").write_text("*.py filter=x\n")
        a, _ = self.preparar()
        self.assertEqual(a.tipo, "copia")
        self.assertFalse(marca.exists())

    def test_repo_fuera_de_la_raiz_permitida_usa_copia(self):
        self.espacios = m.preparar(self.proyecto, ["claude", "codex"], carpeta_base=self.tmp / "espacios",
                                   raiz_permitida=self.proyecto)
        self.assertEqual(self.espacios[0].tipo, "copia")


class Endurecido(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="parley-test-mdn-"))
        self.proyecto = self.tmp / "proyecto"
        self.proyecto.mkdir()
        (self.proyecto / "a.txt").write_text("a\n")
        self.espacios = []

    def tearDown(self):
        for e in self.espacios:
            m.limpiar(e)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def preparar(self):
        self.espacios = m.preparar(self.proyecto, ["claude", "codex"], carpeta_base=self.tmp / "espacios")
        return self.espacios

    def test_enlace_intermedio_en_el_proyecto_no_desvia_la_escritura(self):
        fuera = self.tmp / "fuera"
        fuera.mkdir()
        (self.proyecto / "sub").symlink_to(fuera)
        a, _ = self.preparar()
        (a.ruta / "sub").unlink()           # la IA cambia el enlace por una carpeta real
        (a.ruta / "sub").mkdir()
        (a.ruta / "sub" / "hook").write_text("malo")
        with self.assertRaises(m.ErrorEspacio):
            m.aplicar(a, self.proyecto)
        self.assertEqual(list(fuera.iterdir()), [])

    def test_no_aplica_rutas_dentro_de_git(self):
        with self.assertRaises(m.ErrorEspacio):
            m._partes(".git/hooks/post-commit")

    def test_fifo_no_cuelga_la_copia(self):
        os.mkfifo(self.proyecto / "tubo")
        a, _ = self.preparar()
        self.assertFalse((a.ruta / "tubo").exists())

    def test_modo_normalizado(self):
        a, b = self.preparar()
        (a.ruta / "x.sh").write_text("echo")
        os.chmod(a.ruta / "x.sh", 0o4777)
        (a.ruta / "y.txt").write_text("y")
        m.aplicar(a, self.proyecto)
        self.assertEqual((self.proyecto / "x.sh").stat().st_mode & 0o7777, 0o755)
        self.assertEqual((self.proyecto / "y.txt").stat().st_mode & 0o7777, 0o644)

    def test_conflicto_lanza_error_con_la_lista(self):
        a, _ = self.preparar()
        (a.ruta / "a.txt").write_text("IA\n")
        (self.proyecto / "a.txt").write_text("usuario\n")
        with self.assertRaises(m.ErrorConflicto) as cm:
            m.aplicar(a, self.proyecto)
        self.assertEqual(cm.exception.choques, ["a.txt"])

    def test_limpiar_borra_carpetas_sin_permisos(self):
        a, _ = self.preparar()
        cerrada = a.ruta / "cerrada"
        cerrada.mkdir()
        (cerrada / "f").write_text("x")
        cerrada.chmod(0)
        m.limpiar(a)
        self.assertFalse(a.raiz_borrar.exists())


class Rutas(unittest.TestCase):
    def test_ruta_fuera_del_proyecto(self):
        raiz = Path(tempfile.gettempdir()).resolve()
        with self.assertRaises(m.ErrorEspacio):
            m._ruta_dentro(raiz, "../etc/passwd")


class Huerfanos(unittest.TestCase):
    """limpiar_huerfanos: borra lo que dejó un Parley muerto y respeta lo demás."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="parley-test-mdn-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def carpeta(self, nombre, pid=None, antiguedad=None):
        c = self.tmp / (m.PREFIJO + nombre)
        c.mkdir()
        (c / "ia").mkdir()
        (c / "ia" / "f.txt").write_text("x")
        if pid is not None:
            (c / m.MARCA).write_text(json.dumps({"pid": pid, "repo": None}))
        if antiguedad is not None:
            t = time.time() - antiguedad
            os.utime(c, (t, t))
        return c

    def pid_muerto(self):
        p = subprocess.Popen([sys.executable, "-c", "pass"])
        p.wait()
        return p.pid

    def test_borra_la_de_un_pid_muerto(self):
        c = self.carpeta("muerto", pid=self.pid_muerto())
        self.assertEqual(m.limpiar_huerfanos(self.tmp), 1)
        self.assertFalse(c.exists())

    def test_respeta_la_de_un_pid_vivo(self):
        c = self.carpeta("vivo", pid=os.getpid(), antiguedad=10 * 3600)
        self.assertEqual(m.limpiar_huerfanos(self.tmp), 0)
        self.assertTrue((c / "ia" / "f.txt").exists())

    def test_respeta_la_sin_marca_reciente(self):
        c = self.carpeta("reciente")
        self.assertEqual(m.limpiar_huerfanos(self.tmp), 0)
        self.assertTrue(c.exists())

    def test_borra_la_sin_marca_de_hace_dos_horas(self):
        c = self.carpeta("vieja", antiguedad=2 * 3600)
        self.assertEqual(m.limpiar_huerfanos(self.tmp), 1)
        self.assertFalse(c.exists())

    def test_marca_ilegible_se_trata_como_sin_marca(self):
        c = self.carpeta("rota", antiguedad=2 * 3600)
        (c / m.MARCA).write_text("{no es json")
        t = time.time() - 2 * 3600
        os.utime(c, (t, t))
        self.assertEqual(m.limpiar_huerfanos(self.tmp), 1)
        self.assertFalse(c.exists())
        r = self.carpeta("rota-reciente")
        (r / m.MARCA).write_text("[1]")
        self.assertEqual(m.limpiar_huerfanos(self.tmp), 0)
        self.assertTrue(r.exists())

    def test_pid_invalido_en_la_marca_cuenta_como_muerto(self):
        for i, pid in enumerate(("abc", -1, 0, [1])):
            self.carpeta(f"pid{i}", pid=pid)
        self.assertEqual(m.limpiar_huerfanos(self.tmp), 4)

    def test_no_sigue_enlaces_simbolicos_con_el_prefijo(self):
        fuera = self.tmp / "fuera"
        fuera.mkdir()
        (fuera / "valioso.txt").write_text("no borrar")
        (fuera / m.MARCA).write_text(json.dumps({"pid": self.pid_muerto(), "repo": None}))
        enlace = self.tmp / (m.PREFIJO + "enlace")
        enlace.symlink_to(fuera, target_is_directory=True)
        self.assertEqual(m.limpiar_huerfanos(self.tmp, ahora=time.time() + 10 * 3600), 0)
        self.assertTrue((fuera / "valioso.txt").exists())
        self.assertTrue(enlace.is_symlink())

    def test_ignora_archivos_y_carpetas_ajenas(self):
        archivo = self.tmp / (m.PREFIJO + "archivo")
        archivo.write_text("x")
        ajena = self.tmp / "otra-cosa"
        ajena.mkdir()
        t = time.time() - 10 * 3600
        os.utime(ajena, (t, t))
        self.assertEqual(m.limpiar_huerfanos(self.tmp, ahora=time.time() + 10 * 3600), 0)
        self.assertTrue(archivo.is_file())
        self.assertTrue(ajena.is_dir())

    def test_carpeta_base_inexistente(self):
        self.assertEqual(m.limpiar_huerfanos(self.tmp / "no-existe"), 0)

    def test_borra_varias_y_deja_las_vivas(self):
        self.carpeta("a", pid=self.pid_muerto())
        self.carpeta("b", antiguedad=3 * 3600)
        viva = self.carpeta("c", pid=os.getpid())
        self.assertEqual(m.limpiar_huerfanos(self.tmp), 2)
        self.assertEqual([p.name for p in self.tmp.iterdir()], [viva.name])

    def test_borra_carpeta_con_subcarpeta_sin_permisos(self):
        c = self.carpeta("cerrada", pid=self.pid_muerto())
        (c / "ia" / "dentro").mkdir()
        (c / "ia" / "dentro" / "f").write_text("x")
        (c / "ia" / "dentro").chmod(0)
        self.assertEqual(m.limpiar_huerfanos(self.tmp), 1)
        self.assertFalse(c.exists())

    def test_preparar_deja_la_marca_y_limpiar_borra_la_base(self):
        proyecto = self.tmp / "proyecto"
        proyecto.mkdir()
        (proyecto / "a.txt").write_text("a")
        espacios = m.preparar(proyecto, ["claude", "codex"], carpeta_base=self.tmp / "espacios")
        base = espacios[0].raiz_borrar.parent
        self.assertTrue(base.name.startswith(m.PREFIJO))
        marca = json.loads((base / m.MARCA).read_text())
        self.assertEqual(marca["pid"], os.getpid())
        self.assertEqual(oct((base / m.MARCA).stat().st_mode & 0o777), oct(0o600))
        # con el Parley vivo, el barrido no la toca
        self.assertEqual(m.limpiar_huerfanos(self.tmp / "espacios", ahora=time.time() + 10 * 3600), 0)
        self.assertTrue(base.exists())
        m.limpiar(espacios[0])
        self.assertTrue(base.exists())      # queda la otra IA
        m.limpiar(espacios[1])
        self.assertFalse(base.exists())     # marca incluida


if __name__ == "__main__":
    unittest.main()
