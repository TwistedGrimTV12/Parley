"""Pruebas del helper multiplataforma para CLIs falsas."""

import io
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from utiles_cli_falsa import _construir_exe_windows, crear_cli_falsa  # noqa: E402


class TestUtilesCliFalsa(unittest.TestCase):
    def test_conserva_argumentos_unicode_stdin_y_codigo_salida(self):
        with tempfile.TemporaryDirectory(prefix="parley-cli-falsa-") as tmp:
            cli = crear_cli_falsa(
                tmp,
                "echo-cli",
                """
                import json, sys
                entrada = sys.stdin.read()
                print(json.dumps({"argv": sys.argv[1:], "stdin": entrada, "marca": "✓ ❓ ñ"}, ensure_ascii=False))
                if "--fallar" in sys.argv[1:]:
                    sys.exit(3)
                """,
            )
            args = [
                "http://127.0.0.1:8765/?t=abc=123",
                'model_reasoning_effort="high"',
                "con espacios & %TEMP%",
                "ñ ✓ ❓",
            ]
            res = subprocess.run(
                [cli, *args],
                input="hola ñ ✓ ❓\n",
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=15,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            datos = json.loads(res.stdout)
            self.assertEqual(datos["argv"], args)
            self.assertEqual(datos["stdin"], "hola ñ ✓ ❓\n")
            self.assertEqual(datos["marca"], "✓ ❓ ñ")

            res_err = subprocess.run(
                [cli, "--fallar"],
                input="",
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=15,
            )
            self.assertEqual(res_err.returncode, 3)

    def test_soporta_procesos_hijos(self):
        with tempfile.TemporaryDirectory(prefix="parley-cli-hijo-") as tmp:
            cli = crear_cli_falsa(
                tmp,
                "con-hijo",
                """
                import subprocess, sys
                p = subprocess.Popen([sys.executable, "-c", "print('desde-hijo')"], stdout=subprocess.PIPE, text=True)
                out, _ = p.communicate(timeout=10)
                print(f"{p.pid}:{out.strip()}")
                """,
            )
            res = subprocess.run([cli], capture_output=True, text=True, encoding="utf-8", timeout=15)
            self.assertEqual(res.returncode, 0, res.stderr)
            pid_txt, salida = res.stdout.strip().split(":", 1)
            self.assertTrue(pid_txt.isdigit())
            self.assertEqual(salida, "desde-hijo")

    def test_construir_exe_windows_genera_stub_shebang_y_zip_valido(self):
        datos = _construir_exe_windows(
            "print('ok ñ ✓')\n",
            launcher=b"MZFAKE",
            executable=r"C:\Program Files\Python312\python.exe",
        )
        prefijo = b'MZFAKE#!"C:\\Program Files\\Python312\\python.exe"\n'
        self.assertTrue(datos.startswith(prefijo))
        zip_bytes = datos[len(prefijo):]
        with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
            self.assertEqual(zf.namelist(), ["__main__.py"])
            contenido = zf.read("__main__.py").decode("utf-8")
            self.assertIn("print('ok ñ ✓')", contenido)
            self.assertIn("reconfigure", contenido)


if __name__ == "__main__":
    unittest.main()
