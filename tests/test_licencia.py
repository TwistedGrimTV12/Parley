"""Pruebas de la licencia Pro offline. No usan red ni procesos."""
import base64
import json
import os
import sys
import tempfile
import unittest
import unittest.mock
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import licencia  # noqa: E402

PRIVADA = bytes.fromhex("4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb")
PUBLICA = licencia.clave_publica_de(PRIVADA)
OTRA_PUBLICA = licencia.clave_publica_de(bytes(32))


class TestEd25519(unittest.TestCase):
    """Vectores de prueba del RFC 8032, apartado 7.1."""

    VECTORES = [
        ("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60",
         "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a", "",
         "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e06522490155"
         "5fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b"),
        ("4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb",
         "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c", "72",
         "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da"
         "085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00"),
    ]

    def test_vectores_rfc8032(self):
        for priv, pub, msg, firma in self.VECTORES:
            priv, pub, msg, firma = map(bytes.fromhex, (priv, pub, msg, firma))
            self.assertEqual(licencia.clave_publica_de(priv), pub)
            self.assertEqual(licencia.firmar(priv, msg), firma)
            self.assertTrue(licencia.verificar_firma(pub, msg, firma))

    def test_rechaza_mensaje_o_firma_alterados(self):
        firma = licencia.firmar(PRIVADA, b"hola")
        self.assertFalse(licencia.verificar_firma(PUBLICA, b"hola!", firma))
        alterada = bytes([firma[0] ^ 1]) + firma[1:]
        self.assertFalse(licencia.verificar_firma(PUBLICA, b"hola", alterada))
        self.assertFalse(licencia.verificar_firma(OTRA_PUBLICA, b"hola", firma))

    def test_rechaza_firma_maleable_y_tamanos_erroneos(self):
        firma = licencia.firmar(PRIVADA, b"x")
        s = int.from_bytes(firma[32:], "little") + licencia._L
        self.assertFalse(licencia.verificar_firma(PUBLICA, b"x", firma[:32] + s.to_bytes(32, "little")))
        self.assertFalse(licencia.verificar_firma(PUBLICA, b"x", firma[:63]))
        self.assertFalse(licencia.verificar_firma(PUBLICA[:31], b"x", firma))
        self.assertFalse(licencia.verificar_firma(b"\xff" * 32, b"x", firma))


def emitida(**cambios):
    texto = licencia.emitir(PRIVADA, "cliente@ejemplo.com", date(2027, 11, 28), hoy=date(2026, 11, 28))
    if not cambios:
        return texto
    contenido = json.loads(texto)
    contenido["datos"].update(cambios)
    return json.dumps(contenido)


def refirmada(**cambios):
    datos = json.loads(emitida())["datos"]
    datos.update(cambios)
    firma = base64.b64encode(licencia.firmar(PRIVADA, licencia.bytes_a_firmar(datos))).decode()
    return json.dumps({"datos": datos, "firma": firma})


class TestVerificar(unittest.TestCase):
    def test_licencia_valida(self):
        datos = licencia.verificar(emitida(), PUBLICA)
        self.assertEqual(datos["edicion"], "pro")
        self.assertEqual(datos["correo"], "cliente@ejemplo.com")

    def test_cambiar_un_campo_invalida_la_firma(self):
        for cambio in ({"correo": "otro@ejemplo.com"}, {"actualizaciones_hasta": "2099-01-01"}):
            with self.assertRaisesRegex(licencia.LicenciaInvalida, "firma"):
                licencia.verificar(emitida(**cambio), PUBLICA)

    def test_otra_clave_no_vale(self):
        with self.assertRaisesRegex(licencia.LicenciaInvalida, "firma"):
            licencia.verificar(emitida(), OTRA_PUBLICA)

    def test_sin_clave_publica_configurada_no_hay_pro(self):
        self.assertEqual(licencia.CLAVE_PUBLICA_HEX, "")
        with self.assertRaisesRegex(licencia.LicenciaInvalida, "no admite"):
            licencia.verificar(emitida())

    def test_formatos_rotos(self):
        casos = ["", "no json", "[]", '{"datos": {}}', '{"datos": {}, "firma": "x", "extra": 1}',
                 json.dumps({"datos": json.loads(emitida())["datos"], "firma": "%%%"}),
                 json.dumps({"datos": json.loads(emitida())["datos"], "firma": 5}),
                 b"\xff\xfe", "x" * (licencia.TAMANO_MAXIMO + 1)]
        for caso in casos:
            with self.subTest(caso=caso[:30]):
                with self.assertRaises(licencia.LicenciaInvalida):
                    licencia.verificar(caso, PUBLICA)

    def test_campos_extra_o_que_faltan(self):
        contenido = json.loads(emitida())
        contenido["datos"]["ilimitado"] = True
        with self.assertRaisesRegex(licencia.LicenciaInvalida, "formato"):
            licencia.verificar(json.dumps(contenido), PUBLICA)

    def test_contenido_firmado_pero_incoherente(self):
        casos = [({"edicion": "enterprise"}, "edición"), ({"version": 2}, "formato"),
                 ({"correo": "sin-arroba"}, "correo"), ({"emitida": "ayer"}, "fecha"),
                 ({"actualizaciones_hasta": "2020-01-01"}, "coherentes")]
        for cambio, mensaje in casos:
            with self.subTest(cambio=cambio):
                with self.assertRaisesRegex(licencia.LicenciaInvalida, mensaje):
                    licencia.verificar(refirmada(**cambio), PUBLICA)


class TestEstado(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ruta = Path(self.tmp.name) / "licencia.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_sin_archivo_es_gratis_sin_aviso(self):
        self.assertEqual(licencia.estado(self.ruta, PUBLICA)["edicion"], "gratis")
        self.assertIsNone(licencia.estado(self.ruta, PUBLICA)["motivo"])
        self.assertEqual(licencia.estado(None)["edicion"], "gratis")

    def test_licencia_valida_es_pro(self):
        self.ruta.write_text(emitida())
        e = licencia.estado(self.ruta, PUBLICA, fecha_version=date(2027, 1, 1))
        self.assertEqual(e, {"edicion": "pro", "correo": "cliente@ejemplo.com",
                             "actualizaciones_hasta": "2027-11-28", "motivo": None})

    def test_licencia_rota_queda_en_gratis_con_motivo(self):
        self.ruta.write_text(emitida(correo="otro@ejemplo.com"))
        e = licencia.estado(self.ruta, PUBLICA)
        self.assertEqual(e["edicion"], "gratis")
        self.assertIn("firma", e["motivo"])

    def test_version_posterior_a_las_actualizaciones_es_gratis(self):
        self.ruta.write_text(emitida())
        e = licencia.estado(self.ruta, PUBLICA, fecha_version=date(2028, 1, 1))
        self.assertEqual(e["edicion"], "gratis")
        self.assertIn("2027-11-28", e["motivo"])

    def test_ruta_que_es_carpeta_no_lanza(self):
        self.assertEqual(licencia.estado(Path(self.tmp.name), PUBLICA)["edicion"], "gratis")


class TestHerramientaVendedor(unittest.TestCase):
    def test_generar_claves_no_sobrescribe_y_protege_el_archivo(self):
        with tempfile.TemporaryDirectory() as tmp:
            clave = Path(tmp) / "sub" / "clave.hex"
            with unittest.mock.patch("sys.stdout"):
                self.assertEqual(licencia._main(["generar-claves", "--clave", str(clave)]), 0)
            if os.name != "nt":   # en Windows el modo POSIX no refleja las ACL (NTFS devuelve 0o666)
                self.assertEqual(clave.stat().st_mode & 0o777, 0o600)
            original = clave.read_text()
            with unittest.mock.patch("sys.stderr"):
                self.assertEqual(licencia._main(["generar-claves", "--clave", str(clave)]), 1)
            self.assertEqual(clave.read_text(), original)



if __name__ == "__main__":
    unittest.main()
