"""M-4: config.json, uso.json, conversaciones/ y adjuntos/ quedan privados (0600 / 0700) en POSIX.

Ejecutar desde la raíz:  PYTHONPATH=.:tests python3 -m unittest tests.test_permisos_privados
"""

import importlib.util
import io
import json
import os
import stat
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import test_servidor  # noqa: F401  (aísla HOME y prepara el módulo servidor)
from test_servidor import servidor

POSIX = os.name != "nt"
RAIZ = Path(__file__).resolve().parent.parent
PNG_MINIMO = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


def modo(ruta):
    return stat.S_IMODE(os.stat(ruta).st_mode)


@unittest.skipUnless(POSIX, "permisos POSIX")
class PermisosPrivados(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="permisos-"))
        self.addCleanup(__import__("shutil").rmtree, self.tmp, True)
        for nombre, valor in (("ARCHIVO_CONFIG", self.tmp / "config.json"),
                              ("ARCHIVO_USO", self.tmp / "uso.json"),
                              ("ADJUNTOS", self.tmp / "adjuntos")):
            p = mock.patch.object(servidor, nombre, valor)
            p.start()
            self.addCleanup(p.stop)
        self.convs = self.tmp / "conversaciones"
        p = mock.patch.dict(os.environ, {"CHAT_IAS_CONVERSACIONES": str(self.convs)})
        p.start()
        self.addCleanup(p.stop)

    def test_guardar_config_0600(self):
        servidor.guardar_config({"consentimiento_terceros": True})
        self.assertEqual(modo(servidor.ARCHIVO_CONFIG), 0o600)

    def test_guardar_config_corrige_modo_previo(self):
        servidor.ARCHIVO_CONFIG.with_suffix(".tmp").write_text("{}")
        os.chmod(servidor.ARCHIVO_CONFIG.with_suffix(".tmp"), 0o644)
        servidor.guardar_config({"consentimiento_terceros": True})
        self.assertEqual(modo(servidor.ARCHIVO_CONFIG), 0o600)

    def test_guardar_uso_0600(self):
        servidor.guardar_uso()
        self.assertEqual(modo(servidor.ARCHIVO_USO), 0o600)

    def test_guardar_conversacion_0600_y_carpeta_0700(self):
        conv = {"id": "1700000000001", "creada": 1.0,
                "mensajes": [{"autor": "Tú", "texto": "hola"}]}
        servidor.guardar(conv)
        archivo = self.convs / "1700000000001.json"
        self.assertTrue(archivo.is_file())
        self.assertEqual(modo(archivo), 0o600)
        self.assertEqual(modo(self.convs), 0o700)

    def test_endurecer_existentes(self):
        servidor.ARCHIVO_CONFIG.write_text("{}")
        servidor.ARCHIVO_USO.write_text("{}")
        self.convs.mkdir()
        servidor.ADJUNTOS.mkdir()
        os.chmod(servidor.ARCHIVO_CONFIG, 0o644)
        os.chmod(servidor.ARCHIVO_USO, 0o644)
        os.chmod(self.convs, 0o755)
        os.chmod(servidor.ADJUNTOS, 0o755)
        (self.convs / "1.json").write_text("{}")
        os.chmod(self.convs / "1.json", 0o644)
        servidor.endurecer_permisos_existentes()
        self.assertEqual(modo(servidor.ARCHIVO_CONFIG), 0o600)
        self.assertEqual(modo(servidor.ARCHIVO_USO), 0o600)
        self.assertEqual(modo(self.convs), 0o700)
        self.assertEqual(modo(servidor.ADJUNTOS), 0o700)
        self.assertEqual(modo(self.convs / "1.json"), 0o600)

    def test_endurecer_sin_archivos_no_falla(self):
        servidor.endurecer_permisos_existentes()

    def test_endurecer_error_de_chmod_no_rompe(self):
        servidor.ARCHIVO_CONFIG.write_text("{}")
        with mock.patch.object(servidor.os, "chmod", side_effect=PermissionError("no")):
            servidor.endurecer_permisos_existentes()


class PermisosEnWindows(unittest.TestCase):
    def test_nt_no_hace_nada(self):
        tmp = Path(tempfile.mkdtemp(prefix="permisos-nt-"))
        self.addCleanup(__import__("shutil").rmtree, tmp, True)
        cfg = tmp / "config.json"
        cfg.write_text("{}")
        os.chmod(cfg, 0o644)
        antes = modo(cfg)   # en Windows chmod solo maneja el bit de solo lectura: no vuelve 0o644
        with mock.patch.object(servidor, "ARCHIVO_CONFIG", cfg), \
                mock.patch.object(servidor.os, "name", "nt"), \
                mock.patch.object(servidor.os, "chmod") as chmod:
            servidor.endurecer_permisos_existentes()
        chmod.assert_not_called()
        self.assertEqual(modo(cfg), antes)


class _Aislado(unittest.TestCase):
    """Carpetas temporales y rutas del servidor parcheadas (ADJUNTOS, TRABAJO, ESTADO...)."""
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="permisos-"))
        self.addCleanup(__import__("shutil").rmtree, self.tmp, True)
        self.trabajo = self.tmp / "trabajo"
        self.trabajo.mkdir()
        self.estado = self.tmp / "estado"
        self.estado.mkdir()
        self.fuera = self.tmp / "fuera"
        self.fuera.mkdir()
        for nombre, valor in (("ARCHIVO_CONFIG", self.tmp / "config.json"),
                              ("ARCHIVO_USO", self.tmp / "uso.json"),
                              ("TRABAJO", self.trabajo),
                              ("ADJUNTOS", self.tmp / "adjuntos"),
                              ("CARPETA_TEMPORAL", self.tmp / "temporal"),
                              ("ESTADO", self.estado)):
            p = mock.patch.object(servidor, nombre, valor)
            p.start()
            self.addCleanup(p.stop)
        self.convs = self.tmp / "conversaciones"
        p = mock.patch.dict(os.environ, {"CHAT_IAS_CONVERSACIONES": str(self.convs)})
        p.start()
        self.addCleanup(p.stop)


@unittest.skipIf(os.name == "nt", "permisos POSIX")
class SubidaPrivada(_Aislado):
    def test_subir_deja_adjunto_0600_y_carpeta_0700(self):
        datos = b"a,b\n1,2\n"
        respuestas = []
        falso = SimpleNamespace(
            headers={"Content-Length": str(len(datos))}, path="/subir?nombre=datos.csv",
            rfile=io.BytesIO(datos), close_connection=False,
            _json=lambda d, *a, **k: respuestas.append(d))
        servidor.Manejador._subir(falso)
        nombre = respuestas[0]["nombre"]
        self.assertEqual(modo(servidor.ADJUNTOS), 0o700)
        self.assertEqual(modo(servidor.ADJUNTOS / nombre), 0o600)
        self.assertEqual((servidor.ADJUNTOS / nombre).read_bytes(), datos)
        self.assertEqual([p.name for p in servidor.ADJUNTOS.iterdir()], [nombre], "sin .subiendo-* sobrante")


@unittest.skipIf(os.name == "nt", "permisos POSIX")
class ImagenesDePrivadas(_Aislado):
    def imagen_en_trabajo(self):
        origen = self.trabajo / "generada.png"
        origen.write_bytes(PNG_MINIMO)
        os.chmod(origen, 0o644)
        return origen

    def test_copia_0600_y_carpeta_0700(self):
        origen = self.imagen_en_trabajo()
        nombres = servidor.imagenes_de(f"Hecho: {origen}")
        self.assertEqual(nombres, ["generada.png"])
        copia = servidor.ADJUNTOS / "generada.png"
        self.assertEqual(copia.read_bytes(), PNG_MINIMO)
        self.assertEqual(modo(copia), 0o600)
        self.assertEqual(modo(servidor.ADJUNTOS), 0o700)

    def test_no_escribe_a_traves_de_un_symlink_colgante(self):
        origen = self.imagen_en_trabajo()
        servidor.ADJUNTOS.mkdir()
        destino_enlace = self.fuera / "objetivo.png"          # no existe: el enlace queda colgante
        (servidor.ADJUNTOS / "generada.png").symlink_to(destino_enlace)
        nombres = servidor.imagenes_de(f"Hecho: {origen}")
        self.assertFalse(destino_enlace.exists(), "se escribió a través del symlink")
        self.assertTrue((servidor.ADJUNTOS / "generada.png").is_symlink())
        self.assertEqual(len(nombres), 1)
        self.assertNotEqual(nombres[0], "generada.png")
        self.assertEqual(modo(servidor.ADJUNTOS / nombres[0]), 0o600)

    def test_no_pisa_el_destino_de_un_symlink_existente(self):
        origen = self.imagen_en_trabajo()
        servidor.ADJUNTOS.mkdir()
        objetivo = self.fuera / "secreto.txt"
        objetivo.write_text("intacto")
        os.chmod(objetivo, 0o644)
        (servidor.ADJUNTOS / "generada.png").symlink_to(objetivo)
        servidor.imagenes_de(f"Hecho: {origen}")
        self.assertEqual(objetivo.read_text(), "intacto")
        self.assertEqual(modo(objetivo), 0o644)

    def test_si_la_copia_falla_no_deja_archivo_a_medias(self):
        origen = self.imagen_en_trabajo()
        with mock.patch.object(servidor.shutil, "copyfileobj", side_effect=OSError("disco lleno")):
            nombres = servidor.imagenes_de(f"Hecho: {origen}")
        self.assertEqual(nombres, [])
        self.assertFalse((servidor.ADJUNTOS / "generada.png").exists())


@unittest.skipIf(os.name == "nt", "permisos POSIX")
class EndurecerAmpliado(_Aislado):
    def test_archivos_de_adjuntos_pasan_a_0600(self):
        servidor.ADJUNTOS.mkdir()
        for n in ("a.png", "b.pdf"):
            (servidor.ADJUNTOS / n).write_bytes(b"x")
            os.chmod(servidor.ADJUNTOS / n, 0o644)
        servidor.endurecer_permisos_existentes()
        self.assertEqual(modo(servidor.ADJUNTOS / "a.png"), 0o600)
        self.assertEqual(modo(servidor.ADJUNTOS / "b.pdf"), 0o600)

    def test_log_y_pid_pasan_a_0600(self):
        for n in ("servidor.log", "servidor.pid"):
            (self.estado / n).write_text("x")
            os.chmod(self.estado / n, 0o644)
        servidor.endurecer_permisos_existentes()
        self.assertEqual(modo(self.estado / "servidor.log"), 0o600)
        self.assertEqual(modo(self.estado / "servidor.pid"), 0o600)

    def test_symlinks_no_cambian_el_modo_del_destino(self):
        externo = self.fuera / "externo.txt"
        externo.write_text("x")
        os.chmod(externo, 0o644)
        self.convs.mkdir()
        servidor.ADJUNTOS.mkdir()
        (self.convs / "enlace.json").symlink_to(externo)
        (servidor.ADJUNTOS / "enlace.png").symlink_to(externo)
        (self.estado / "servidor.log").symlink_to(externo)
        servidor.endurecer_permisos_existentes()
        self.assertEqual(modo(externo), 0o644)


def _cargar_importar_claude():
    spec = importlib.util.spec_from_file_location("importar_claude_m4", RAIZ / "importar-claude.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@unittest.skipIf(os.name == "nt", "permisos POSIX")
class ImportadoresPrivados(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="permisos-imp-"))
        self.addCleanup(__import__("shutil").rmtree, self.tmp, True)
        if str(RAIZ) not in sys.path:
            sys.path.insert(0, str(RAIZ))
        import importar_web
        self.web = importar_web
        self.claude = _cargar_importar_claude()

    def modulos(self):
        return (("importar_web", self.web), ("importar-claude", self.claude))

    def test_escribir_privado_0600(self):
        for nombre, mod in self.modulos():
            with self.subTest(nombre):
                destino = self.tmp / f"{nombre}.json"
                mod._escribir_privado(destino, "{}")
                self.assertEqual(modo(destino), 0o600)
                self.assertEqual(destino.read_text(encoding="utf-8"), "{}")
                self.assertFalse(destino.with_suffix(".tmp").exists())

    def test_escribir_privado_corrige_tmp_previo_0644(self):
        for nombre, mod in self.modulos():
            with self.subTest(nombre):
                destino = self.tmp / f"{nombre}-previo.json"
                tmp = destino.with_suffix(".tmp")
                tmp.write_text("viejo")
                os.chmod(tmp, 0o644)
                mod._escribir_privado(destino, "nuevo")
                self.assertEqual(modo(destino), 0o600)
                self.assertEqual(destino.read_text(encoding="utf-8"), "nuevo")

    def test_carpeta_privada_0700_incluida_una_previa_abierta(self):
        for nombre, mod in self.modulos():
            with self.subTest(nombre):
                nueva = self.tmp / nombre / "a" / "b"
                mod._carpeta_privada(nueva)
                self.assertEqual(modo(nueva), 0o700)
                abierta = self.tmp / f"{nombre}-abierta"
                abierta.mkdir()
                os.chmod(abierta, 0o755)
                mod._carpeta_privada(abierta)
                self.assertEqual(modo(abierta), 0o700)

    def test_importar_web_completo_deja_0600_y_0700(self):
        zip_ = self.tmp / "data.zip"
        conv = [{"uuid": "c1", "name": "Hola", "created_at": "2026-10-01T10:00:00Z",
                 "updated_at": "2026-10-02T10:00:00Z",
                 "chat_messages": [
                     {"uuid": "m1", "sender": "human", "text": "hola", "created_at": "2026-10-01T10:00:00Z",
                      "content": [{"type": "text", "text": "hola"}]},
                     {"uuid": "m2", "sender": "assistant", "text": "buenas", "created_at": "2026-10-01T10:00:01Z",
                      "content": [{"type": "text", "text": "buenas"}]}]}]
        with zipfile.ZipFile(zip_, "w") as z:
            z.writestr("d/conversations.json", json.dumps(conv))
        destino, trabajo = self.tmp / "conversaciones", self.tmp / "trabajo"
        r = self.web.importar(zip_, destino, trabajo, avisar=lambda *_: None)
        self.assertEqual(r["importadas"], 1)
        self.assertEqual(modo(destino), 0o700)
        archivos = list(destino.glob("*.json"))
        self.assertEqual(len(archivos), 1)
        self.assertEqual(modo(archivos[0]), 0o600)
        self.assertEqual(list(destino.glob("*.tmp")), [])


if __name__ == "__main__":
    unittest.main()
