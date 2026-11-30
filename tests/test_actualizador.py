"""Pruebas del actualizador sin red: se le dan zips construidos a mano.

Ejecutar:  python3 -m unittest discover -s tests -v
"""

import hashlib
import io
import json
import os
import stat
import struct
import sys
import tempfile
import unittest
import urllib.request
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import actualizador as a  # noqa: E402


def hacer_zip(archivos, prefijo=""):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for nombre, contenido in archivos.items():
            z.writestr(prefijo + nombre, contenido)
    return b.getvalue()


NUEVO = {"servidor.py": "print('nuevo')", "VERSION": "0.2.0\n", "config.json": "PISADO",
         "conversaciones/x.json": "PISADO", "app.js": "// nuevo"}


class Versiones(unittest.TestCase):
    def test_comparacion(self):
        self.assertTrue(a.es_mas_nueva("v0.10.0", "0.9.9"))
        self.assertTrue(a.es_mas_nueva("1.0", "0.9.9"))
        self.assertFalse(a.es_mas_nueva("0.1.0", "0.1.0"))
        self.assertFalse(a.es_mas_nueva("0.1", "0.1.0"))
        self.assertFalse(a.es_mas_nueva("0.0.9", "0.1.0"))


class Aplicar(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.dir = Path(self.t.name)
        (self.dir / "servidor.py").write_text("viejo")
        (self.dir / "VERSION").write_text("0.1.0\n")
        (self.dir / "config.json").write_text("MIO")
        (self.dir / "conversaciones").mkdir()
        (self.dir / "conversaciones" / "x.json").write_text("MIO")

    def tearDown(self):
        self.t.cleanup()

    def comprobar(self, prefijo):
        a.aplicar_zip(hacer_zip(NUEVO, prefijo), self.dir)
        self.assertEqual((self.dir / "servidor.py").read_text(), "print('nuevo')")
        self.assertEqual(a.version_actual(self.dir), "0.2.0")
        self.assertEqual((self.dir / "app.js").read_text(), "// nuevo")
        self.assertEqual((self.dir / "config.json").read_text(), "MIO")
        self.assertEqual((self.dir / "conversaciones" / "x.json").read_text(), "MIO")
        self.assertFalse(list(self.dir.rglob("*.nuevo")))

    def test_zip_plano(self):
        self.comprobar("")

    def test_zip_de_github_con_carpeta_superior(self):
        self.comprobar("usuario-Parley-abc123/")

    def test_zip_invalido_no_toca_nada(self):
        with self.assertRaises(a.ErrorActualizacion):
            a.aplicar_zip(b"no soy un zip", self.dir)
        with self.assertRaises(a.ErrorActualizacion):
            a.aplicar_zip(hacer_zip({"otra_cosa.txt": "x"}), self.dir)
        self.assertEqual((self.dir / "servidor.py").read_text(), "viejo")

    def test_zip_slip(self):
        malo = dict(NUEVO)
        malo["../escapado.txt"] = "x"
        with self.assertRaises(a.ErrorActualizacion):
            a.aplicar_zip(hacer_zip(malo), self.dir)
        self.assertFalse((self.dir.parent / "escapado.txt").exists())
        self.assertEqual((self.dir / "servidor.py").read_text(), "viejo")

    def test_sin_repo_configurado(self):
        with self.assertRaises(a.ErrorActualizacion):
            a.ultimo_release("")

    @unittest.skipUnless(os.name == "posix", "bit ejecutable POSIX")
    def test_restaura_permiso_ejecutable_en_scripts_sh(self):
        datos = dict(NUEVO, **{"chat-ias.sh": "#!/bin/sh\necho ok\n"})
        a.aplicar_zip(hacer_zip(datos), self.dir)
        modo = (self.dir / "chat-ias.sh").stat().st_mode
        self.assertTrue(modo & stat.S_IXUSR)

    def test_rechaza_symlink_en_zip(self):
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            z.writestr("servidor.py", "print('nuevo')")
            z.writestr("VERSION", "0.2.0\n")
            zi = zipfile.ZipInfo("enlace.txt")
            zi.create_system = 3
            zi.external_attr = (stat.S_IFLNK | 0o777) << 16
            z.writestr(zi, "/etc/passwd")
        with self.assertRaises(a.ErrorActualizacion):
            a.aplicar_zip(b.getvalue(), self.dir)
        self.assertEqual((self.dir / "servidor.py").read_text(), "viejo")

    def test_proteccion_zip_bomb_cabecera_falsa_y_acumulado(self):
        b = io.BytesIO()
        cuerpo = "".join(f"linea-{i:05d}-{'A' * 40}\n" for i in range(4000))
        with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("grande.txt", cuerpo)
        crudo = bytearray(b.getvalue())
        lfh = crudo.index(b"PK\x03\x04")
        cdh = crudo.index(b"PK\x01\x02")
        crudo[lfh + 22:lfh + 26] = struct.pack("<I", 10)
        crudo[cdh + 24:cdh + 28] = struct.pack("<I", 10)

        orig_ent, orig_tot = a.MAX_ENTRADA_DESCOMPRIMIDA, a.MAX_TOTAL_DESCOMPRIMIDO
        try:
            a.MAX_ENTRADA_DESCOMPRIMIDA = 512
            a.MAX_TOTAL_DESCOMPRIMIDO = 1024
            # Cabecera falsificada: en Python <=3.13 corta el streaming por límite; en 3.14 falla CRC al truncar
            with self.assertRaises(a.ErrorActualizacion):
                a.aplicar_zip(bytes(crudo), self.dir)

            # Entrada mayor que MAX_ENTRADA_DESCOMPRIMIDA
            with self.assertRaisesRegex(a.ErrorActualizacion, "tamaño permitido"):
                a.aplicar_zip(hacer_zip(dict(NUEVO, grande="A" * 1000)), self.dir)

            # Acumulado entre varios archivos pequeños que por separado caben en MAX_ENTRADA_DESCOMPRIMIDA
            multi = dict(NUEVO, a1="B" * 400, a2="C" * 400, a3="D" * 400)
            with self.assertRaisesRegex(a.ErrorActualizacion, "tamaño permitido"):
                a.aplicar_zip(hacer_zip(multi), self.dir)
            self.assertEqual((self.dir / "servidor.py").read_text(), "viejo")
        finally:
            a.MAX_ENTRADA_DESCOMPRIMIDA = orig_ent
            a.MAX_TOTAL_DESCOMPRIMIDO = orig_tot


class SeguridadRedYSha256(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.dir = Path(self.t.name)
        (self.dir / "servidor.py").write_text("viejo")
        (self.dir / "VERSION").write_text("0.1.0\n")

    def tearDown(self):
        self.t.cleanup()

    def test_validar_url_y_redirect_bloquean_http_y_dominios_ajenos(self):
        a._validar_url("https://api.github.com/repos/u/r/releases/latest")
        a._validar_url("https://objects.githubusercontent.com/pkg.zip")
        a._validar_url("https://release-assets.githubusercontent.com/pkg.zip")
        for mala in (
            "http://github.com/u/r/releases/download/v1/a.zip",
            "https://evil.example.com/a.zip",
            "file:///etc/passwd",
        ):
            with self.assertRaises(a.ErrorActualizacion):
                a._validar_url(mala)

        handler = a._RedirectSoloHttps()
        req = urllib.request.Request("https://github.com/u/r/releases/download/v1/Parley.zip")
        with self.assertRaises(a.ErrorActualizacion):
            handler.redirect_request(req, None, 302, "Found", {}, "http://objects.githubusercontent.com/x.zip")
        with self.assertRaises(a.ErrorActualizacion):
            handler.redirect_request(req, None, 302, "Found", {}, "https://evil.example.com/x.zip")
        redir = handler.redirect_request(req, None, 302, "Found", {}, "https://objects.githubusercontent.com/x.zip")
        self.assertEqual(redir.full_url, "https://objects.githubusercontent.com/x.zip")

    def test_actualizar_verifica_sha256_de_asset_y_falla_si_no_coincide_o_falta(self):
        paquete = hacer_zip(NUEVO)
        digest = hashlib.sha256(paquete).hexdigest()

        release_ok = {
            "tag_name": "v0.2.0",
            "body": "Mejoras",
            "assets": [
                {"name": "Parley-v0.2.0.zip", "browser_download_url": "https://github.com/u/r/Parley-v0.2.0.zip"},
                {"name": "Parley-v0.2.0.zip.sha256", "browser_download_url": "https://github.com/u/r/Parley-v0.2.0.zip.sha256"},
            ],
        }

        def fake_pedir(url, limite=None, aceptar="*/*"):
            if url.endswith("/releases/latest"):
                return json.dumps(release_ok).encode("utf-8")
            if url.endswith(".sha256"):
                return f"{digest}  Parley-v0.2.0.zip\n".encode("utf-8")
            return paquete

        with mock.patch.object(a, "_pedir", side_effect=fake_pedir):
            res = a.actualizar("u/r", self.dir)
        self.assertEqual(res["version"], "0.2.0")
        self.assertEqual((self.dir / "servidor.py").read_text(), "print('nuevo')")

        # SHA-256 incorrecto -> rechaza y no toca archivos
        (self.dir / "servidor.py").write_text("viejo")
        (self.dir / "VERSION").write_text("0.1.0\n")

        def fake_pedir_malo(url, limite=None, aceptar="*/*"):
            if url.endswith("/releases/latest"):
                return json.dumps(release_ok).encode("utf-8")
            if url.endswith(".sha256"):
                return ("0" * 64 + "  Parley-v0.2.0.zip\n").encode("utf-8")
            return paquete

        with mock.patch.object(a, "_pedir", side_effect=fake_pedir_malo):
            with self.assertRaises(a.ErrorActualizacion):
                a.actualizar("u/r", self.dir)
        self.assertEqual((self.dir / "servidor.py").read_text(), "viejo")

        # Release sin SHA-256 ni digest -> rechaza por defecto (fail-closed)
        release_sin_sha = {
            "tag_name": "v0.2.0",
            "assets": [
                {"name": "Parley-v0.2.0.zip", "browser_download_url": "https://github.com/u/r/Parley-v0.2.0.zip"},
            ],
        }
        with mock.patch.object(a, "_pedir", return_value=json.dumps(release_sin_sha).encode("utf-8")):
            with self.assertRaises(a.ErrorActualizacion):
                a.actualizar("u/r", self.dir)
        self.assertEqual((self.dir / "servidor.py").read_text(), "viejo")

        # Release con campo nativo digest="sha256:..." de GitHub
        release_digest = {
            "tag_name": "v0.2.0",
            "assets": [
                {
                    "name": "Parley-v0.2.0.zip",
                    "browser_download_url": "https://github.com/u/r/Parley-v0.2.0.zip",
                    "digest": f"sha256:{digest}",
                },
            ],
        }
        with mock.patch.object(a, "_pedir", side_effect=lambda u, *_: json.dumps(release_digest).encode() if u.endswith("/latest") else paquete):
            res = a.actualizar("u/r", self.dir)
        self.assertEqual(res["version"], "0.2.0")


if __name__ == "__main__":
    unittest.main()
