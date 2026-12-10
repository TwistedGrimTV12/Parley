"""Pruebas TDD de portabilidad Windows 11 + Linux (procesos, recursos, instalador_ias y parley.py)."""

import json
import os
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from utiles_cli_falsa import crear_cli_falsa


def _puerto_libre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class TestProcesos(unittest.TestCase):
    def test_kwargs_subproceso_por_sistema(self):
        import procesos

        kw_posix = procesos.kwargs_subproceso(es_windows=False)
        self.assertTrue(kw_posix.get("start_new_session"))
        self.assertNotIn("creationflags", kw_posix)

        kw_win = procesos.kwargs_subproceso(es_windows=True)
        self.assertNotIn("start_new_session", kw_win)
        self.assertGreater(kw_win.get("creationflags", 0), 0)

    def test_matar_arbol_en_posix_mata_proceso_e_hijos(self):
        import procesos

        if os.name == "nt":
            self.skipTest("prueba POSIX")
        with tempfile.TemporaryDirectory(prefix="parley-proc-") as tmp:
            pid_hijo = Path(tmp) / "hijo.pid"
            proc = subprocess.Popen(
                ["sh", "-c", f"sleep 30 & echo $! > {pid_hijo}; wait"],
                **procesos.kwargs_subproceso(es_windows=False),
            )
            try:
                for _ in range(50):
                    if pid_hijo.exists() and pid_hijo.read_text(encoding="utf-8").strip().isdigit():
                        break
                    time.sleep(0.05)
                hijo = int(pid_hijo.read_text(encoding="utf-8").strip())
                procesos.matar_arbol(proc, espera=0.3, bloqueante=True, es_windows=False)
                self.assertIsNotNone(proc.poll())
                # El hijo también debe haber muerto
                vivo = True
                for _ in range(20):
                    try:
                        os.kill(hijo, 0)
                        time.sleep(0.05)
                    except ProcessLookupError:
                        vivo = False
                        break
                self.assertFalse(vivo, f"el proceso hijo {hijo} quedó huérfano")
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()

    def test_matar_arbol_rechaza_pid_invalido_o_mock_sin_llamar_killpg(self):
        """Nunca debe invocar os.killpg(0/1/MagicMock/propio_pgrp): killpg(1, sig) equivale a kill(-1, sig)."""
        import procesos

        mi_pgrp = os.getpgrp() if hasattr(os, "getpgrp") else 999999
        for pid_peligroso in (mock.MagicMock(), 0, 1, -1, True, None, mi_pgrp):
            proc = mock.MagicMock()
            proc.pid = pid_peligroso
            proc.poll.return_value = 0
            with mock.patch.object(procesos.os, "killpg", create=True) as killpg_mock, mock.patch.object(procesos.os, "getpgrp", return_value=mi_pgrp, create=True):
                procesos.matar_arbol(proc, espera=0.01, bloqueante=True, es_windows=False)
            killpg_mock.assert_not_called()

    def test_matar_arbol_en_windows_no_usa_killpg_y_llama_taskkill(self):
        import procesos

        proc = mock.MagicMock()
        proc.pid = 4321
        proc.poll.return_value = None
        proc._parley_job = None

        llamadas = []

        def fake_run(cmd, **kwargs):
            llamadas.append(cmd)
            return mock.MagicMock(returncode=0)

        with mock.patch.object(procesos.subprocess, "run", side_effect=fake_run):
            with mock.patch.object(procesos, "_cerrar_job_windows") as cerrar_job:
                procesos.matar_arbol(proc, espera=0.05, bloqueante=True, es_windows=True)

        cerrar_job.assert_called_once_with(proc)
        proc.terminate.assert_called()
        self.assertTrue(
            any("taskkill" in c[0].lower() and "/T" in c and "/F" in c and "4321" in c for c in llamadas),
            f"esperaba taskkill /T /F /PID 4321, recibí {llamadas}",
        )

    def test_resolver_comando_seguro_evita_cmd_exe_en_windows(self):
        import procesos

        with tempfile.TemporaryDirectory(prefix="parley-win-") as tmp:
            carpeta = Path(tmp)
            # 1. .exe nativo pasa sin cambios
            exe = carpeta / "agy.exe"
            exe.write_bytes(b"MZ")
            self.assertEqual(
                procesos.resolver_comando_seguro([str(exe), "--version"], es_windows=True),
                [str(exe), "--version"],
            )

            # 2. .cmd con .exe hermano se resuelve al .exe hermano
            cmd_con_exe = carpeta / "agy.cmd"
            cmd_con_exe.write_text("@echo off\r\n", encoding="utf-8")
            self.assertEqual(
                procesos.resolver_comando_seguro([str(cmd_con_exe), "-v"], es_windows=True),
                [str(exe), "-v"],
            )

            # 3. Shim npm .cmd se resuelve a [node.exe, script.js]
            js = carpeta / "node_modules" / "@openai" / "codex" / "bin" / "codex.js"
            js.parent.mkdir(parents=True)
            js.write_text("console.log('ok')\n", encoding="utf-8")
            shim = carpeta / "codex.cmd"
            shim.write_text(
                "@ECHO off\r\n"
                "SETLOCAL\r\n"
                '"%_prog%"  "%dp0%\\node_modules\\@openai\\codex\\bin\\codex.js" %*\r\n',
                encoding="utf-8",
            )
            node_exe = str(carpeta / "node.exe")
            res = procesos.resolver_comando_seguro(
                [str(shim), "exec", "--sandbox", "read-only"],
                es_windows=True,
                which=lambda n: node_exe if n in ("node.exe", "node") else None,
            )
            self.assertEqual(res[0], node_exe)
            self.assertEqual(Path(res[1]).resolve(), js.resolve())
            self.assertEqual(res[2:], ["exec", "--sandbox", "read-only"])

            # 4. .bat/.cmd arbitrario sin .exe ni shim npm es rechazado
            mal = carpeta / "raro.bat"
            mal.write_text("@echo off\r\necho hola %*\r\n", encoding="utf-8")
            with self.assertRaises(procesos.ErrorComandoInseguro):
                procesos.resolver_comando_seguro([str(mal), "hola & calc"], es_windows=True)

    def test_buscar_ejecutable_prefiere_exe_en_windows(self):
        import procesos

        with tempfile.TemporaryDirectory(prefix="parley-bin-") as tmp:
            home = Path(tmp) / "home"
            npm = Path(tmp) / "appdata" / "npm"
            local_bin = home / ".local" / "bin"
            npm.mkdir(parents=True)
            local_bin.mkdir(parents=True)
            (npm / "claude.cmd").write_text("@echo off\r\n", encoding="utf-8")
            (local_bin / "claude.exe").write_bytes(b"MZ")
            env = {"PATH": "", "APPDATA": str(Path(tmp) / "appdata"), "LOCALAPPDATA": str(Path(tmp) / "local")}
            encontrado = procesos.buscar_ejecutable("claude", home=home, es_windows=True, env=env)
            self.assertEqual(Path(encontrado), local_bin / "claude.exe")

    def test_buscar_agy_y_codex_en_instalaciones_locales_windows(self):
        import procesos

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            for nombre, rel in (("agy", "agy/bin"), ("codex", "Programs/OpenAI/Codex/bin")):
                with self.subTest(nombre=nombre):
                    exe = base / rel / (nombre + ".exe")
                    exe.parent.mkdir(parents=True)
                    exe.write_bytes(b"MZ")
                    self.assertEqual(procesos.buscar_ejecutable(
                        nombre, home=base / "home", es_windows=True,
                        env={"PATH": "", "LOCALAPPDATA": str(base)},
                    ), str(exe))

    def test_handles_64_bits_no_se_truncan(self):
        import ctypes
        from ctypes import wintypes
        from types import SimpleNamespace
        import procesos
        import parley

        handle = 0x1234567887654321
        cerrados = []
        asignados = []
        # Callbacks C reales: el restype por defecto c_int reproduce el truncamiento.
        crear = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_wchar_p)(lambda a, b: handle)
        abrir = ctypes.CFUNCTYPE(ctypes.c_void_p, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)(lambda a, b, c: handle)
        crear.restype = abrir.restype = ctypes.c_int
        cerrar = ctypes.CFUNCTYPE(wintypes.BOOL, wintypes.HANDLE)(lambda h: cerrados.append(h) or 1)
        asignar = ctypes.CFUNCTYPE(wintypes.BOOL, wintypes.HANDLE, wintypes.HANDLE)(lambda j, p: asignados.append((j, p)) or 1)
        configurar = ctypes.CFUNCTYPE(wintypes.BOOL, wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)(lambda *a: 1)
        def codigo(h, salida):
            salida[0] = 259 if h == handle else 0
            return 1
        consultar = ctypes.CFUNCTYPE(wintypes.BOOL, wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))(codigo)
        kernel = SimpleNamespace(CreateJobObjectW=crear, OpenProcess=abrir,
                                 CloseHandle=cerrar, AssignProcessToJobObject=asignar,
                                 SetInformationJobObject=configurar, GetExitCodeProcess=consultar)
        proc = SimpleNamespace(_handle=handle)
        with mock.patch.object(ctypes, "windll", SimpleNamespace(kernel32=kernel), create=True), mock.patch.object(sys, "platform", "win32"):
            job = procesos.vincular_job_windows(proc, es_windows=True)
            procesos._cerrar_job_windows(proc)
            vivo = parley._pid_windows_vivo(1234)
        self.assertEqual(job, handle)
        self.assertEqual(asignados, [(handle, handle)])
        self.assertEqual(cerrados, [handle, handle])
        self.assertTrue(vivo)

    def test_preparar_stdin_agy_ndjson_soporta_caracteres_especiales_y_largos(self):
        import procesos

        prompt = 'Hola "&calc&" %USERPROFILE%\nLínea 2\n' + ("x" * 20000)
        ndjson = procesos.preparar_stdin_agy(prompt)
        self.assertTrue(ndjson.endswith("\n"))
        self.assertEqual(len(ndjson.splitlines()), 1)
        obj = json.loads(ndjson)
        self.assertEqual(obj["event"], "user")
        self.assertEqual(obj["message"]["content"], prompt)

    def test_matar_arbol_en_windows_real_mata_proceso_e_hijos(self):
        import procesos

        if os.name != "nt":
            self.skipTest("prueba real de Windows (Job Objects)")
        with tempfile.TemporaryDirectory(prefix="parley-winjob-") as tmp:
            pid_hijo = Path(tmp) / "hijo.pid"
            script = (
                "import subprocess, sys, time\n"
                "from pathlib import Path\n"
                "h = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
                f"Path({str(pid_hijo)!r}).write_text(str(h.pid), encoding='utf-8')\n"
                "time.sleep(60)\n"
            )
            proc = subprocess.Popen(
                [sys.executable, "-c", script],
                **procesos.kwargs_subproceso(es_windows=True),
            )
            job = procesos.vincular_job_windows(proc, es_windows=True)
            try:
                self.assertIsNotNone(job, "CreateJobObjectW / AssignProcessToJobObject devolvió None")
                for _ in range(100):
                    if pid_hijo.exists() and pid_hijo.read_text(encoding="utf-8").strip().isdigit():
                        break
                    time.sleep(0.05)
                self.assertTrue(pid_hijo.exists(), "el subproceso hijo no escribió su PID")
                hijo = int(pid_hijo.read_text(encoding="utf-8").strip())
                procesos.matar_arbol(proc, espera=1.0, bloqueante=True, es_windows=True)
                self.assertIsNotNone(proc.poll(), "el proceso padre siguió vivo tras matar_arbol")
                import parley

                vivo = True
                for _ in range(40):
                    if not parley._pid_windows_vivo(hijo):
                        vivo = False
                        break
                    time.sleep(0.05)
                self.assertFalse(vivo, f"el hijo {hijo} sobrevivió al cierre del Job Object")
            finally:
                if proc.poll() is None:
                    procesos.matar_arbol(proc, espera=0.5, bloqueante=True, es_windows=True)


class TestRecursosWindows(unittest.TestCase):
    def test_memoria_windows_usa_global_memory_status(self):
        import recursos

        with mock.patch.object(recursos, "_es_windows", return_value=True):
            with mock.patch.object(recursos, "_memoria_windows_mb", return_value=4096):
                self.assertEqual(recursos.memoria_disponible_mb(), 4096)

    def test_prefijo_prioridad_vacio_en_windows_y_creationflags_por_perfil(self):
        import recursos

        with mock.patch.object(recursos, "_es_windows", return_value=True):
            with mock.patch.object(recursos.shutil, "which", return_value="C:/msys64/usr/bin/nice.exe"):
                self.assertEqual(recursos.prefijo_prioridad("ligero"), [])
            self.assertEqual(recursos.creationflags_prioridad("ligero", es_windows=True), 0x00000040)
            self.assertEqual(recursos.creationflags_prioridad("normal", es_windows=True), 0x00004000)
            self.assertEqual(recursos.creationflags_prioridad("sin_limites", es_windows=True), 0)
        self.assertEqual(recursos.creationflags_prioridad("ligero", es_windows=False), 0)


class TestInstaladorWindows(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "requiere PowerShell de Windows")
    def test_busqueda_python_continua_tras_candidato_invalido(self):
        import base64
        script = r"""
$ErrorActionPreference = 'Stop'
$tokens = $null; $errores = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile('__SCRIPT__', [ref]$tokens, [ref]$errores)
if ($errores.Count) { throw 'Error de sintaxis en instalar.ps1' }
$funcion = $ast.Find({ param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $n.Name -eq 'Find-Python310' }, $true)
Invoke-Expression $funcion.Extent.Text
function Get-Command {
    param($Name, [switch]$All, $CommandType, $ErrorAction)
    if ($Name -eq 'py') { return }
    $malo = [pscustomobject]@{Source='C:\parley-inexistente\python.exe'}
    $bueno = [pscustomobject]@{Source='__PYTHON__'}
    if ($All) { return @($malo, $bueno) }
    return $malo
}
$resultado = Find-Python310
if ($resultado -ne '__PYTHON__') { throw "Python incorrecto: $resultado" }
Write-Output 'OK'
""".replace("__SCRIPT__", str(RAIZ / "instalar.ps1").replace("'", "''")).replace("__PYTHON__", sys.executable.replace("'", "''"))
        encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
        r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded], capture_output=True, timeout=20)
        self.assertEqual(r.returncode, 0, repr(r.stderr))
        self.assertIn(b"OK", r.stdout)

    def test_guias_no_recomiendan_curl_pipe_bash_en_ningun_sistema(self):
        import instalador_ias

        with tempfile.TemporaryDirectory(prefix="parley-inst-") as tmp:
            home = Path(tmp) / "home"
            home.mkdir()
            for es_win in (False, True):
                with mock.patch.object(instalador_ias, "_es_windows", return_value=es_win):
                    res = instalador_ias.diagnosticar(
                        refrescar=True,
                        claude_bin="",
                        agy_bin="",
                        codex_bin="",
                        trabajo=Path(tmp) / "no-existe",
                        home=home,
                        omniroute_url="http://127.0.0.1:1/v1",
                        raiz=RAIZ,
                    )
                texto = json.dumps(res)
                self.assertNotIn("| bash", texto)
                self.assertNotIn("| sh", texto)

    def test_diagnostico_windows_detecta_menu_y_credencial_agy(self):
        import instalador_ias

        with tempfile.TemporaryDirectory(prefix="parley-win-diag-") as tmp:
            base = Path(tmp)
            home = base / "home"
            appdata = base / "AppData" / "Roaming"
            trabajo = base / "trabajo"
            home.mkdir()
            trabajo.mkdir()
            menu_dir = appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Parley"
            menu_dir.mkdir(parents=True)
            (menu_dir / "Parley.lnk").write_bytes(b"LNK")
            (menu_dir / "Detener Parley.lnk").write_bytes(b"LNK")
            cred = appdata / "antigravity" / "credential-user-scope"
            cred.parent.mkdir(parents=True)
            cred.write_text("token", encoding="utf-8")

            with mock.patch.dict(os.environ, {"APPDATA": str(appdata)}):
                with mock.patch.object(instalador_ias, "_es_windows", return_value=True):
                    self.assertTrue(instalador_ias._tiene_credencial_agy(home))
                    res = instalador_ias.diagnosticar(
                        refrescar=True,
                        claude_bin="",
                        agy_bin="",
                        codex_bin="",
                        trabajo=trabajo,
                        home=home,
                        omniroute_url="http://127.0.0.1:1/v1",
                        raiz=RAIZ,
                    )
            por_id = {c["id"]: c for c in res["comprobaciones"]}
            self.assertEqual(por_id["menu"]["estado"], "ok")
            self.assertIn("instalar.ps1", json.dumps(por_id["menu"]))


class TestSalidaWindows(unittest.TestCase):
    def test_main_emite_utf8_aunque_el_pipe_use_cp1252(self):
        import io
        import parley
        salida = io.BytesIO()
        with io.TextIOWrapper(salida, encoding="cp1252") as stream:
            with mock.patch.object(parley.sys, "stdout", stream), mock.patch.object(parley.procesos, "es_windows", return_value=True), mock.patch.object(parley, "estado_cmd", side_effect=lambda: print("Diagnóstico 日本語")):
                parley.main(["estado"])
                stream.flush()
                self.assertEqual(salida.getvalue().decode("utf-8").strip(), "Diagnóstico 日本語")


class TestLanzadorMultiplataforma(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="parley-py-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        (self.tmp / "home").mkdir()
        bin_ = self.tmp / "bin"
        bin_.mkdir()
        self.abiertas = self.tmp / "navegador.txt"
        navegador = crear_cli_falsa(bin_, "navegador-falso", (
            "import sys\n"
            f"with open({str(self.abiertas)!r}, 'a', encoding='utf-8') as f:\n"
            "    f.write(sys.argv[1] + '\\n')\n"
        ))
        path_env = str(bin_) + os.pathsep + os.environ.get("PATH", "")
        self.puerto = _puerto_libre()
        self.env = dict(
            os.environ,
            HOME=str(self.tmp / "home"),
            USERPROFILE=str(self.tmp / "home"),
            PATH=path_env,
            CHAT_IAS_PUERTO=str(self.puerto),
            CHAT_IAS_ESTADO=str(self.tmp / "estado"),
            CHAT_IAS_TRABAJO=str(self.tmp / "trabajo"),
            CHAT_IAS_NAVEGADOR=str(navegador),
            CHAT_IAS_SIN_AVISOS="1",
            CHAT_IAS_CONVERSACIONES=str(self.tmp / "conversaciones"),
        )
        self.url = f"http://127.0.0.1:{self.puerto}/"

    def tearDown(self):
        self.correr("detener")

    def correr(self, orden: str):
        return subprocess.run(
            [sys.executable, str(RAIZ / "parley.py"), orden],
            env=self.env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
        )

    def responde(self) -> bool:
        try:
            return urllib.request.urlopen(self.url + 'salud', timeout=1).status == 200
        except OSError:
            return False

    def comprobar_enlaces(self, abiertos) -> None:
        """Cada enlace abierto lleva un nonce de un solo uso, nunca el secreto de acceso.key."""
        secreto = (self.tmp / 'estado' / 'acceso.key').read_text(encoding="utf-8").strip()
        nonces = []
        for a in abiertos:
            self.assertTrue(a.startswith(f"{self.url}?t="), a)
            self.assertNotIn(secreto, a)
            nonce = a.split("?t=", 1)[1]
            self.assertTrue(nonce, a)
            nonces.append(nonce)
        self.assertEqual(len(set(nonces)), len(nonces))

    def esperar_navegador(self, veces: int):
        for _ in range(50):
            if self.abiertas.exists() and len(self.abiertas.read_text(encoding="utf-8").split()) >= veces:
                break
            time.sleep(0.1)
        return self.abiertas.read_text(encoding="utf-8").split() if self.abiertas.exists() else []

    def test_ciclo_iniciar_estado_detener_y_permisos_estado(self):
        r = self.correr("iniciar")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(self.responde())
        self.comprobar_enlaces(self.esperar_navegador(1))
        self.assertIn("En marcha", self.correr("estado").stdout)
        if os.name != "nt":
            modo_estado = stat.S_IMODE((self.tmp / "estado").stat().st_mode)
            self.assertEqual(modo_estado, 0o700)

        # Segundo iniciar reutiliza servidor existente
        r2 = self.correr("iniciar")
        self.assertEqual(r2.returncode, 0)
        self.comprobar_enlaces(self.esperar_navegador(2))

        # Detener apaga y libera puerto
        r3 = self.correr("detener")
        self.assertEqual(r3.returncode, 0, r3.stdout + r3.stderr)
        self.assertFalse(self.responde())
        self.assertIn("Apagado", self.correr("estado").stdout)

    def test_puerto_ocupado_falla_sin_abrir_navegador(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", self.puerto))
            s.listen()
            r = self.correr("iniciar")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("ocupado", r.stdout + r.stderr)
        self.assertFalse(self.abiertas.exists())

    def test_diagnostico_imprime_estado(self):
        r = self.correr("diagnostico")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("Python 3", r.stdout)


class TestPrimerUsoWindowsHelpers(unittest.TestCase):
    def test_refrescar_path_windows_une_y_expande_sin_duplicados(self):
        import procesos

        env = {
            "PATH": r"C:\Windows\System32;C:\Tools",
            "LOCALAPPDATA": r"C:\Users\Ana\AppData\Local",
            "USERPROFILE": r"C:\Users\Ana",
        }
        nuevo = procesos.refrescar_path_windows(
            env=env,
            _leer_registro=lambda: [
                r"C:\Program Files\nodejs;C:\windows\system32",
                r"%LOCALAPPDATA%\Programs\claude;%USERPROFILE%\.local\bin",
            ],
        )
        self.assertEqual(
            nuevo,
            r"C:\Program Files\nodejs;C:\windows\system32;"
            r"C:\Users\Ana\AppData\Local\Programs\claude;C:\Users\Ana\.local\bin;C:\Tools",
        )
        self.assertEqual(env["PATH"], nuevo)

    @unittest.skipIf(sys.platform == "win32", "prueba comportamiento no-op fuera de Windows")
    def test_refrescar_path_windows_noop_en_linux(self):
        import procesos

        env = {"PATH": "/usr/bin:/bin"}
        self.assertEqual(procesos.refrescar_path_windows(env=env), "/usr/bin:/bin")

    def test_avisar_windows_solo_muestra_messagebox_sin_consola(self):
        import parley

        with mock.patch.object(parley.procesos, "es_windows", return_value=True):
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("CHAT_IAS_SIN_AVISOS", None)
                with mock.patch.object(parley, "_sin_consola_windows", return_value=True), \
                     mock.patch.object(parley, "_mostrar_aviso_windows") as mb:
                    parley._avisar("Fallo de arranque", error=True)
                    mb.assert_called_once_with("Fallo de arranque", error=True)

                with mock.patch.object(parley, "_sin_consola_windows", return_value=False), \
                     mock.patch.object(parley, "_mostrar_aviso_windows") as mb:
                    parley._avisar("Solo consola", error=True)
                    mb.assert_not_called()

            with mock.patch.dict(os.environ, {"CHAT_IAS_SIN_AVISOS": "1"}):
                with mock.patch.object(parley, "_sin_consola_windows", return_value=True), \
                     mock.patch.object(parley, "_mostrar_aviso_windows") as mb:
                    parley._avisar("Silenciado", error=True)
                    mb.assert_not_called()

    def test_enlace_caduca_a_120s_y_servidor_es_coherente(self):
        import parley
        import servidor

        self.assertEqual(parley.ENLACE_VIDA, 120)
        self.assertEqual(servidor.NONCE_VIDA, 120)
        self.assertGreater(servidor.NONCE_BARRIDO, servidor.NONCE_VIDA)
        with tempfile.TemporaryDirectory(prefix="parley-enlace-") as tmp:
            estado = Path(tmp)
            antes = int(time.time())
            url = parley._enlace("http://127.0.0.1:8765/", estado)
            despues = int(time.time())
            nonce = url.split("?t=", 1)[1]
            caduca = int((estado / f"enlace-{nonce}").read_text(encoding="utf-8").strip())
            self.assertGreaterEqual(caduca, antes + 120)
            self.assertLessEqual(caduca, despues + 120)


if __name__ == "__main__":
    unittest.main()
