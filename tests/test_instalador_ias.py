"""Pruebas de diagnóstico local de IAs y entorno (sin gastar tokens ni ejecutar instaladores)."""

import json
import os
import shutil
import socket
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import instalador_ias  # noqa: E402
from utiles_cli_falsa import crear_cli_falsa  # noqa: E402


class TestInstaladorIAs(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="parley-diag-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.home = self.tmp / "home"
        self.bin = self.tmp / "bin"
        self.trabajo = self.tmp / "trabajo"
        self.appdata = self.tmp / "appdata"
        self.localappdata = self.tmp / "localappdata"
        self.home.mkdir()
        self.bin.mkdir()
        self.trabajo.mkdir()
        self.appdata.mkdir()
        self.localappdata.mkdir()
        env_patch = mock.patch.dict(
            os.environ,
            {"APPDATA": str(self.appdata), "LOCALAPPDATA": str(self.localappdata)},
        )
        env_patch.start()
        self.addCleanup(env_patch.stop)
        self.claude_ok = crear_cli_falsa(
            self.bin,
            "claude-ok",
            """
            import sys
            args = sys.argv[1:]
            if args == ["--version"]:
                print("2.1.332 (Claude Code)")
            elif args[:2] == ["auth", "status"]:
                print('{"loggedIn":true,"authMethod":"claude.ai","planTier":"pro","email":"secreto@ejemplo.com","orgId":"org-123"}')
            """,
        )
        self.agy_ok = crear_cli_falsa(
            self.bin,
            "agy-ok",
            """
            import sys
            args = sys.argv[1:]
            if args[:1] == ["--version"]:
                print("1.5.18")
            elif args[:1] == ["models"]:
                print("Fetching available models...")
                print("gemini-4-hydrogen-high\\tGemini 4 Hydrogen (High)")
            """,
        )
        self.codex_ok = crear_cli_falsa(
            self.bin,
            "codex-ok",
            """
            import sys
            args = sys.argv[1:]
            if args[:1] == ["--version"]:
                print("codex-cli 0.172.0")
            elif args[:2] == ["login", "status"]:
                print("Logged in using ChatGPT")
            """,
        )
        apps = self.home / ".local" / "share" / "applications"
        apps.mkdir(parents=True)
        (apps / "chat-ias-iniciar.desktop").write_text("[Desktop Entry]\nX-Chat-IAs=1\n", encoding="utf-8")
        (apps / "chat-ias-detener.desktop").write_text("[Desktop Entry]\nX-Chat-IAs=1\n", encoding="utf-8")
        menu_win = self.appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Parley"
        menu_win.mkdir(parents=True)
        (menu_win / "Parley.lnk").write_bytes(b"LNK")
        (menu_win / "Detener Parley.lnk").write_bytes(b"LNK")

    def test_todo_listo_sin_fugar_datos_privados(self):
        res = instalador_ias.diagnosticar(
            refrescar=True,
            claude_bin=self.claude_ok,
            agy_bin=self.agy_ok,
            codex_bin=self.codex_ok,
            trabajo=self.trabajo,
            home=self.home,
            omniroute_url="http://127.0.0.1:1/v1",
            raiz=RAIZ,
        )
        self.assertTrue(res["todo_esencial_ok"])
        self.assertTrue(res["listo_para_chatear"])
        serializado = json.dumps(res)
        self.assertNotIn("secreto@ejemplo.com", serializado)
        self.assertNotIn("org-123", serializado)
        por_id = {c["id"]: c for c in res["comprobaciones"]}
        self.assertEqual(por_id["claude"]["estado"], "ok")
        self.assertEqual(por_id["gemini"]["estado"], "ok")
        self.assertEqual(por_id["codex"]["estado"], "ok")
        self.assertEqual(por_id["codex"]["version"], "0.172.0")
        self.assertTrue(por_id["codex"]["autenticado"])
        self.assertEqual(por_id["omniroute"]["estado"], "opcional")
        self.assertEqual(por_id["menu"]["estado"], "ok")

    def test_claude_faltante_y_sin_sesion(self):
        res = instalador_ias.diagnosticar(
            refrescar=True,
            claude_bin="",
            agy_bin=self.agy_ok,
            codex_bin=self.codex_ok,
            trabajo=self.trabajo,
            home=self.home,
            omniroute_url="http://127.0.0.1:1/v1",
            raiz=RAIZ,
        )
        self.assertFalse(res["todo_esencial_ok"])
        self.assertTrue(res["listo_para_chatear"])
        claude = next(c for c in res["comprobaciones"] if c["id"] == "claude")
        self.assertEqual(claude["estado"], "error")
        self.assertGreaterEqual(len(claude["pasos_guia"]), 2)

        claude_sin_login = crear_cli_falsa(
            self.bin,
            "claude-nologin",
            """
            import sys
            if sys.argv[1:2] == ["--version"]:
                print("2.1.332")
            else:
                print('{"loggedIn":false}')
            """,
        )
        res2 = instalador_ias.diagnosticar(
            refrescar=True,
            claude_bin=claude_sin_login,
            agy_bin=self.agy_ok,
            codex_bin=self.codex_ok,
            trabajo=self.trabajo,
            home=self.home,
            omniroute_url="http://127.0.0.1:1/v1",
            raiz=RAIZ,
        )
        self.assertFalse(res2["todo_esencial_ok"])
        claude2 = next(c for c in res2["comprobaciones"] if c["id"] == "claude")
        self.assertEqual(claude2["estado"], "aviso")
        self.assertEqual(claude2["pasos_guia"][0]["comando"], "claude auth login")

    def test_agy_sin_sesion_y_trabajo_inexistente(self):
        agy_nologin = crear_cli_falsa(
            self.bin,
            "agy-nologin",
            """
            import sys
            if sys.argv[1:2] == ["--version"]:
                print("1.5.18")
                sys.exit(0)
            print("Authentication required", file=sys.stderr)
            sys.exit(1)
            """,
        )
        res = instalador_ias.diagnosticar(
            refrescar=True,
            claude_bin=self.claude_ok,
            agy_bin=agy_nologin,
            codex_bin=self.codex_ok,
            trabajo=self.tmp / "no-existe",
            home=self.home,
            omniroute_url="http://127.0.0.1:1/v1",
            raiz=RAIZ,
        )
        self.assertFalse(res["todo_esencial_ok"])
        self.assertFalse(res["listo_para_chatear"])
        por_id = {c["id"]: c for c in res["comprobaciones"]}
        self.assertEqual(por_id["gemini"]["estado"], "aviso")
        self.assertEqual(por_id["trabajo"]["estado"], "error")

    def test_codex_faltante_y_sin_sesion_no_bloquean_esencial(self):
        res_sin_bin = instalador_ias.diagnosticar(
            refrescar=True,
            claude_bin=self.claude_ok,
            agy_bin=self.agy_ok,
            codex_bin="",
            trabajo=self.trabajo,
            home=self.home,
            omniroute_url="http://127.0.0.1:1/v1",
            raiz=RAIZ,
        )
        self.assertTrue(res_sin_bin["todo_esencial_ok"])
        self.assertTrue(res_sin_bin["listo_para_chatear"])
        codex_ausente = next(c for c in res_sin_bin["comprobaciones"] if c["id"] == "codex")
        self.assertEqual(codex_ausente["estado"], "opcional")
        self.assertFalse(codex_ausente["esencial"])

        codex_nologin = crear_cli_falsa(
            self.bin,
            "codex-nologin",
            """
            import sys
            args = sys.argv[1:]
            if args[:1] == ["--version"]:
                print("codex-cli 0.172.0")
            elif args[:2] == ["login", "status"]:
                print("Not logged in")
                sys.exit(1)
            """,
        )
        res_sin_login = instalador_ias.diagnosticar(
            refrescar=True,
            claude_bin=self.claude_ok,
            agy_bin=self.agy_ok,
            codex_bin=codex_nologin,
            trabajo=self.trabajo,
            home=self.home,
            omniroute_url="http://127.0.0.1:1/v1",
            raiz=RAIZ,
        )
        self.assertTrue(res_sin_login["todo_esencial_ok"])
        codex_aviso = next(c for c in res_sin_login["comprobaciones"] if c["id"] == "codex")
        self.assertEqual(codex_aviso["estado"], "aviso")
        self.assertFalse(codex_aviso["autenticado"])
        self.assertEqual(codex_aviso["pasos_guia"][0]["comando"], "codex login")

    def test_omniroute_activo_y_menu_faltante_no_bloquea(self):
        home_sin_menu = self.tmp / "home2"
        home_sin_menu.mkdir()
        srv = socket.socket()
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        puerto = srv.getsockname()[1]

        def aceptar():
            try:
                conn, _ = srv.accept()
                conn.close()
            except OSError:
                pass

        hilo = threading.Thread(target=aceptar, daemon=True)
        hilo.start()
        try:
            with mock.patch.dict(os.environ, {"APPDATA": str(self.tmp / "appdata_sin_menu")}):
                res = instalador_ias.diagnosticar(
                    refrescar=True,
                    claude_bin=self.claude_ok,
                    agy_bin=self.agy_ok,
                    codex_bin=self.codex_ok,
                    trabajo=self.trabajo,
                    home=home_sin_menu,
                    omniroute_url=f"http://127.0.0.1:{puerto}/v1",
                    raiz=RAIZ,
                )
        finally:
            srv.close()

        self.assertTrue(res["todo_esencial_ok"])
        por_id = {c["id"]: c for c in res["comprobaciones"]}
        self.assertEqual(por_id["omniroute"]["estado"], "ok")
        self.assertEqual(por_id["menu"]["estado"], "aviso")

    def test_guias_windows_powershell_requisitos_y_refresco_path(self):
        with mock.patch.object(instalador_ias, "_es_windows", return_value=True), \
             mock.patch.object(instalador_ias, "buscar_binario", return_value=None):
            res = instalador_ias.diagnosticar(
                refrescar=True,
                claude_bin="",
                agy_bin="",
                codex_bin="",
                trabajo=self.trabajo,
                home=self.home,
                omniroute_url="http://127.0.0.1:1/v1",
                raiz=RAIZ,
            )
        por_id = {c["id"]: c for c in res["comprobaciones"]}
        pasos_claude = por_id["claude"]["pasos_guia"]
        self.assertIn("PowerShell", pasos_claude[0]["titulo"])
        self.assertTrue(any("Git.Git" in p["comando"] for p in pasos_claude))

        pasos_codex = por_id["codex"]["pasos_guia"]
        self.assertIn("PowerShell", pasos_codex[0]["titulo"])
        self.assertTrue(any("OpenJS.NodeJS.LTS" in p["comando"] for p in pasos_codex))

        pasos_gemini = por_id["gemini"]["pasos_guia"]
        self.assertIn("PowerShell", pasos_gemini[0]["titulo"])
        self.assertTrue(
            any("irm https://antigravity.google/cli/install.ps1 | iex" in p["comando"] for p in pasos_gemini)
        )
        self.assertNotIn("agy --version", json.dumps(pasos_gemini))

        with mock.patch.object(instalador_ias.procesos, "refrescar_path_windows") as ref_path:
            instalador_ias.diagnosticar(
                refrescar=True,
                claude_bin=self.claude_ok,
                agy_bin=self.agy_ok,
                codex_bin=self.codex_ok,
                trabajo=self.trabajo,
                home=self.home,
                omniroute_url="http://127.0.0.1:1/v1",
                raiz=RAIZ,
            )
            ref_path.assert_called_once()


if __name__ == "__main__":
    unittest.main()
