import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

import parley  # noqa: E402

URL = "http://127.0.0.1:8765/#t=x"


class VentanaApp(unittest.TestCase):
    def test_firefox_abre_pestana_normal(self):
        self.assertEqual(parley._argumentos_navegador("/usr/bin/firefox", URL), ["/usr/bin/firefox", URL])

    def test_linux_chromium_solo_app(self):
        with mock.patch.object(parley.procesos, "es_windows", return_value=False):
            self.assertEqual(
                parley._argumentos_navegador("/usr/bin/chromium", URL),
                ["/usr/bin/chromium", f"--app={URL}"],
            )

    def test_windows_perfil_propio_y_tamano_solo_la_primera_vez(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.dict(os.environ, {"CHAT_IAS_ESTADO": tmp}), \
                mock.patch.object(parley.procesos, "es_windows", return_value=True):
            nav = "C:/Edge/msedge.exe"
            primera = parley._argumentos_navegador(nav, URL)
            perfil = Path(tmp) / "navegador"
            self.assertIn(f"--app={URL}", primera)
            self.assertIn(f"--user-data-dir={perfil}", primera)
            self.assertIn("--no-first-run", primera)
            self.assertIn(f"--window-size={parley.TAMANO_VENTANA}", primera)
            (perfil / "Default").mkdir()
            segunda = parley._argumentos_navegador(nav, URL)
            self.assertIn(f"--user-data-dir={perfil}", segunda)
            self.assertFalse([a for a in segunda if a.startswith("--window-size")])


if __name__ == "__main__":
    unittest.main()
