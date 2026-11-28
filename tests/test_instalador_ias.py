"""Pruebas de diagnóstico local de IAs y entorno (sin gastar tokens ni ejecutar instaladores)."""

import json
import socket
import stat
import sys
import tempfile
import threading
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

import instalador_ias  # noqa: E402


def _script(carpeta: Path, nombre: str, cuerpo: str) -> str:
    p = carpeta / nombre
    p.write_text("#!/bin/sh\n" + cuerpo, encoding="utf-8")
    p.chmod(p.stat().st_mode | stat.S_IEXEC)
    return str(p)


class TestInstaladorIAs(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="parley-diag-"))
        self.home = self.tmp / "home"
        self.bin = self.tmp / "bin"
        self.trabajo = self.tmp / "trabajo"
        self.home.mkdir()
        self.bin.mkdir()
        self.trabajo.mkdir()
        self.claude_ok = _script(
            self.bin,
            "claude-ok",
            'if [ "$1" = "--version" ]; then echo "2.1.332 (Claude Code)"; exit 0; fi\n'
            'if [ "$1" = "auth" ] && [ "$2" = "status" ]; then\n'
            '  echo \'{"loggedIn":true,"authMethod":"claude.ai","planTier":"pro","email":"secreto@ejemplo.com","orgId":"org-123"}\'\n'
            "  exit 0\n"
            "fi\n",
        )
        self.agy_ok = _script(
            self.bin,
            "agy-ok",
            'if [ "$1" = "--version" ]; then echo "1.5.18"; exit 0; fi\n'
            'if [ "$1" = "models" ]; then\n'
            '  echo "Fetching available models..."\n'
            '  echo "gemini-4-hydrogen-high\tGemini 4 Hydrogen (High)"\n'
            "  exit 0\n"
            "fi\n",
        )
        apps = self.home / ".local" / "share" / "applications"
        apps.mkdir(parents=True)
        (apps / "chat-ias-iniciar.desktop").write_text("[Desktop Entry]\nX-Chat-IAs=1\n", encoding="utf-8")
        (apps / "chat-ias-detener.desktop").write_text("[Desktop Entry]\nX-Chat-IAs=1\n", encoding="utf-8")

    def test_todo_listo_sin_fugar_datos_privados(self):
        res = instalador_ias.diagnosticar(
            refrescar=True,
            claude_bin=self.claude_ok,
            agy_bin=self.agy_ok,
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
        self.assertEqual(por_id["omniroute"]["estado"], "opcional")
        self.assertEqual(por_id["menu"]["estado"], "ok")

    def test_claude_faltante_y_sin_sesion(self):
        res = instalador_ias.diagnosticar(
            refrescar=True,
            claude_bin="",
            agy_bin=self.agy_ok,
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

        claude_sin_login = _script(
            self.bin,
            "claude-nologin",
            'if [ "$1" = "--version" ]; then echo "2.1.332"; exit 0; fi\n'
            'echo \'{"loggedIn":false}\'\n',
        )
        res2 = instalador_ias.diagnosticar(
            refrescar=True,
            claude_bin=claude_sin_login,
            agy_bin=self.agy_ok,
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
        agy_nologin = _script(
            self.bin,
            "agy-nologin",
            'if [ "$1" = "--version" ]; then echo "1.5.18"; exit 0; fi\n'
            'echo "Authentication required" >&2\nexit 1\n',
        )
        res = instalador_ias.diagnosticar(
            refrescar=True,
            claude_bin=self.claude_ok,
            agy_bin=agy_nologin,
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
            res = instalador_ias.diagnosticar(
                refrescar=True,
                claude_bin=self.claude_ok,
                agy_bin=self.agy_ok,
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


if __name__ == "__main__":
    unittest.main()
