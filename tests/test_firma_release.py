import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from tools import firma_release as f


class HerramientaFirma(unittest.TestCase):
    def test_generar_firmar_verificar_y_no_sobrescribir(self):
        with tempfile.TemporaryDirectory() as tmp:
            ruta = Path(tmp) / 'claves/privada.hex'
            publica = f.generar(ruta)
            original = ruta.read_bytes()
            with self.assertRaises(FileExistsError): f.generar(ruta)
            self.assertEqual(original, ruta.read_bytes())
            if os.name == 'posix':
                self.assertEqual(ruta.stat().st_mode & 0o777, 0o600)
                self.assertEqual(ruta.parent.stat().st_mode & 0o777, 0o700)
            z = Path(tmp) / 'Parley-v1.2.3.zip'
            z.write_bytes(b'paquete de prueba')
            def ejecutar(*args):
                return subprocess.run([sys.executable, f.__file__, *map(str,args)], capture_output=True)
            r = ejecutar('firmar', z, '--tag', 'v1.2.3', '--privada', ruta)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertNotEqual(ejecutar('firmar', z, '--tag', 'v1.2.3', '--privada', ruta).returncode, 0)
            r = ejecutar('verificar', z, '--tag', 'v1.2.3', '--publica', publica)
            self.assertEqual(r.returncode, 0, r.stderr)
            z.write_bytes(b'alterado')
            self.assertNotEqual(ejecutar('verificar', z, '--tag', 'v1.2.3', '--publica', publica).returncode, 0)

    def test_latest_json_solo_tag_y_notas(self):
        import json
        datos = json.loads(f.latest_json("v0.2.5", "notas ñ"))
        self.assertEqual(datos, {"tag": "v0.2.5", "notas": "notas ñ"})
        for malo in ("0.2.5", "v0.2", "v01.2.3", "../x"):
            with self.subTest(malo=malo), self.assertRaises(Exception):
                f.latest_json(malo)

    def test_huella_es_sha256_de_los_32_bytes(self):
        import hashlib
        publica = '01' * 32
        self.assertEqual(f.huella(publica), hashlib.sha256(bytes([1]) * 32).hexdigest())
        for mala in ('', '01' * 31, 'zz' * 32):
            with self.assertRaises(ValueError): f.huella(mala)
        r = subprocess.run([sys.executable, f.__file__, 'huella', publica], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(f.huella(publica), r.stdout)
        self.assertNotEqual(subprocess.run([sys.executable, f.__file__, 'huella', '01'], capture_output=True).returncode, 0)
