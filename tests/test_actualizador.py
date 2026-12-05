"""Pruebas del actualizador sin red: se le dan zips construidos a mano.

Ejecutar:  python3 -m unittest discover -s tests -v
"""

import ast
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
import licencia


def hacer_zip(archivos, prefijo=""):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for nombre, contenido in archivos.items():
            z.writestr(prefijo + nombre, contenido)
    return b.getvalue()


PUBLICA_VIEJA = licencia.clave_publica_de(bytes(range(32))).hex()
PUBLICA_NUEVA = licencia.clave_publica_de(bytes(range(1, 33))).hex()
FUENTE_CLIENTE = Path(a.__file__).read_text()


def cliente_con_clave(publica):
    declaraciones = [n for n in ast.parse(FUENTE_CLIENTE).body
                     if isinstance(n, ast.Assign)
                     and any(isinstance(t, ast.Name) and t.id == "CLAVES_RELEASE_HEX"
                             for t in n.targets)]
    assert len(declaraciones) == 1, "Se esperaba una declaración de clave del cliente"
    declaracion = declaraciones[0]
    lineas = FUENTE_CLIENTE.splitlines(keepends=True)
    lineas[declaracion.lineno - 1:declaracion.end_lineno] = [
        f"CLAVES_RELEASE_HEX = ({publica!r},)\n"]
    return "".join(lineas)


NUEVO = {"actualizador.py": cliente_con_clave(PUBLICA_VIEJA),"servidor.py": "print('nuevo')", "VERSION": "0.2.0\n", "config.json": "PISADO",
         "conversaciones/x.json": "PISADO", "app.js": "// nuevo"}


class Versiones(unittest.TestCase):
    def test_fixture_con_cliente_que_ya_tiene_clave_configurada(self):
        fuente = cliente_con_clave(PUBLICA_NUEVA)
        fuente = fuente.replace(f"({PUBLICA_NUEVA!r},)", f"(\n    {PUBLICA_NUEVA!r},\n)")
        with mock.patch.dict(globals(), FUENTE_CLIENTE=fuente):
            cliente = cliente_con_clave(PUBLICA_VIEJA)
        self.assertEqual(a.claves_del_cliente(cliente), (PUBLICA_VIEJA,))

    def test_comparacion(self):
        self.assertTrue(a.es_mas_nueva("0.10.0", "0.9.9"))
        self.assertTrue(a.es_mas_nueva("1.0.0", "0.9.9"))
        self.assertFalse(a.es_mas_nueva("0.1.0", "0.1.0"))
        self.assertFalse(a.es_mas_nueva("0.1.0", "0.1.0"))
        self.assertFalse(a.es_mas_nueva("0.0.9", "0.1.0"))

    def test_limite_componentes_y_tag_5000_digitos(self):
        self.assertEqual(a.numeros("999999999.0.0"), (999999999, 0, 0))
        for n in (10, 5000):
            for version in ("9" * n + ".0.0", "0." + "9" * n + ".0", "0.0." + "9" * n):
                with self.subTest(n=n):
                    with self.assertRaises(a.ErrorActualizacion): a.numeros(version)
                    with self.assertRaises(a.ErrorActualizacion): a.leer_version(version.encode())
                    with self.assertRaises(a.ErrorActualizacion): a.nombre_release("v" + version)
                    with mock.patch.object(a, "_pedir", return_value=json.dumps({"tag": "v" + version}).encode()), \
                         mock.patch.object(a, "_tag_por_redireccion", side_effect=a.ErrorActualizacion("sin respaldo")):
                        with self.assertRaises(a.ErrorActualizacion): a.ultimo_release()


class Aplicar(unittest.TestCase):
    def setUp(self):
        self.claves_originales = a.CLAVES_RELEASE_HEX
        self.addCleanup(setattr, a, "CLAVES_RELEASE_HEX", self.claves_originales)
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
        a.aplicar_zip(hacer_zip(NUEVO, prefijo), self.dir, version_esperada="0.2.0")
        self.assertEqual((self.dir / "servidor.py").read_text(), "print('nuevo')")
        self.assertEqual(a.version_actual(self.dir), "0.2.0")
        self.assertEqual((self.dir / "app.js").read_text(), "// nuevo")
        self.assertEqual((self.dir / "config.json").read_text(), "MIO")
        self.assertEqual((self.dir / "conversaciones" / "x.json").read_text(), "MIO")
        self.assertFalse(list(self.dir.rglob("*.nuevo")))

    def test_interrupcion_copia_conserva_version_y_reinstalacion_repara(self):
        reemplazar = a.os.replace
        escritos = []
        def interrumpir(origen, destino):
            if Path(destino).name == "servidor.py":
                raise OSError("interrupción simulada")
            escritos.append(Path(destino).name)
            reemplazar(origen, destino)
        with mock.patch.object(a.os, "replace", side_effect=interrumpir):
            with self.assertRaises(OSError):
                a.aplicar_zip(hacer_zip(NUEVO), self.dir, version_esperada="0.2.0")
        self.assertTrue(escritos)
        self.assertEqual(a.version_actual(self.dir), "0.1.0")
        resultado = a.aplicar_zip(hacer_zip(NUEVO), self.dir, version_esperada="0.2.0")
        self.assertEqual(resultado[-1], "VERSION")
        self.assertEqual(a.version_actual(self.dir), "0.2.0")
        self.assertEqual((self.dir / "servidor.py").read_text(), "print('nuevo')")

    def test_interrupcion_tras_copiar_todo_menos_cliente_deja_cliente_viejo(self):
        puente = hacer_zip(dict(NUEVO, **{"actualizador.py": cliente_con_clave(PUBLICA_NUEVA)}))
        cliente_viejo = cliente_con_clave(PUBLICA_VIEJA)
        (self.dir / "actualizador.py").write_text(cliente_viejo)
        reemplazar = a.os.replace
        def interrumpir(origen, destino):
            if Path(destino).name == "actualizador.py":
                raise OSError("interrupción simulada")
            reemplazar(origen, destino)
        with mock.patch.object(a.os, "replace", side_effect=interrumpir):
            with self.assertRaises(OSError):
                a.aplicar_zip(puente, self.dir, version_esperada="0.2.0")
        self.assertEqual((self.dir / "actualizador.py").read_text(), cliente_viejo)
        self.assertEqual((self.dir / "servidor.py").read_text(), "print('nuevo')")
        self.assertEqual(a.version_actual(self.dir), "0.1.0")
        self.assertEqual(a.aplicar_zip(puente, self.dir, version_esperada="0.2.0")[-2:],
                         ["actualizador.py", "VERSION"])


    def test_zip_plano(self):
        self.comprobar("")

    def test_zip_de_github_con_carpeta_superior(self):
        with self.assertRaises(a.ErrorActualizacion):
            self.comprobar("usuario-Parley-abc123/")

    def test_zip_invalido_no_toca_nada(self):
        with self.assertRaises(a.ErrorActualizacion):
            a.aplicar_zip(b"no soy un zip", self.dir, version_esperada="0.2.0")
        with self.assertRaises(a.ErrorActualizacion):
            a.aplicar_zip(hacer_zip({"otra_cosa.txt": "x"}), self.dir, version_esperada="0.2.0")
        self.assertEqual((self.dir / "servidor.py").read_text(), "viejo")

    def test_zip_slip(self):
        malo = dict(NUEVO)
        malo["../escapado.txt"] = "x"
        with self.assertRaises(a.ErrorActualizacion):
            a.aplicar_zip(hacer_zip(malo), self.dir, version_esperada="0.2.0")
        self.assertFalse((self.dir.parent / "escapado.txt").exists())
        self.assertEqual((self.dir / "servidor.py").read_text(), "viejo")

    def test_sin_repo_configurado(self):
        with self.assertRaises(a.ErrorActualizacion):
            a.nombre_release("v01.2.3")

    @unittest.skipUnless(os.name == "posix", "bit ejecutable POSIX")
    def test_restaura_permiso_ejecutable_en_scripts_sh(self):
        datos = dict(NUEVO, **{"chat-ias.sh": "#!/bin/sh\necho ok\n"})
        a.aplicar_zip(hacer_zip(datos), self.dir, version_esperada="0.2.0")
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
            a.aplicar_zip(b.getvalue(), self.dir, version_esperada="0.2.0")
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
            a.MAX_ENTRADA_DESCOMPRIMIDA = 20000
            a.MAX_TOTAL_DESCOMPRIMIDO = 40000
            # Cabecera falsificada: en Python <=3.13 corta el streaming por límite; en 3.14 falla CRC al truncar
            with self.assertRaises(a.ErrorActualizacion):
                a.aplicar_zip(bytes(crudo), self.dir, version_esperada="0.2.0")

            # Entrada mayor que MAX_ENTRADA_DESCOMPRIMIDA
            with self.assertRaisesRegex(a.ErrorActualizacion, "tamaño permitido"):
                a.aplicar_zip(hacer_zip(dict(NUEVO, grande="A" * 21000)), self.dir, version_esperada="0.2.0")

            # Acumulado entre varios archivos pequeños que por separado caben en MAX_ENTRADA_DESCOMPRIMIDA
            multi = dict(NUEVO, a1="B" * 15000, a2="C" * 15000, a3="D" * 15000)
            with self.assertRaisesRegex(a.ErrorActualizacion, "tamaño permitido"):
                a.aplicar_zip(hacer_zip(multi), self.dir, version_esperada="0.2.0")
            self.assertEqual((self.dir / "servidor.py").read_text(), "viejo")
        finally:
            a.MAX_ENTRADA_DESCOMPRIMIDA = orig_ent
            a.MAX_TOTAL_DESCOMPRIMIDO = orig_tot


class SeguridadRedYSha256(unittest.TestCase):
    def setUp(self):
        self.claves_originales = a.CLAVES_RELEASE_HEX
        self.addCleanup(setattr, a, "CLAVES_RELEASE_HEX", self.claves_originales)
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


class Firmas(Aplicar):
    def setUp(self):
        super().setUp()
        self.vieja = bytes(range(32))
        self.nueva = bytes(range(1, 33))
        self.keys = mock.patch.object(a, "CLAVES_RELEASE_HEX", (PUBLICA_VIEJA,))
        self.keys.start()
        self.addCleanup(self.keys.stop)

    def ejecutar(self, paquete=None, tag="v0.2.0", firma=None, privada=None):
        paquete = hacer_zip(NUEVO) if paquete is None else paquete
        firma = licencia.firmar(privada or self.vieja, a.mensaje_release(tag, paquete)) if firma is None else firma
        nombre = a.nombre_release(tag)
        base = f"https://github.com/TwistedGrimTV12/Parley-releases/releases/download/{tag}/"
        def pedir(url, limite=None, aceptar="*/*"):
            if url.endswith("/latest.json"):
                self.assertEqual(url, "https://github.com/TwistedGrimTV12/Parley-releases/releases/latest/download/latest.json")
                return json.dumps({"tag": tag, "notas": "n"}).encode()
            self.assertIn(url, (base + nombre, base + nombre + ".sig"))
            return firma if url.endswith(".sig") else paquete
        with mock.patch.object(a, "_pedir", side_effect=pedir):
            return a.actualizar(self.dir)

    def intacta(self):
        self.assertEqual((self.dir / "servidor.py").read_text(), "viejo")
        self.assertEqual((self.dir / "VERSION").read_text(), "0.1.0\n")
        self.assertEqual((self.dir / "config.json").read_text(), "MIO")
        self.assertFalse((self.dir / "app.js").exists())

    def test_firma_anterior_valida(self):
        self.assertEqual(self.ejecutar()["version"], "0.2.0")

    def test_puente_retira_vieja_en_memoria_y_tras_reinicio(self):
        puente = hacer_zip(dict(NUEVO, **{"actualizador.py": cliente_con_clave(PUBLICA_NUEVA)}))
        self.ejecutar(paquete=puente)
        self.assertEqual(a.CLAVES_RELEASE_HEX, (PUBLICA_NUEVA,))
        import types
        cliente = types.ModuleType("cliente_instalado")
        cliente.__file__ = str(self.dir / "actualizador.py")
        exec(compile((self.dir / "actualizador.py").read_bytes(), cliente.__file__, "exec"), cliente.__dict__)
        siguiente = hacer_zip(dict(NUEVO, VERSION="0.3.0", **{"actualizador.py": cliente_con_clave(PUBLICA_NUEVA)}))
        for modulo in (a, cliente):
            with self.subTest(cliente=modulo.__name__), mock.patch.dict(globals(), a=modulo):
                with self.assertRaisesRegex(modulo.ErrorActualizacion, "firma"):
                    self.ejecutar(paquete=siguiente, tag="v0.3.0", privada=self.vieja)
                self.assertEqual((self.dir / "VERSION").read_text(), "0.2.0\n")
        self.assertEqual(self.ejecutar(paquete=siguiente, tag="v0.3.0", privada=self.nueva)["version"], "0.3.0")

    def test_cliente_sin_puente_rechaza_nueva(self):
        with self.assertRaisesRegex(a.ErrorActualizacion, "firma"):
            self.ejecutar(privada=self.nueva)
        self.intacta()

    def test_puente_sin_clave_valida_no_toca_instalacion(self):
        for fuente in (None, "CLAVES_RELEASE_HEX = ()", "CLAVES_RELEASE_HEX = ('00' * 32,)",
                       f"CLAVES_RELEASE_HEX = ({PUBLICA_VIEJA!r}, {PUBLICA_NUEVA!r})"):
            archivos = dict(NUEVO)
            if fuente is None:
                del archivos["actualizador.py"]
            else:
                archivos["actualizador.py"] = fuente
            with self.subTest(fuente=fuente), self.assertRaises(a.ErrorActualizacion):
                self.ejecutar(paquete=hacer_zip(archivos))
            self.intacta()
            self.assertEqual(a.CLAVES_RELEASE_HEX, (PUBLICA_VIEJA,))

    def test_firmas_invalidas(self):
        for firma in (b"", b"x" * 63, b"x" * 65, b"x" * 64):
            with self.subTest(longitud=len(firma)), self.assertRaises(a.ErrorActualizacion):
                self.ejecutar(firma=firma)
            self.intacta()

    def test_claves_invalidas(self):
        for claves in ((), ("aa",), ("00" * 32,), ("zz" * 32,)):
            with self.subTest(claves=claves), mock.patch.object(a, "CLAVES_RELEASE_HEX", claves):
                with self.assertRaises(a.ErrorActualizacion): self.ejecutar()
                self.intacta()

    def test_clave_ajena(self):
        with self.assertRaises(a.ErrorActualizacion): self.ejecutar(privada=b"x" * 32)
        self.intacta()

    def test_zip_alterado_y_tag_renombrado(self):
        firma = licencia.firmar(self.vieja, a.mensaje_release("v0.2.0", hacer_zip(NUEVO)))
        for paquete, tag in ((hacer_zip(dict(NUEVO, app="alterado")), "v0.2.0"), (hacer_zip(NUEVO), "v0.3.0")):
            with self.subTest(tag=tag), self.assertRaises(a.ErrorActualizacion):
                self.ejecutar(paquete=paquete, tag=tag, firma=firma)
            self.intacta()

    def test_falta_firma_o_paquete_en_el_release(self):
        for faltante in (".zip.sig", ".zip"):
            def pedir(url, limite=None, aceptar="*/*"):
                if url.endswith("/latest.json"):
                    return b'{"tag": "v0.2.0"}'
                if url.endswith(faltante):
                    raise a.ErrorActualizacion("GitHub respondió con el error 404.")
                return b"x"
            with self.subTest(faltante=faltante), mock.patch.object(a, "_pedir", side_effect=pedir), \
                 self.assertRaises(a.ErrorActualizacion):
                a.actualizar(self.dir)
            self.intacta()

    def test_version_interna_y_alias(self):
        for archivos in (dict(NUEVO, VERSION="0.3.0"), dict(NUEVO, **{"./VERSION": "0.2.0"}), dict(NUEVO, VERSION="00.2.0"), dict(NUEVO, version="0.2.0"), dict(NUEVO, **{"VERSION.": "0.2.0"})):
            with self.subTest(archivos=archivos), self.assertRaises(a.ErrorActualizacion):
                self.ejecutar(paquete=hacer_zip(archivos))
            self.intacta()

    def test_version_duplicada(self):
        b = io.BytesIO(hacer_zip(NUEVO))
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            with zipfile.ZipFile(b, "a") as z: z.writestr("VERSION", "0.2.0")
        with self.assertRaises(a.ErrorActualizacion): self.ejecutar(paquete=b.getvalue())
        self.intacta()

    def test_version_igual_anterior(self):
        for v in ("0.1.0", "0.0.9"):
            with self.subTest(v=v), self.assertRaises(a.ErrorActualizacion):
                self.ejecutar(tag="v" + v, paquete=hacer_zip(dict(NUEVO, VERSION=v)))
            self.intacta()

    def test_version_local_invalida(self):
        for datos in (b"", b" 0.1.0", b"v0.1.0", b"0.01.0", b"0.1.0\n\n", b"\xff"):
            (self.dir / "VERSION").write_bytes(datos)
            with self.subTest(datos=datos), self.assertRaises(a.ErrorActualizacion): self.ejecutar()
            self.assertEqual((self.dir / "servidor.py").read_text(), "viejo")
        (self.dir / "VERSION").unlink()
        with self.assertRaises(a.ErrorActualizacion): self.ejecutar()

    def test_comprobar_conserva_version_ante_error_red(self):
        with mock.patch.object(a, "ultimo_release", side_effect=a.ErrorActualizacion("sin red")):
            with self.assertRaises(a.ErrorActualizacion) as ctx: a.comprobar(self.dir)
        self.assertEqual(ctx.exception.actual, "0.1.0")

    def test_version_terminadores(self):
        for datos in (b"1.2.3", b"1.2.3\n", b"1.2.3\r\n"):
            self.assertEqual(a.leer_version(datos), "1.2.3")


class UltimoRelease(unittest.TestCase):
    BASE = "https://github.com/TwistedGrimTV12/Parley-releases/releases/download/v0.3.0/"

    def test_latest_json_construye_urls_localmente(self):
        malicioso = {"tag": "v0.3.0", "notas": "x" * 3000, "url": "https://evil.example/a.zip",
                     "firma_url": "https://evil.example/a.sig"}
        with mock.patch.object(a, "_pedir", return_value=json.dumps(malicioso).encode()), \
             mock.patch.object(a, "_tag_por_redireccion") as respaldo:
            r = a.ultimo_release()
        respaldo.assert_not_called()
        self.assertEqual(r["url"], self.BASE + "Parley-v0.3.0.zip")
        self.assertEqual(r["firma_url"], self.BASE + "Parley-v0.3.0.zip.sig")
        self.assertEqual(len(r["notas"]), 2000)

    def test_sin_latest_json_usa_redireccion(self):
        for fallo in (a.ErrorActualizacion("404"), b"no es json", b"[]", b'{"tag": "../x"}', b'{"tag": 3}'):
            with self.subTest(fallo=fallo):
                if isinstance(fallo, Exception):
                    parche = mock.patch.object(a, "_pedir", side_effect=fallo)
                else:
                    parche = mock.patch.object(a, "_pedir", return_value=fallo)
                with parche, mock.patch.object(a, "_tag_por_redireccion", return_value="v0.3.0"):
                    r = a.ultimo_release()
                self.assertEqual((r["tag"], r["version"], r["notas"]), ("v0.3.0", "0.3.0", ""))
                self.assertEqual(r["url"], self.BASE + "Parley-v0.3.0.zip")

    def _redireccion(self, codigo, location):
        import urllib.error
        from email.message import Message
        cab = Message()
        if location is not None:
            cab["Location"] = location
        err = urllib.error.HTTPError("https://github.com/x", codigo, "m", cab, None)
        opener = mock.Mock()
        opener.open.side_effect = err
        return mock.patch("urllib.request.build_opener", return_value=opener)

    def test_redireccion_extrae_tag(self):
        destino = "https://github.com/TwistedGrimTV12/Parley-releases/releases/tag/v1.2.3"
        with self._redireccion(302, destino):
            self.assertEqual(a._tag_por_redireccion(), "v1.2.3")
        with self._redireccion(302, "/TwistedGrimTV12/Parley-releases/releases/tag/v1.2.3"):
            self.assertEqual(a._tag_por_redireccion(), "v1.2.3")

    def test_redireccion_rechaza_destinos_ajenos(self):
        malos = ("https://evil.example/TwistedGrimTV12/Parley-releases/releases/tag/v1.2.3",
                 "http://github.com/TwistedGrimTV12/Parley-releases/releases/tag/v1.2.3",
                 "https://github.com/otro/repo/releases/tag/v1.2.3",
                 "https://github.com/TwistedGrimTV12/Parley-releases/releases/tag/v01.2.3",
                 "https://github.com/TwistedGrimTV12/Parley-releases/releases/tag/v1.2.3/../x", None)
        for loc in malos:
            with self.subTest(loc=loc), self._redireccion(302, loc), self.assertRaises(a.ErrorActualizacion):
                a._tag_por_redireccion()
        with self._redireccion(404, None), self.assertRaises(a.ErrorActualizacion):
            a._tag_por_redireccion()

    def test_redireccion_explica_limite_de_consultas(self):
        for codigo in (403, 429):
            with self.subTest(codigo=codigo), self._redireccion(codigo, None), \
                 self.assertRaises(a.ErrorActualizacion) as ctx:
                a._tag_por_redireccion()
            self.assertIn("limitó", str(ctx.exception))

    def test_mensaje_claro_ante_limite_de_consultas(self):
        import urllib.error
        err = urllib.error.HTTPError("https://github.com/x", 403, "rate limit", {}, None)
        opener = mock.Mock()
        opener.open.side_effect = err
        with mock.patch("urllib.request.build_opener", return_value=opener), \
             self.assertRaises(a.ErrorActualizacion) as ctx:
            a._pedir("https://github.com/x")
        self.assertIn("limitó", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
