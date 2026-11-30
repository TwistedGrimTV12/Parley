"""Pruebas de seguridad de restaurar.sh (F-02): sin secretos en claro, sin usuario hardcodeado y sin sed inseguro."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
RESTAURAR = RAIZ / "restaurar.sh"


class TestRestaurar(unittest.TestCase):
    def test_sintaxis_y_sin_usuario_hardcodeado(self):
        texto = RESTAURAR.read_text(encoding="utf-8")
        self.assertNotIn("/home/twistedgrimtv", texto)
        self.assertNotIn("sed -i", texto)

    @unittest.skipUnless(os.name == "posix" and shutil.which("sh"), "requiere shell POSIX")
    def test_sintaxis_shell(self):
        r = subprocess.run(["sh", "-n", str(RESTAURAR)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    @unittest.skipUnless(os.name == "posix" and shutil.which("sh"), "restaurar.sh requiere POSIX")
    def test_no_copia_clave_en_claro_y_reescribe_rutas_con_caracteres_especiales(self):
        # «config-supremacychat» es el nombre antiguo: los paquetes viejos deben seguir avisando.
        for carpeta_config in ("config-parley", "config-supremacychat"):
            with self.subTest(carpeta_config=carpeta_config):
                self._comprobar_restauracion(carpeta_config)

    def _comprobar_restauracion(self, carpeta_config):
        with tempfile.TemporaryDirectory(prefix="parley-restaurar-") as tmp:
            tmp_path = Path(tmp)
            paquete = tmp_path / "paquete"
            origen = paquete / "chat-ias-v2-mejorado"
            extras = paquete / "extras"
            (origen / "conversaciones").mkdir(parents=True)
            (extras / carpeta_config).mkdir(parents=True)

            shutil.copy2(RESTAURAR, origen / "restaurar.sh")
            (origen / "servidor.py").write_text("# stub\n", encoding="utf-8")
            (origen / "instalar.sh").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            (extras / carpeta_config / "deepseek.key").write_text("sk-fake-secret\n", encoding="utf-8")

            viejo_home = "/home/viejo#user&1"
            conv = {"titulo": "Prueba", "ruta": f"{viejo_home}/proyectos/chat-ias-trabajo/adjuntos/a.png"}
            (origen / "conversaciones" / "1.json").write_text(json.dumps(conv), encoding="utf-8")

            nuevo_home = tmp_path / "home#nuevo&uno"
            nuevo_home.mkdir()
            destino = nuevo_home / "proyectos" / "chat-ias-v2-mejorado"
            trabajo = nuevo_home / "proyectos" / "chat-ias-trabajo"

            env = dict(os.environ, HOME=str(nuevo_home), DESTINO=str(destino), CHAT_IAS_TRABAJO=str(trabajo), USUARIO_ANTIGUO=viejo_home)
            r = subprocess.run(["sh", str(origen / "restaurar.sh")], env=env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("Aviso de seguridad", r.stderr)
            self.assertFalse((nuevo_home / ".config" / "parley" / "deepseek.key").exists())

            actualizado = json.loads((destino / "conversaciones" / "1.json").read_text(encoding="utf-8"))
            self.assertEqual(actualizado["ruta"], f"{nuevo_home}/proyectos/chat-ias-trabajo/adjuntos/a.png")


if __name__ == "__main__":
    unittest.main()
