"""Prueba real del relevo tras actualizar: solo en Windows (en el resto reiniciar_servidor usa execv)."""
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

CARPETA = Path(__file__).resolve().parent.parent


def _puerto_libre():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _salud(puerto):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{puerto}/salud", timeout=2) as r:
            return r.status == 200
    except OSError:
        return False


@unittest.skipUnless(sys.platform == "win32", "el relevo con proceso nuevo solo se usa en Windows")
class RelevoWindows(unittest.TestCase):
    def test_relevo_toma_el_puerto_y_escribe_en_servidor_log(self):
        puerto = _puerto_libre()
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            estado = Path(tmp) / "estado"
            env = {**os.environ, "CHAT_IAS_PUERTO": str(puerto), "CHAT_IAS_ESTADO": str(estado),
                   "CHAT_IAS_TRABAJO": str(Path(tmp) / "trabajo"), "CHAT_IAS_SIN_AVISOS": "1"}
            # El proceso "viejo" ocupa el puerto y se reinicia como lo hace la actualización,
            # pero sin consola ni salida heredada: el caso que fallaba.
            viejo = subprocess.Popen(
                [sys.executable, "-c",
                 "import servidor; s = servidor.abrir_servidor_http(); servidor.reiniciar_servidor()"],
                cwd=str(CARPETA), env=env, stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            pid_nuevo = None
            try:
                viejo.wait(timeout=30)
                limite = time.monotonic() + 40
                while time.monotonic() < limite and not _salud(puerto):
                    time.sleep(0.5)
                self.assertTrue(_salud(puerto), "el relevo no abrió el puerto")
                log = (estado / "servidor.log").read_text(encoding="utf-8", errors="replace")
                self.assertIn("Parley", log)
                pid_nuevo = int((estado / "servidor.pid").read_text(encoding="utf-8").strip())
                self.assertNotEqual(pid_nuevo, viejo.pid)
            finally:
                if viejo.poll() is None:
                    viejo.kill()
                if pid_nuevo is None:
                    try:
                        pid_nuevo = int((estado / "servidor.pid").read_text(encoding="utf-8").strip())
                    except (OSError, ValueError):
                        pid_nuevo = None
                if pid_nuevo:
                    subprocess.run(["taskkill", "/PID", str(pid_nuevo), "/T", "/F"],
                                   capture_output=True, check=False)
                    time.sleep(0.3)
                else:
                    time.sleep(0.5)


if __name__ == "__main__":
    unittest.main()
