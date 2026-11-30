"""Pruebas de chat-ias.sh (iniciar / detener / estado) con un servidor de verdad pero IAs y navegador falsos."""

import hashlib
import http.client
import json
import os
import re
import socket
import stat
import subprocess
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
SCRIPT = RAIZ / "chat-ias.sh"


def puerto_libre():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@unittest.skipUnless(os.name == "posix", "chat-ias.sh es el lanzador POSIX; Windows se prueba con parley.py")
class Lanzador(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="chat-ias-lanzador-"))
        (self.tmp / "home").mkdir()
        bin_ = self.tmp / "bin"
        bin_.mkdir()
        self.abiertas = self.tmp / "navegador.txt"
        navegador = bin_ / "navegador-falso"
        navegador.write_text(f"#!/bin/sh\necho \"$1\" >> {self.abiertas}\n")
        navegador.chmod(0o755)
        self.puerto = puerto_libre()
        self.env = dict(
            os.environ, CHAT_IAS_SIN_AISLAMIENTO="1", HOME=str(self.tmp / "home"), PATH=f"{bin_}:/usr/bin:/bin",
            CHAT_IAS_PUERTO=str(self.puerto), CHAT_IAS_ESTADO=str(self.tmp / "estado"),
            CHAT_IAS_TRABAJO=str(self.tmp / "trabajo"), CHAT_IAS_NAVEGADOR=str(navegador),
            CHAT_IAS_SIN_AVISOS="1", CHAT_IAS_CONVERSACIONES=str(self.tmp / "conversaciones"))
        self.url = f"http://127.0.0.1:{self.puerto}/"

    def tearDown(self):
        self.correr("detener")

    def correr(self, orden):
        return subprocess.run(["sh", str(SCRIPT), orden], env=self.env, capture_output=True, text=True, timeout=30)

    def responde(self):
        try:
            return urllib.request.urlopen(self.url + 'salud', timeout=1).status == 200
        except OSError:
            return False

    def secreto(self):
        return (self.tmp / "estado" / "acceso.key").read_text().strip()

    def enlace_unico(self):
        """Un enlace de un solo uso nuevo, como el que el lanzador le pasa al navegador."""
        import sys
        sys.path.insert(0, str(RAIZ))
        import servidor
        return f"{self.url}?t={servidor.crear_enlace_unico(self.tmp / 'estado')}"

    def comprobar_enlaces(self, abiertos):
        """Cada enlace abierto es `<url>?t=<nonce>` (sin el secreto persistente) y el servidor aún lo reconoce."""
        patron = re.compile(r"^(--app=)?" + re.escape(self.url) + r"\?t=([A-Za-z0-9_-]{16,64})$")
        nonces = []
        for a in abiertos:
            m = patron.match(a)
            self.assertIsNotNone(m, a)
            self.assertNotIn(self.secreto(), a)
            nonces.append(m.group(2))
        self.assertEqual(len(set(nonces)), len(nonces), "cada apertura trae un enlace distinto")
        return nonces

    def pagina(self):
        """La página de inicio, pedida con un enlace de un solo uso (y la cookie que da), como la abre el navegador."""
        abridor = urllib.request.build_opener(urllib.request.HTTPCookieProcessor())
        return abridor.open(self.enlace_unico(), timeout=2).read().decode()

    def pid(self):
        return int((self.tmp / "estado" / "servidor.pid").read_text())

    def esperar_navegador(self, veces):
        for _ in range(50):
            if self.abiertas.exists() and len(self.abiertas.read_text().split()) >= veces:
                break
            time.sleep(0.1)
        return self.abiertas.read_text().split() if self.abiertas.exists() else []

    def test_iniciar_arranca_el_servidor_y_abre_el_navegador(self):
        r = self.correr("iniciar")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(self.responde())
        self.comprobar_enlaces(self.esperar_navegador(1))
        self.assertIn("En marcha", self.correr("estado").stdout)
        self.assertTrue((self.tmp / "trabajo").is_dir(), "crea la carpeta de trabajo")

    def test_sin_el_enlace_secreto_la_pagina_no_se_sirve(self):
        self.correr("iniciar")
        with self.assertRaises(urllib.error.HTTPError) as c:
            urllib.request.urlopen(self.url, timeout=2)
        self.assertEqual(c.exception.code, 403)
        self.assertNotIn("chat-token", c.exception.read().decode())
        self.assertIn('name="chat-token"', self.pagina())

    def test_el_secreto_vive_en_un_archivo_privado_y_se_reutiliza(self):
        self.correr("iniciar")
        archivo = self.tmp / "estado" / "acceso.key"
        self.assertGreaterEqual(len(archivo.read_text().strip()), 32)
        self.assertEqual(stat.S_IMODE(archivo.stat().st_mode), 0o600)
        primero = archivo.read_text()
        self.correr("iniciar")
        self.assertEqual(archivo.read_text(), primero)

    def test_con_brave_se_abre_como_app_en_su_propia_ventana(self):
        carpeta = self.tmp / "otro-bin"
        carpeta.mkdir()
        brave = carpeta / "brave-origin"
        brave.write_text(f"#!/bin/sh\necho \"$1\" >> {self.abiertas}\n")
        brave.chmod(0o755)
        self.env["CHAT_IAS_NAVEGADOR"] = str(brave)
        self.correr("iniciar")
        abiertos = self.esperar_navegador(1)
        self.assertEqual(len(abiertos), 1)
        self.assertTrue(abiertos[0].startswith("--app="))
        self.comprobar_enlaces(abiertos)

    def test_iniciar_dos_veces_no_arranca_otro_servidor(self):
        self.correr("iniciar")
        primero = self.pid()
        r = self.correr("iniciar")
        self.assertEqual(r.returncode, 0)
        self.assertEqual(self.pid(), primero)
        self.comprobar_enlaces(self.esperar_navegador(2))

    def test_detener_apaga_y_libera_el_puerto(self):
        self.correr("iniciar")
        pid = self.pid()
        r = self.correr("detener")
        self.assertEqual(r.returncode, 0)
        self.assertFalse(self.responde())
        self.assertFalse(Path(f"/proc/{pid}").exists())
        self.assertFalse((self.tmp / "estado" / "servidor.pid").exists())
        self.assertIn("Apagado", self.correr("estado").stdout)

    def test_detener_tambien_corta_a_la_ia_que_estaba_respondiendo(self):
        # agy falso que se queda «pensando»: apunta su pid y espera un minuto
        agy = self.tmp / "bin" / "agy"
        agy.write_text(f"#!/bin/sh\necho $$ > {self.tmp}/agy.pid\nexec sleep 60\n")
        agy.chmod(0o755)
        self.correr("iniciar")
        pagina = self.pagina()
        clave = pagina.split('name="chat-token" content="', 1)[1].split('"', 1)[0]
        cabeceras = {"X-Chat-Token": clave, "Content-Type": "application/json",
                     "Cookie": f"parley_{self.puerto}={hashlib.sha256(('parley-sesion:' + self.secreto()).encode()).hexdigest()}"}
        c = http.client.HTTPConnection("127.0.0.1", self.puerto, timeout=5)
        c.request("POST", "/mensaje", body=b'{"texto": "hola"}', headers=cabeceras)
        conv = json.loads(c.getresponse().read())["conv"]
        c.request("POST", "/responder", body=json.dumps({"ia": "gemini", "conv": conv}).encode(), headers=cabeceras)
        for _ in range(50):
            if (self.tmp / "agy.pid").exists():
                break
            time.sleep(0.1)
        hijo = int((self.tmp / "agy.pid").read_text())
        self.assertTrue(Path(f"/proc/{hijo}").exists())
        self.correr("detener")
        c.close()
        time.sleep(0.3)
        estado = Path(f"/proc/{hijo}/stat")
        self.assertTrue(not estado.exists() or estado.read_text().split()[2] == "Z", "agy sigue vivo")

    def test_un_pid_viejo_tras_reiniciar_el_equipo_no_impide_arrancar(self):
        estado = self.tmp / "estado"
        estado.mkdir()
        (estado / "servidor.pid").write_text(str(os.getpid()))   # existe, pero no es nuestro servidor
        r = self.correr("iniciar")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(self.responde())
        self.assertNotEqual(self.pid(), os.getpid())

    def test_si_otro_programa_usa_el_puerto_avisa_y_no_abre_nada(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", self.puerto))
            s.listen()
            r = self.correr("iniciar")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("ocupado", r.stdout + r.stderr)
        self.assertFalse(self.abiertas.exists())

    def test_detener_sin_nada_en_marcha_no_falla(self):
        r = self.correr("detener")
        self.assertEqual(r.returncode, 0)
        self.assertIn("no estaba en marcha", r.stdout)


if __name__ == "__main__":
    unittest.main()
