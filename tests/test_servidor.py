"""Pruebas del servidor con IAs falsas: no se llama a Claude ni a Antigravity de verdad.

Ejecutar desde la carpeta del proyecto:  python3 -m unittest discover -s tests -v
"""

import base64
import http.client
import json
from urllib.parse import quote
import socket
import os
import shutil
import stat
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="chat-ias-pruebas-"))
os.environ["HOME"] = str(TMP / "home")          # que no lea las skills reales del usuario
os.environ.pop("CLAUDE_MEM_EXCLUDED_PROJECTS", None)   # el chat real la define: que no contamine las pruebas
(TMP / "home").mkdir()
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("CHAT_IAS_SIN_AISLAMIENTO", "1")   # las IAs falsas viven en /tmp, que bwrap oculta; el aislamiento real se prueba en test_aislamiento
import servidor  # noqa: E402
from utiles_cli_falsa import crear_cli_falsa  # noqa: E402
servidor.HOME = TMP / "home"

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=")


def programa_falso(nombre, cuerpo):
    ruta = TMP / "bin" / nombre
    ruta.parent.mkdir(exist_ok=True)
    ruta.write_text("#!/bin/sh\n" + cuerpo, encoding="utf-8")
    ruta.chmod(ruta.stat().st_mode | stat.S_IEXEC)
    return str(ruta)


def programa_falso_py(nombre, codigo):
    return crear_cli_falsa(TMP / "bin", nombre, codigo)


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.carpeta = TMP / "app"
        cls.carpeta.mkdir(exist_ok=True)
        for nombre in ("index.html", "estilos-basico.css", "manifest.webmanifest", "sw.js",
                       *sorted(servidor.SCRIPTS_PROPIOS)):
            shutil.copy(RAIZ / nombre, cls.carpeta / nombre)
        (cls.carpeta / "iconos").mkdir(exist_ok=True)
        for icono in ("chat-ias.svg", "chat-ias-192.png", "chat-ias-512.png"):
            shutil.copy(RAIZ / "iconos" / icono, cls.carpeta / "iconos" / icono)
        servidor.CARPETA = cls.carpeta
        servidor.HOME = TMP / "home"
        (TMP / "home").mkdir(exist_ok=True)
        servidor.TRABAJO = TMP / "trabajo"
        servidor.ADJUNTOS = servidor.TRABAJO / "adjuntos"
        servidor.CARPETA_TEMPORAL = TMP / "temporal"      # que /tmp entero no cuente como carpeta permitida
        servidor.CARPETA_TEMPORAL.mkdir(exist_ok=True)
        servidor.ARCHIVO_CONFIG = cls.carpeta / "config.json"
        servidor.ARCHIVO_USO = cls.carpeta / "uso.json"   # que los tests no toquen el uso real
        servidor.SECRETO_ACCESO = "secreto-de-prueba"
        servidor.ESTADO = TMP / "estado"      # los enlaces de un solo uso viven aquí, no en el estado real
        # agy falso que tarda un poco (para ver que el servidor no se bloquea entero)
        # y apunta en qué carpeta lo lanzaron y con qué prompt.
        servidor.AGY = programa_falso_py(
            "agy",
            f"""
            import os, sys, time
            from pathlib import Path
            Path({str(TMP / "agy-cwd.txt")!r}).write_text(os.getcwd() + "\\n", encoding="utf-8")
            Path({str(TMP / "agy-prompt.txt")!r}).write_text(sys.stdin.read(), encoding="utf-8")
            Path({str(TMP / "agy-env.txt")!r}).write_text(os.environ.get("CLAUDE_MEM_EXCLUDED_PROJECTS", ""), encoding="utf-8")
            time.sleep(1.5)
            print('{{"event":"result","result":{{"status":"SUCCESS","response":"hola"}}}}', flush=True)
            """,
        )
        servidor.CLAUDE = programa_falso_py(
            "claude",
            f"""
            import sys
            from pathlib import Path
            Path({str(TMP / "claude-prompt.txt")!r}).write_text(sys.stdin.read(), encoding="utf-8")
            print('{{"type":"result","result":"hola"}}', flush=True)
            """,
        )
        cls.srv = servidor.ThreadingHTTPServer(("127.0.0.1", 0), servidor.Manejador)
        cls.puerto = cls.srv.server_address[1]
        servidor.PUERTO = cls.puerto
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def setUp(self):
        permisos_previos = servidor.PERMISOS_SESION
        self.addCleanup(setattr, servidor, "PERMISOS_SESION", permisos_previos)
        servidor.PERMISOS_SESION = {k: servidor.CONFIG_INICIAL[k] for k in servidor.CLAVES_PERMISOS}
        servidor.ARCHIVO_CONFIG.unlink(missing_ok=True)
        servidor.conversaciones.clear()
        servidor.turnos.clear()
        servidor.rondas.clear()
        shutil.rmtree(servidor.carpeta_conversaciones(), ignore_errors=True)

    def pedir(self, metodo, ruta, cuerpo=None, cabeceras=None, crudo=None, sesion=True):
        """sesion=False simula a quien llega sin haber pasado por el enlace del lanzador."""
        c = http.client.HTTPConnection("127.0.0.1", self.puerto, timeout=10)
        datos = crudo if crudo is not None else (json.dumps(cuerpo).encode() if cuerpo is not None else None)
        h = {"Host": f"127.0.0.1:{self.puerto}"}
        if sesion:
            nombre, valor = servidor.cookie_de_sesion()
            h["Cookie"] = f"{nombre}={valor}"
        h.update(cabeceras or {})
        c.request(metodo, ruta, body=datos, headers=h)
        r = c.getresponse()
        contenido = r.read()
        c.close()
        return r.status, contenido, r

    def token(self):
        _, pagina, _ = self.pedir("GET", "/")
        marca = b'name="chat-token" content="'
        self.assertIn(marca, pagina, "la página debe llevar la clave de esta sesión")
        return pagina.split(marca, 1)[1].split(b'"', 1)[0].decode()

    def nueva(self, h, texto, conv=None):
        """Manda un mensaje (en una conversación nueva si conv=None) y devuelve el id de la conversación."""
        estado, cuerpo, _ = self.pedir("POST", "/mensaje", {"texto": texto, "conv": conv}, h)
        self.assertEqual(estado, 200, cuerpo)
        return json.loads(cuerpo)["conv"]

    def mensajes(self, conv):
        return [(m["autor"], m["texto"]) for m in servidor.leer_conversacion(conv)["mensajes"]]

    def responder(self, h, conv, ia="gemini"):
        return self.pedir("POST", "/responder", {"ia": ia, "conv": conv}, h)

    def en_hilo(self, *args):
        res = {}
        hilo = threading.Thread(target=lambda: res.update(r=self.responder(*args)))
        hilo.start()
        return hilo, res

    def propias(self, **extra):
        h = {"X-Chat-Token": self.token(), "Origin": f"http://127.0.0.1:{self.puerto}"}
        h.update(extra)
        return h


class PeticionesDeOtrasPaginas(Base):
    """Una web cualquiera abierta en el navegador no debe poder manejar el chat."""

    def test_sin_clave_no_se_cambia_la_configuracion(self):
        estado, _, _ = self.pedir("POST", "/config", {"sin_permisos": True},
                                  {"Content-Type": "text/plain", "Origin": "http://127.0.0.1:8899"})
        self.assertEqual(estado, 403)
        self.assertFalse(servidor.leer_config()["sin_permisos"])

    def test_sin_clave_no_se_activan_mcp(self):
        # Una IA dentro del aislamiento (o una web ajena) no puede darse a sí misma acceso a un MCP:
        # ni sin token, ni con cookie pero sin token, ni con token y otro origen.
        intentos = (
            {},
            {"Content-Type": "application/json"},
            self.propias(Origin="http://127.0.0.1:8899"),
        )
        for cabeceras in intentos:
            with self.subTest(cabeceras=sorted(cabeceras)):
                estado, _, _ = self.pedir("POST", "/config", {"mcp_permitidos": ["stitch"]}, cabeceras)
                self.assertEqual(estado, 403)
                self.assertEqual(servidor.leer_config()["mcp_permitidos"], [])
        # sin cookie de sesión tampoco
        estado, _, _ = self.pedir("POST", "/config", {"mcp_permitidos": ["stitch"]}, sesion=False)
        self.assertEqual(estado, 403)
        self.assertEqual(servidor.leer_config()["mcp_permitidos"], [])

    def test_sin_clave_no_se_lanza_ninguna_ia(self):
        estado, _, _ = self.pedir("POST", "/responder", {"ia": "gemini"}, {"Content-Type": "text/plain"})
        self.assertEqual(estado, 403)
        self.assertEqual(servidor.listar_conversaciones(), [])

    def test_sin_clave_no_se_escribe_en_el_historial(self):
        estado, _, _ = self.pedir("POST", "/mensaje", {"texto": "hola"})
        self.assertEqual(estado, 403)
        self.assertEqual(servidor.listar_conversaciones(), [])

    def test_con_clave_pero_desde_otro_origen_se_rechaza(self):
        estado, _, _ = self.pedir("POST", "/mensaje", {"texto": "hola"},
                                  self.propias(Origin="http://127.0.0.1:8899"))
        self.assertEqual(estado, 403)

    def test_otro_nombre_de_servidor_se_rechaza_aunque_sea_lectura(self):
        # Defensa contra «DNS rebinding»: un dominio ajeno que apunta a 127.0.0.1.
        estado, _, _ = self.pedir("GET", "/estado", cabeceras={"Host": f"malo.example:{self.puerto}"})
        self.assertEqual(estado, 403)
        estado, _, _ = self.pedir("GET", "/", cabeceras={"Host": f"malo.example:{self.puerto}"})
        self.assertEqual(estado, 403)

    def test_el_historial_no_se_lee_sin_clave(self):
        estado, _, _ = self.pedir("GET", "/estado")
        self.assertEqual(estado, 403)

    def test_skills_y_modelos_tampoco_sin_clave(self):
        for ruta in ("/skills", "/modelos"):
            estado, _, _ = self.pedir("GET", ruta)
            self.assertEqual(estado, 403, ruta)

    def test_la_pagina_y_sus_archivos_se_sirven(self):
        for ruta in ("/", "/app.js", "/estilos.css"):
            estado, _, _ = self.pedir("GET", ruta)
            self.assertEqual(estado, 200, ruta)

    def test_otra_web_no_puede_incrustar_ni_sondear_adjuntos(self):
        servidor.ADJUNTOS.mkdir(exist_ok=True)
        (servidor.ADJUNTOS / "captura.png").write_bytes(PNG)
        for sitio in ("cross-site", "same-site"):     # same-site = 127.0.0.1 en otro puerto
            estado, _, _ = self.pedir("GET", "/adjuntos/captura.png", cabeceras={"Sec-Fetch-Site": sitio})
            self.assertEqual(estado, 403, sitio)
        for sitio in ("same-origin", "none"):          # la propia página, o abrirla en una pestaña
            estado, datos, _ = self.pedir("GET", "/adjuntos/captura.png", cabeceras={"Sec-Fetch-Site": sitio})
            self.assertEqual((estado, datos), (200, PNG), sitio)

    def test_la_pagina_propia_funciona_con_su_clave(self):
        h = self.propias()
        conv = self.nueva(h, "hola")
        self.assertEqual(self.pedir("GET", "/estado", cabeceras=h)[0], 200)
        estado, cuerpo, _ = self.pedir("POST", "/reanudar", {"id": conv}, h)
        self.assertEqual(estado, 200)
        self.assertEqual(json.loads(cuerpo)["historial"][-1]["texto"], "hola")

    def test_tambien_vale_localhost(self):
        h = self.propias(Host=f"localhost:{self.puerto}", Origin=f"http://localhost:{self.puerto}")
        estado, _, _ = self.pedir("POST", "/mensaje", {"texto": "hola"}, h)
        self.assertEqual(estado, 200)

    def test_el_icono_se_sirve_como_svg(self):
        estado, datos, r = self.pedir("GET", "/icono.svg")
        self.assertEqual(estado, 200)
        self.assertTrue(r.getheader("Content-Type").startswith("image/svg+xml"))
        self.assertIn(b"<svg", datos)
        _, pagina, _ = self.pedir("GET", "/")
        self.assertIn(b'<link rel="icon" href="/icono.svg"', pagina)

    def test_una_ruta_que_no_existe_da_404_y_no_pide_clave(self):
        estado, _, _ = self.pedir("GET", "/favicon.ico")
        self.assertEqual(estado, 404)

    def test_la_pagina_no_se_puede_meter_en_un_marco(self):
        _, _, r = self.pedir("GET", "/")
        self.assertIn("frame-ancestors 'none'", r.getheader("Content-Security-Policy") or "")


class Pwa(Base):
    """Manifiesto, iconos y service worker mínimo para instalar Parley como PWA."""

    def test_manifest_se_sirve_sin_sesion_y_con_tipo_valido(self):
        estado, datos, r = self.pedir("GET", "/manifest.webmanifest", sesion=False)
        self.assertEqual(estado, 200)
        self.assertTrue((r.getheader("Content-Type") or "").startswith("application/manifest+json"))
        manifest = json.loads(datos)
        self.assertEqual(manifest["name"], "Parley")
        self.assertEqual(manifest["start_url"], "/")
        self.assertEqual(manifest["scope"], "/")
        self.assertEqual(manifest["display"], "standalone")
        srcs = [ic["src"] for ic in manifest["icons"]]
        self.assertIn("/iconos/chat-ias-192.png", srcs)
        self.assertIn("/iconos/chat-ias-512.png", srcs)

    def test_sw_se_sirve_sin_sesion_y_sin_cache(self):
        estado, _, r = self.pedir("GET", "/sw.js", sesion=False)
        self.assertEqual(estado, 200)
        self.assertTrue((r.getheader("Content-Type") or "").startswith("text/javascript"))
        self.assertEqual(r.getheader("Cache-Control"), "no-store")

    def test_iconos_pwa_se_sirven_como_png_sin_sesion(self):
        for ruta in ("/iconos/chat-ias-192.png", "/iconos/chat-ias-512.png"):
            estado, datos, r = self.pedir("GET", ruta, sesion=False)
            self.assertEqual(estado, 200, ruta)
            self.assertEqual(r.getheader("Content-Type"), "image/png", ruta)
            self.assertTrue(datos.startswith(b"\x89PNG\r\n\x1a\n"), ruta)

    def test_pwa_publicos_bloquean_peticiones_de_otros_sitios(self):
        for ruta in ("/manifest.webmanifest", "/sw.js", "/iconos/chat-ias-192.png"):
            for sitio in ("cross-site", "same-site"):
                estado, _, _ = self.pedir("GET", ruta, sesion=False, cabeceras={"Sec-Fetch-Site": sitio})
                self.assertEqual(estado, 403, (ruta, sitio))

    def test_pwa_js_requiere_sesion_y_la_pagina_lo_enlaza(self):
        self.assertEqual(self.pedir("GET", "/pwa.js", sesion=False)[0], 403)
        self.assertEqual(self.pedir("GET", "/pwa.js")[0], 200)
        _, pagina, _ = self.pedir("GET", "/")
        self.assertIn(b'<link rel="manifest" href="/manifest.webmanifest">', pagina)
        self.assertIn(b'<meta name="theme-color" content="#161925">', pagina)
        self.assertIn(b'<script src="/pwa.js" defer></script>', pagina)


class AccesoALaPagina(Base):
    """La clave de sesión viaja en la página: solo quien trae el enlace secreto del lanzador la recibe."""

    def test_sin_sesion_la_pagina_no_entrega_la_clave(self):
        for ruta in ("/", "/index.html", "/app/", "/app/chat"):
            estado, cuerpo, _ = self.pedir("GET", ruta, sesion=False)
            self.assertEqual(estado, 403, ruta)
            self.assertNotIn(servidor.CLAVE.encode(), cuerpo, ruta)
            self.assertNotIn(b"chat-token", cuerpo, ruta)

    def test_sin_sesion_tampoco_se_lee_nada_mas(self):
        for ruta in ("/estado", "/diagnostico", "/conversaciones", "/cuotas", "/documentos/arbol",
                     "/ronda/eventos", "/adjuntos/x.png", "/app.js", "/estilos.css"):
            estado, _, _ = self.pedir("GET", ruta, sesion=False)
            self.assertEqual(estado, 403, ruta)

    def test_un_secreto_equivocado_no_da_sesion(self):
        estado, _, r = self.pedir("GET", "/?t=otro", sesion=False)
        self.assertEqual(estado, 403)
        self.assertIsNone(r.getheader("Set-Cookie"))

    def test_el_secreto_correcto_da_una_cookie_privada_y_quita_el_secreto_de_la_url(self):
        estado, _, r = self.pedir("GET", f"/?t={servidor.crear_enlace_unico()}", sesion=False)
        self.assertEqual(estado, 302)
        self.assertEqual(r.getheader("Location"), "/")
        cookie = r.getheader("Set-Cookie")
        nombre, valor = servidor.cookie_de_sesion()
        self.assertTrue(cookie.startswith(f"{nombre}={valor}"), cookie)
        for atributo in ("HttpOnly", "SameSite=Strict", "Path=/"):
            self.assertIn(atributo, cookie)
        self.assertNotIn("secreto-de-prueba", cookie)

    def test_el_secreto_se_quita_y_se_conserva_el_resto_de_la_consulta(self):
        _, _, r = self.pedir("GET", f"/app/chat?x=1&t={servidor.crear_enlace_unico()}&y=2", sesion=False)
        self.assertEqual(r.getheader("Location"), "/app/chat?x=1&y=2")

    def test_la_redireccion_nunca_sale_del_servidor_ni_inyecta_cabeceras(self):
        for ruta in ("//ejemplo.com/", "/%0d%0aSet-Cookie:x=1", "/%5cejemplo.com", "/a%00b"):
            _, _, r = self.pedir("GET", f"{ruta}?t={servidor.crear_enlace_unico()}", sesion=False)
            destino = r.getheader("Location")
            self.assertTrue(destino.startswith("/") and not destino.startswith("//"), (ruta, destino))
            self.assertNotIn("\n", destino)
            self.assertNotIn("Set-Cookie:x", "".join(f"{k}:{v}" for k, v in r.getheaders()), ruta)

    def test_el_secreto_persistente_ya_no_vale_en_la_url(self):
        estado, _, r = self.pedir("GET", "/?t=secreto-de-prueba", sesion=False)
        self.assertEqual(estado, 403)
        self.assertIsNone(r.getheader("Set-Cookie"))

    def test_el_enlace_vale_una_sola_vez(self):
        nonce = servidor.crear_enlace_unico()
        self.assertEqual(self.pedir("GET", f"/?t={nonce}", sesion=False)[0], 302)
        self.assertEqual(self.pedir("GET", f"/?t={nonce}", sesion=False)[0], 403)
        self.assertFalse((servidor.ESTADO / f"enlace-{nonce}").exists())

    def test_un_enlace_caducado_no_da_sesion_y_se_gasta(self):
        nonce = servidor.crear_enlace_unico()
        (servidor.ESTADO / f"enlace-{nonce}").write_text(f"{int(time.time()) - 1}\n")
        self.assertEqual(self.pedir("GET", f"/?t={nonce}", sesion=False)[0], 403)
        self.assertFalse((servidor.ESTADO / f"enlace-{nonce}").exists())

    def test_un_enlace_con_formato_roto_se_rechaza(self):
        nonce = servidor.crear_enlace_unico()
        (servidor.ESTADO / f"enlace-{nonce}").write_text("no-es-una-hora\n")
        self.assertEqual(self.pedir("GET", f"/?t={nonce}", sesion=False)[0], 403)

    def test_el_enlace_no_se_puede_usar_para_salir_de_la_carpeta(self):
        (servidor.ESTADO.parent / "enlace-fuera").write_text(f"{int(time.time()) + 30}\n")
        for t in ("../enlace-fuera", "..%2Fenlace-fuera", "%2e%2e/x", "a" * 200):
            self.assertEqual(self.pedir("GET", f"/?t={t}", sesion=False)[0], 403, t)
        self.assertTrue((servidor.ESTADO.parent / "enlace-fuera").exists())

    def test_dos_canjes_a_la_vez_solo_dejan_pasar_a_uno(self):
        for _ in range(5):
            nonce = servidor.crear_enlace_unico()
            resultados = []
            hilos = [threading.Thread(target=lambda: resultados.append(servidor.canjear_enlace_unico(nonce)))
                     for _ in range(8)]
            [h.start() for h in hilos]
            [h.join() for h in hilos]
            self.assertEqual(resultados.count(True), 1)

    def test_los_enlaces_viejos_sin_canjear_se_barren(self):
        viejo = servidor.crear_enlace_unico()
        antiguo = time.time() - servidor.NONCE_BARRIDO - 5
        os.utime(servidor.ESTADO / f"enlace-{viejo}", (antiguo, antiguo))
        fresco = servidor.crear_enlace_unico()
        servidor.barrer_enlaces()
        self.assertFalse((servidor.ESTADO / f"enlace-{viejo}").exists())
        self.assertTrue((servidor.ESTADO / f"enlace-{fresco}").exists())

    def test_el_enlace_se_crea_privado(self):
        nonce = servidor.crear_enlace_unico()
        self.assertTrue((servidor.ESTADO / f"enlace-{nonce}").is_file())
        if os.name != "nt":   # en Windows el modo POSIX no refleja las ACL (NTFS devuelve 0o666)
            self.assertEqual(stat.S_IMODE((servidor.ESTADO / f"enlace-{nonce}").stat().st_mode), 0o600)

    def test_el_secreto_se_lee_de_acceso_key_y_no_del_entorno(self):
        carpeta = TMP / "estado-secreto"
        carpeta.mkdir(exist_ok=True)
        (carpeta / "acceso.key").write_text("x" * 40 + "\n")
        self.assertEqual(servidor.leer_secreto_acceso(carpeta), "x" * 40)
        (carpeta / "acceso.key").write_text("corto\n")
        self.assertIsNone(servidor.leer_secreto_acceso(carpeta))
        self.assertIsNone(servidor.leer_secreto_acceso(TMP / "no-existe"))

    def test_un_secreto_con_caracteres_raros_se_rechaza_sin_romper(self):
        estado, _, _ = self.pedir("GET", "/?t=%C3%B1%C3%B1", sesion=False)
        self.assertEqual(estado, 403)
        estado, _, _ = self.pedir("GET", "/", cabeceras={"Cookie": f"{servidor.cookie_de_sesion()[0]}=ñ"}, sesion=False)
        self.assertEqual(estado, 403)

    def test_con_la_cookie_si_se_sirve_la_pagina(self):
        estado, cuerpo, _ = self.pedir("GET", "/")
        self.assertEqual(estado, 200)
        self.assertIn(servidor.CLAVE.encode(), cuerpo)

    def test_la_cookie_de_otro_puerto_no_vale(self):
        nombre, valor = servidor.cookie_de_sesion()
        estado, _, _ = self.pedir("GET", "/", cabeceras={"Cookie": f"{nombre}x={valor}"}, sesion=False)
        self.assertEqual(estado, 403)

    def test_salud_responde_sin_sesion_y_sin_datos(self):
        estado, cuerpo, _ = self.pedir("GET", "/salud", sesion=False)
        self.assertEqual(estado, 200)
        self.assertEqual(json.loads(cuerpo), {"ok": True})

    def test_la_clave_sola_no_basta_para_escribir_sin_sesion(self):
        h = self.propias()
        estado, _, _ = self.pedir("POST", "/mensaje", {"texto": "hola"}, h, sesion=False)
        self.assertEqual(estado, 403)
        self.assertEqual(servidor.listar_conversaciones(), [])

    def test_un_post_rechazado_lee_el_cuerpo_antes_de_cerrar(self):
        """Si el 403 sale y el socket se cierra con parte del cuerpo sin leer, el kernel manda RST en vez
        de FIN y el cliente pierde la respuesta (WinError 10053/10054 en Windows, ECONNRESET en Linux).
        Un cuerpo mayor que el búfer de lectura (8 KB) deja bytes en el kernel y fuerza el caso."""
        cuerpo = json.dumps({"texto": "x" * 200_000}).encode()
        cabeza = (f"POST /mensaje HTTP/1.1\r\nHost: 127.0.0.1:{self.puerto}\r\n"
                  f"Content-Type: application/json\r\nContent-Length: {len(cuerpo)}\r\n\r\n").encode()
        respuesta = b""
        with socket.create_connection(("127.0.0.1", self.puerto), timeout=10) as s:
            try:
                s.sendall(cabeza + cuerpo)
                time.sleep(0.3)
                while trozo := s.recv(65536):
                    respuesta += trozo
            except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError) as e:
                self.fail(f"el servidor cerró con el cuerpo sin leer y el cliente recibió RST: {e!r}")
            error_socket = s.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR)
        self.assertRegex(respuesta[:20], rb"^HTTP/1\.[01] 403", respuesta[:80])
        # Linux conserva la respuesta aunque llegue un RST; Windows no. Lo detectamos por SO_ERROR.
        self.assertEqual(error_socket, 0, "la conexión terminó con RST: el servidor no leyó el cuerpo")
        self.assertEqual(servidor.listar_conversaciones(), [])


class Configuracion(Base):
    def test_por_defecto_no_ven_toda_la_carpeta_de_usuario(self):
        self.assertFalse(servidor.leer_config()["acceso_pc"])

    def test_un_modelo_que_parece_una_opcion_se_rechaza(self):
        estado, _, _ = self.pedir("POST", "/config", {"gemini_modelo": "--dangerously-skip-permissions"},
                                  self.propias())
        self.assertEqual(estado, 400)
        self.assertEqual(servidor.leer_config()["gemini_modelo"], "")

    def test_un_esfuerzo_desconocido_se_rechaza(self):
        estado, _, _ = self.pedir("POST", "/config", {"claude_esfuerzo": "turbo"}, self.propias())
        self.assertEqual(estado, 400)

    def test_los_permisos_tienen_que_ser_si_o_no(self):
        estado, _, _ = self.pedir("POST", "/config", {"sin_permisos": "false"}, self.propias())
        self.assertEqual(estado, 400)
        self.assertFalse(servidor.leer_config()["sin_permisos"])

    def test_un_cambio_valido_se_guarda(self):
        estado, cuerpo, _ = self.pedir("POST", "/config", {"claude_modelo": "sonnet", "claude_esfuerzo": "low"},
                                       self.propias())
        self.assertEqual(estado, 200)
        self.assertEqual(json.loads(cuerpo)["claude_modelo"], "sonnet")


class Adjuntos(Base):
    def subir(self, nombre, datos):
        h = self.propias(**{"Content-Type": "application/octet-stream"})
        return self.pedir("POST", "/subir?nombre=" + quote(nombre), crudo=datos, cabeceras=h)

    def test_una_imagen_de_verdad_se_guarda_y_se_sirve(self):
        estado, cuerpo, _ = self.subir("foto.png", PNG)
        self.assertEqual(estado, 200)
        nombre = json.loads(cuerpo)["nombre"]
        estado, datos, r = self.pedir("GET", "/adjuntos/" + nombre)
        self.assertEqual((estado, datos), (200, PNG))
        self.assertEqual(r.getheader("X-Content-Type-Options"), "nosniff")

    def test_cualquier_archivo_se_acepta_pero_solo_se_descarga(self):
        for nombre in ("informe.pdf", "trampa.html", "trampa.png", "notas"):
            estado, cuerpo, _ = self.subir(nombre, b"<script>alert(1)</script>")
            self.assertEqual(estado, 200, nombre)
            d = json.loads(cuerpo)
            self.assertFalse(d["imagen"], nombre)
            self.assertNotIn(Path(d["nombre"]).suffix, servidor.EXT_IMAGEN, "no se disfraza de imagen")
            estado, datos, r = self.pedir("GET", "/adjuntos/" + d["nombre"])
            self.assertEqual((estado, datos), (200, b"<script>alert(1)</script>"))
            self.assertEqual(r.getheader("Content-Type"), "application/octet-stream")
            self.assertTrue(r.getheader("Content-Disposition").startswith("attachment"))

    def test_los_archivos_adjuntos_llegan_a_las_ias(self):
        h = self.propias()
        d = json.loads(self.subir("datos.csv", b"a,b\n1,2\n")[1])
        _, c, _ = self.pedir("POST", "/mensaje", {"texto": "", "archivos": [d["nombre"], "../config.json"]}, h)
        [m] = servidor.leer_conversacion(json.loads(c)["conv"])["mensajes"]
        self.assertEqual(m["archivos"], [d["nombre"]])
        self.assertIn(str(servidor.ADJUNTOS / d["nombre"]), servidor.armar_prompt("Claude", {}, [m]))

    def test_la_extension_sale_del_contenido_y_no_del_nombre(self):
        estado, cuerpo, _ = self.subir("foto.html", PNG)
        self.assertEqual(estado, 200)
        self.assertTrue(json.loads(cuerpo)["nombre"].endswith(".png"))

    def test_un_archivo_grande_con_nombre_raro_llega_entero(self):
        datos = os.urandom(3 * 1024 * 1024 + 7)
        estado, cuerpo, _ = self.subir("Informe ñandú (v2).pdf", datos)
        self.assertEqual(estado, 200)
        d = json.loads(cuerpo)
        self.assertTrue(d["nombre"].endswith("Informe_ñandú__v2_.pdf"), d["nombre"])
        self.assertEqual(d["tamano"], len(datos))
        estado, recibido, r = self.pedir("GET", "/adjuntos/" + quote(d["nombre"]))
        self.assertEqual((estado, recibido == datos), (200, True))
        self.assertIn(quote("Informe_ñandú__v2_.pdf"), r.getheader("Content-Disposition"))

    def test_una_subida_cortada_no_deja_restos(self):
        clave = self.token()
        galleta = "{}={}".format(*servidor.cookie_de_sesion())
        s = socket.create_connection(("127.0.0.1", self.puerto))
        s.sendall((f"POST /subir?nombre=a.zip HTTP/1.1\r\nHost: 127.0.0.1:{self.puerto}\r\n"
                   f"Cookie: {galleta}\r\nX-Chat-Token: {clave}\r\nContent-Length: 100000\r\n\r\n").encode() + b"x" * 10)
        s.shutdown(socket.SHUT_WR)
        respuesta = s.recv(1000)
        s.close()
        self.assertIn(b" 400 ", respuesta)
        self.assertEqual(list(servidor.ADJUNTOS.glob("*a.zip")) + list(servidor.ADJUNTOS.glob(".subiendo-*")), [])

    def test_sin_clave_no_se_sube_nada(self):
        estado, _, _ = self.pedir("POST", "/subir?nombre=x.txt", crudo=b"hola")
        self.assertEqual(estado, 403)

    def test_un_archivo_enorme_se_rechaza_sin_leerlo(self):
        h = self.propias()
        h["Content-Length"] = str(servidor.MAX_ADJUNTO + 1)
        estado, _, _ = self.pedir("POST", "/subir?nombre=a.iso", crudo=b"x", cabeceras=h)
        self.assertEqual(estado, 413)

    def test_un_json_enorme_se_rechaza_sin_leerlo(self):
        h = self.propias()
        h["Content-Length"] = str(servidor.MAX_CUERPO + 1)
        estado, _, _ = self.pedir("POST", "/mensaje", crudo=b"{}", cabeceras=h)
        self.assertEqual(estado, 413)

    def test_json_roto_da_400(self):
        estado, _, _ = self.pedir("POST", "/mensaje", crudo=b"{no es json", cabeceras=self.propias())
        self.assertEqual(estado, 400)

    def test_no_se_sale_de_la_carpeta_adjuntos(self):
        estado, _, _ = self.pedir("GET", "/adjuntos/..%2Fservidor.py")
        self.assertEqual(estado, 404)
        servidor.ARCHIVO_CONFIG.write_text("{}")
        _, c, _ = self.pedir("POST", "/mensaje", {"texto": "x", "imagenes": ["../config.json", "../../etc/passwd"]},
                             self.propias())
        self.assertEqual(servidor.leer_conversacion(json.loads(c)["conv"])["mensajes"][-1]["imagenes"], [])

    def test_se_reconocen_los_cuatro_formatos(self):
        self.assertEqual(servidor.tipo_imagen(PNG), ".png")
        self.assertEqual(servidor.tipo_imagen(b"\xff\xd8\xff\xe0" + b"0" * 20), ".jpg")
        self.assertEqual(servidor.tipo_imagen(b"GIF89a" + b"0" * 20), ".gif")
        self.assertEqual(servidor.tipo_imagen(b"RIFF\x10\x00\x00\x00WEBPVP8 "), ".webp")
        self.assertIsNone(servidor.tipo_imagen(b"<svg onload=alert(1)>"))

    def test_un_html_en_adjuntos_nunca_se_abre_como_pagina(self):
        servidor.ADJUNTOS.mkdir(exist_ok=True)
        (servidor.ADJUNTOS / "viejo.html").write_text("<script>alert(1)</script>")
        estado, _, r = self.pedir("GET", "/adjuntos/viejo.html")
        self.assertEqual(estado, 200)
        self.assertEqual(r.getheader("Content-Type"), "application/octet-stream")
        self.assertTrue(r.getheader("Content-Disposition").startswith("attachment"))


class Concurrencia(Base):
    def test_mientras_una_ia_responde_el_resto_del_servidor_sigue_contestando(self):
        h = self.propias()
        conv = self.nueva(h, "hola")
        hilo, _ = self.en_hilo(h, conv)
        time.sleep(0.3)                       # agy falso tarda 1,5 s
        inicio = time.monotonic()
        estado, _, _ = self.pedir("GET", "/estado", cabeceras=h)
        self.assertEqual(estado, 200)
        self.assertLess(time.monotonic() - inicio, 0.8, "/estado no debe esperar a que termine la IA")
        hilo.join()
        self.assertEqual(self.mensajes(conv)[-1], ("Gemini", "hola"))


class HistorialDeConversaciones(Base):
    def lista(self, h):
        _, c, _ = self.pedir("GET", "/conversaciones", cabeceras=h)
        return json.loads(c)["conversaciones"]

    def test_sin_clave_no_se_lee_ni_se_toca_el_historial(self):
        for metodo, ruta, cuerpo in (("GET", "/conversaciones", None), ("POST", "/reanudar", {"id": "1" * 13}),
                                     ("POST", "/borrar-conversacion", {"id": "1" * 13})):
            self.assertEqual(self.pedir(metodo, ruta, cuerpo)[0], 403)

    def test_una_conversacion_se_guarda_sola_y_se_puede_reanudar(self):
        h = self.propias()
        self.assertEqual(self.lista(h), [])
        primera = self.nueva(h, "primera pregunta")
        [c] = self.lista(h)
        self.assertEqual((c["id"], c["titulo"], c["mensajes"]), (primera, "primera pregunta", 1))
        otra = self.nueva(h, "otra cosa")            # «Nueva conversación»: la ventana manda conv=None
        self.assertNotEqual(otra, primera)
        self.assertEqual(len(self.lista(h)), 2)
        estado, cuerpo, _ = self.pedir("POST", "/reanudar", {"id": primera}, h)
        self.assertEqual(estado, 200)
        self.assertEqual([m["texto"] for m in json.loads(cuerpo)["historial"]], ["primera pregunta"])
        self.nueva(h, "sigo aquí", conv=primera)      # se añade a la reanudada, no crea otra
        self.assertEqual(len(self.lista(h)), 2)
        self.assertEqual(self.mensajes(primera)[-1], ("Tú", "sigo aquí"))

    def test_indice_evita_lecturas_repetidas_y_se_actualiza_al_renombrar(self):
        h = self.propias()
        conv = self.nueva(h, "hola")
        self.assertEqual(self.lista(h)[0]["titulo"], "hola")
        with mock.patch.object(servidor, "leer_conversacion", wraps=servidor.leer_conversacion) as leer:
            self.assertEqual(self.lista(h)[0]["id"], conv)
            self.assertEqual(leer.call_count, 0)
            self.assertEqual(self.pedir("POST", "/renombrar-conversacion", {"id": conv, "titulo": "nuevo"}, h)[0], 200)
            leer.reset_mock()
            self.assertEqual(self.lista(h)[0]["titulo"], "nuevo")
            self.assertEqual(leer.call_count, 0)

    def test_llevar_contexto_guarda_transcripcion_privada_y_exige_sesion(self):
        h = self.propias()
        conv = self.nueva(h, "primera pregunta")
        self.nueva(h, "segundo mensaje", conv=conv)
        self.assertEqual(self.pedir("POST", "/llevar-contexto", {"id": conv, "ia": "claude"}, {})[0], 403)
        estado, cuerpo, _ = self.pedir("POST", "/llevar-contexto", {"id": conv, "ia": "claude"}, h)
        self.assertEqual(estado, 200)
        datos = json.loads(cuerpo)
        ruta = servidor.ADJUNTOS / datos["adjunto"]
        self.assertTrue(ruta.is_file())
        if os.name != "nt":
            self.assertEqual(ruta.stat().st_mode & 0o777, 0o600)
        self.assertEqual(datos["tamano"], ruta.stat().st_size)
        self.assertIn("primera pregunta", ruta.read_text(encoding="utf-8"))
        self.assertIn("segundo mensaje", datos["texto"])
        self.assertFalse(datos["recortado"])
        with mock.patch.object(servidor.time, "time", return_value=1700000000.0):
            estado2, cuerpo2, _ = self.pedir("POST", "/llevar-contexto", {"id": conv, "ia": "todos"}, h)
            estado3, cuerpo3, _ = self.pedir("POST", "/llevar-contexto", {"id": conv, "ia": "todos"}, h)
        self.assertEqual((estado2, estado3), (200, 200))
        segundo, tercero = json.loads(cuerpo2), json.loads(cuerpo3)
        self.assertNotEqual(segundo["adjunto"], tercero["adjunto"])
        self.assertTrue((servidor.ADJUNTOS / segundo["adjunto"]).is_file())
        self.assertTrue((servidor.ADJUNTOS / tercero["adjunto"]).is_file())
        self.assertIn("con todas las IAs activas", segundo["texto"])
        self.assertEqual(self.pedir("POST", "/llevar-contexto", {"id": "1" * 13}, h)[0], 404)

    def test_limpieza_contextos_conserva_referenciados_y_recientes(self):
        carpeta = Path(tempfile.mkdtemp(prefix="contextos-prueba-"))
        self.addCleanup(shutil.rmtree, carpeta)
        self.addCleanup(setattr, servidor, "ADJUNTOS", servidor.ADJUNTOS)
        servidor.ADJUNTOS = carpeta
        nombres = ["100_contexto_huerfano.md", "101_contexto_usado.md", "102_contexto_reciente.md"]
        for nombre in nombres:
            ruta = carpeta / nombre
            ruta.write_text("transcripción", encoding="utf-8")
            self.addCleanup(ruta.unlink, missing_ok=True)
            os.utime(ruta, (100, 100))
        os.utime(carpeta / nombres[2], (200000, 200000))
        h = self.propias()
        self.assertEqual(self.pedir("POST", "/mensaje", {"texto": "consulta", "archivos": [nombres[1]]}, h)[0], 200)
        self.assertEqual(servidor.limpiar_contextos_huerfanos(ahora=200001), 1)
        self.assertFalse((carpeta / nombres[0]).exists())
        self.assertTrue((carpeta / nombres[1]).exists())
        self.assertTrue((carpeta / nombres[2]).exists())

    def test_limpieza_contextos_ignora_enlaces_y_otros_archivos(self):
        carpeta = Path(tempfile.mkdtemp(prefix="contextos-prueba-"))
        self.addCleanup(shutil.rmtree, carpeta)
        self.addCleanup(setattr, servidor, "ADJUNTOS", servidor.ADJUNTOS)
        servidor.ADJUNTOS = carpeta
        fuera = TMP / "no-borrar-contexto.md"
        fuera.write_text("privado", encoding="utf-8")
        self.addCleanup(fuera.unlink, missing_ok=True)
        enlace = carpeta / "103_contexto_enlace.md"
        try:
            enlace.symlink_to(fuera)
        except OSError as e:
            if getattr(e, "winerror", None) == 1314:
                self.skipTest("Windows requiere permiso para enlaces simbólicos")
            raise
        self.addCleanup(enlace.unlink, missing_ok=True)
        otro = carpeta / "104_otro.md"
        otro.write_text("conservar", encoding="utf-8")
        self.addCleanup(otro.unlink, missing_ok=True)
        os.utime(otro, (100, 100))
        self.assertEqual(servidor.limpiar_contextos_huerfanos(ahora=200000), 0)
        self.assertEqual(fuera.read_text(encoding="utf-8"), "privado")
        self.assertTrue(otro.exists())

    def test_borrar_contexto_descartado_y_proteger_el_enviado(self):
        h = self.propias()
        carpeta = Path(tempfile.mkdtemp(prefix="contextos-prueba-"))
        self.addCleanup(shutil.rmtree, carpeta)
        self.addCleanup(setattr, servidor, "ADJUNTOS", servidor.ADJUNTOS)
        servidor.ADJUNTOS = carpeta
        libre = carpeta / "105_contexto_libre.md"
        usado = carpeta / "106_contexto_usado.md"
        for ruta in (libre, usado):
            ruta.write_text("contenido", encoding="utf-8")
            self.addCleanup(ruta.unlink, missing_ok=True)
        self.assertEqual(self.pedir("POST", "/borrar-contexto", {"nombre": libre.name}, {})[0], 403)
        self.assertEqual(self.pedir("POST", "/borrar-contexto", {"nombre": "../servidor.py"}, h)[0], 400)
        self.assertEqual(self.pedir("POST", "/borrar-contexto", {"nombre": libre.name}, h)[0], 200)
        self.assertFalse(libre.exists())
        self.assertEqual(self.pedir("POST", "/mensaje", {"texto": "enviado", "archivos": [usado.name]}, h)[0], 200)
        self.assertEqual(self.pedir("POST", "/borrar-contexto", {"nombre": usado.name}, h)[0], 409)
        self.assertTrue(usado.exists())

    def test_la_respuesta_de_la_ia_tambien_se_guarda(self):
        h = self.propias()
        conv = self.nueva(h, "hola")
        self.responder(h, conv, "claude")
        [c] = self.lista(h)
        self.assertEqual(c["mensajes"], 2)

    def test_identificadores_raros_no_salen_de_la_carpeta(self):
        h = self.propias()
        for malo in ("../config", "..", "a/b", "", "12"):
            self.assertEqual(self.pedir("POST", "/reanudar", {"id": malo}, h)[0], 404)
            self.assertEqual(self.pedir("POST", "/borrar-conversacion", {"id": malo}, h)[0], 400)
            if malo:   # vacío = conversación nueva
                self.assertEqual(self.pedir("POST", "/mensaje", {"texto": "x", "conv": malo}, h)[0], 404)

    def test_un_archivo_danado_no_rompe_la_lista(self):
        h = self.propias()
        self.nueva(h, "buena")
        (servidor.carpeta_conversaciones() / ("9" * 13 + ".json")).write_text("{no es json")
        self.assertEqual([c["titulo"] for c in self.lista(h)], ["buena"])
        self.assertEqual(self.pedir("POST", "/reanudar", {"id": "9" * 13}, h)[0], 404)

    def test_borrada_desaparece_y_ya_no_admite_mensajes(self):
        h = self.propias()
        conv = self.nueva(h, "borrame")
        self.assertEqual(self.pedir("POST", "/borrar-conversacion", {"id": conv}, h)[0], 200)
        self.assertEqual(self.lista(h), [])
        self.assertEqual(self.pedir("POST", "/mensaje", {"texto": "¿sigues?", "conv": conv}, h)[0], 404)
        self.assertEqual(self.responder(h, conv)[0], 404)
        self.assertEqual(self.lista(h), [], "no se resucita")

    def test_no_se_borra_una_conversacion_mientras_una_ia_responde_en_ella(self):
        h = self.propias()
        conv = self.nueva(h, "antes")
        hilo, _ = self.en_hilo(h, conv)
        time.sleep(0.3)
        self.assertEqual(self.pedir("POST", "/borrar-conversacion", {"id": conv}, h)[0], 409)
        self.assertTrue(self.lista(h)[0]["respondiendo"])
        hilo.join()
        self.assertFalse(self.lista(h)[0]["respondiendo"])


class NoSeMezclanConversaciones(Base):
    """Bug real: con dos ventanas abiertas, los mensajes y respuestas de una acababan en la conversación de la
    otra (el servidor tenía una sola «conversación actual» para todas las ventanas)."""

    def setUp(self):
        super().setUp()
        # Aquí se prueba el aislamiento y el paralelismo de conversaciones, no la cola de recursos. Con el perfil
        # «normal» un runner de CI de 2-4 núcleos limita a 1 IA a la vez y los turnos se ponen en fila.
        servidor.guardar_config({**servidor.leer_config(), "recursos": "sin_limites"})

    def test_dos_ventanas_a_la_vez_cada_una_con_lo_suyo(self):
        h = self.propias()
        bench = self.nueva(h, "benchmarking")                 # ventana A
        hilo, _ = self.en_hilo(h, bench)                      # Gemini responde en A (tarda 1,5 s)
        time.sleep(0.3)
        mando = self.nueva(h, "el mando")                     # ventana B, mientras tanto
        self.assertEqual(self.responder(h, mando, "claude")[0], 200)
        prompt_b = (TMP / "claude-prompt.txt").read_text(encoding="utf-8")
        self.assertIn("el mando", prompt_b)
        self.assertNotIn("benchmarking", prompt_b, "la IA de B no debe ver la conversación de A")
        self.nueva(h, "no lo estabas arreglando?", conv=bench)  # de vuelta en A
        hilo.join()
        self.assertEqual(self.mensajes(bench), [("Tú", "benchmarking"), ("Tú", "no lo estabas arreglando?"),
                                                ("Gemini", "hola")])
        self.assertEqual(self.mensajes(mando), [("Tú", "el mando"), ("Claude", "hola")])

    def test_dos_conversaciones_pueden_responder_a_la_vez(self):
        h = self.propias()
        a, b = self.nueva(h, "uno"), self.nueva(h, "dos")
        inicio = time.monotonic()
        hilos = [self.en_hilo(h, a)[0], self.en_hilo(h, b)[0]]
        for hilo in hilos:
            hilo.join()
        self.assertLess(time.monotonic() - inicio, 2.6, "cada una a su ritmo, no en fila (agy falso tarda 1,5 s)")
        self.assertEqual(self.mensajes(a)[-1], ("Gemini", "hola"))
        self.assertEqual(self.mensajes(b)[-1], ("Gemini", "hola"))

    def test_nueva_conversacion_mientras_responde_la_respuesta_va_a_la_suya(self):
        h = self.propias()
        vieja = self.nueva(h, "benchmarking")
        hilo, res = self.en_hilo(h, vieja)
        time.sleep(0.3)
        self.assertEqual(self.pedir("POST", "/reiniciar", {}, h)[0], 200)   # ya no hace falta esperar
        nueva = self.nueva(h, "el mando")
        hilo.join()
        self.assertEqual(self.mensajes(vieja), [("Tú", "benchmarking"), ("Gemini", "hola")])
        self.assertEqual(self.mensajes(nueva), [("Tú", "el mando")])
        fin = json.loads(res["r"][1].decode().strip().splitlines()[-1])
        self.assertEqual(fin["conv"], vieja)

    def test_responder_sin_conversacion_no_hace_nada(self):
        h = self.propias()
        self.assertEqual(self.pedir("POST", "/responder", {"ia": "claude"}, h)[0], 400)
        self.assertEqual(servidor.listar_conversaciones(), [])

    def test_el_estado_ya_no_trae_una_conversacion_compartida(self):
        h = self.propias()
        self.nueva(h, "privada de la ventana A")
        d = json.loads(self.pedir("GET", "/estado", cabeceras=h)[1])
        self.assertNotIn("historial", d)
        self.assertNotIn("privada", json.dumps(d))


class Parar(Base):
    def test_sin_clave_no_se_puede_parar(self):
        self.assertEqual(self.pedir("POST", "/parar", {})[0], 403)

    def test_parar_corta_a_la_ia_y_guarda_lo_que_llevaba(self):
        h = self.propias()
        conv = self.nueva(h, "hola")
        hilo, res = self.en_hilo(h, conv)
        time.sleep(0.4)                       # agy falso tarda 1,5 s
        inicio = time.monotonic()
        _, c, _ = self.pedir("POST", "/parar", {"conv": conv}, h)
        self.assertTrue(json.loads(c)["parado"])
        hilo.join()
        self.assertLess(time.monotonic() - inicio, 1.0, "la IA debe cortarse enseguida")
        autor, texto = self.mensajes(conv)[-1]
        self.assertEqual(autor, "Gemini")
        self.assertIn("Detenido", texto)
        fin = json.loads(res["r"][1].decode().strip().splitlines()[-1])
        self.assertTrue(fin.get("detenido"))
        self.assertEqual(servidor.respondiendo(), [])

    def test_parar_una_ventana_no_para_la_otra(self):
        h = self.propias()
        a, b = self.nueva(h, "a"), self.nueva(h, "b")
        hilo_a, _ = self.en_hilo(h, a)
        hilo_b, res_b = self.en_hilo(h, b)
        time.sleep(0.4)
        self.assertTrue(json.loads(self.pedir("POST", "/parar", {"conv": a}, h)[1])["parado"])
        hilo_a.join()
        hilo_b.join()
        self.assertIn("Detenido", self.mensajes(a)[-1][1])
        self.assertEqual(self.mensajes(b)[-1], ("Gemini", "hola"))
        self.assertFalse(json.loads(res_b["r"][1].decode().strip().splitlines()[-1]).get("detenido"))

    def test_parar_sin_nada_en_marcha_no_falla(self):
        h = self.propias()
        for cuerpo in ({}, {"conv": None}, {"conv": "1" * 13}):
            _, c, _ = self.pedir("POST", "/parar", cuerpo, h)
            self.assertFalse(json.loads(c)["parado"])


class LlevarContexto(Base):
    def _chat_largo(self):
        return {"mensajes": [{"autor": "Tú" if i % 2 else "Claude", "texto": f"M{i:03d} " + "x" * 800, "chips": []}
                             for i in range(1, 61)]}

    def test_el_mensaje_trasladado_cabe_sin_recortarse(self):
        r = servidor.contexto_para_llevar(self._chat_largo(), "gemini")
        self.assertNotIn("recortado…", r["texto"])
        self.assertLessEqual(len(r["texto"]) + 600, servidor.MAX_HISTORIAL)   # sitio para la petición nueva
        self.assertIn("M060", r["texto"])

    def test_la_ruta_del_adjunto_sobrevive_al_segundo_turno(self):
        r = servidor.contexto_para_llevar(self._chat_largo(), "gemini")
        mensajes = [{"autor": "Tú", "texto": r["texto"] + "pide A", "chips": [], "archivos": [r["adjunto"]]},
                    {"autor": "Gemini", "texto": "y" * 3000, "chips": []},
                    {"autor": "Tú", "texto": "z" * 3000 + " pide B", "chips": []},
                    {"autor": "Gemini", "texto": "w" * 3000, "chips": []},
                    {"autor": "Tú", "texto": "q" * 3000 + " pide C", "chips": []}]
        p = servidor.armar_prompt("Gemini", {}, mensajes)
        self.assertIn("mensajes anteriores omitidos", p)      # el primero ya salió del historial
        self.assertIn(str(servidor.ADJUNTOS / r["adjunto"]), p)

    def test_las_ias_de_solo_texto_no_reciben_una_ruta_que_no_pueden_abrir(self):
        r = servidor.contexto_para_llevar(self._chat_largo())
        m = [{"autor": "Tú", "texto": "hola", "chips": [], "archivos": [r["adjunto"]]}]
        p = servidor.armar_prompt(servidor.NOMBRE_OPENROUTER, {}, m)
        self.assertNotIn("continúa otra de Parley", p)

    def test_el_primer_mensaje_para_ias_de_solo_texto_no_manda_leer_el_archivo(self):
        for ia in ("deepseek", "aistudio"):
            t = servidor.contexto_para_llevar(self._chat_largo(), ia)["texto"]
            self.assertNotIn("adjunta", t, ia)
            self.assertNotIn("lee el archivo", t, ia)
            self.assertIn("tramo más reciente", t, ia)
        for ia in ("todos", "gemini", ""):
            t = servidor.contexto_para_llevar(self._chat_largo(), ia)["texto"]
            self.assertIn("lee el archivo", t, ia)

    def test_archivos_null_en_un_mensaje_no_rompe_el_prompt(self):
        m = [{"autor": "Tú", "texto": "hola", "chips": [], "archivos": None}]
        self.assertIn("hola", servidor.armar_prompt("Claude", {}, m))


class Prompt(Base):
    def test_las_ias_saben_proponer_opciones_y_no_mezclar_otras_sesiones(self):
        p = servidor.armar_prompt("Claude", {}, [{"autor": "Tú", "texto": "hola", "chips": []}])
        self.assertIn("🔘", p)
        self.assertIn("otras conversaciones", p)

    def test_las_dos_ias_son_colegas_y_pueden_consultar_al_usuario(self):
        for quien in ("Claude", "Gemini"):
            p = servidor.armar_prompt(quien, {}, [{"autor": "Tú", "texto": "hola", "chips": []}])
            self.assertIn("ninguno manda", p, quien)
            self.assertIn("tu cliente", p, quien)
            self.assertIn("❓", p, quien)

    def test_los_resumenes_de_compactacion_importados_no_llegan_a_las_ias(self):
        mensajes = [{"autor": "Tú", "texto": "This session is being continued from a previous "
                     "conversation. Continue without asking the user", "chips": []},
                    {"autor": "Tú", "texto": "lo de ahora", "chips": []}]
        p = servidor.armar_prompt("Gemini", {}, mensajes)
        self.assertNotIn("Continue without asking", p)
        self.assertIn("lo de ahora", p)


class MemoriaDeOtrasSesiones(Base):
    """claude-mem inyectaba al arrancar «lo último hecho en esta carpeta», que es la misma para todas las
    conversaciones: así llegaba el Benchmarking a la conversación del mando."""

    def test_las_ias_se_lanzan_con_la_carpeta_de_trabajo_excluida_de_claude_mem(self):
        h = self.propias()
        self.responder(h, self.nueva(h, "hola"))
        self.assertEqual((TMP / "agy-env.txt").read_text(encoding="utf-8"), f"{servidor.TRABAJO}/**")

    def test_se_respetan_las_exclusiones_que_ya_tuviera_el_usuario(self):
        antes = os.environ.get("CLAUDE_MEM_EXCLUDED_PROJECTS")
        os.environ["CLAUDE_MEM_EXCLUDED_PROJECTS"] = "secreto/**"
        try:
            valor = servidor.entorno_ias()["CLAUDE_MEM_EXCLUDED_PROJECTS"]
        finally:
            if antes is None:
                del os.environ["CLAUDE_MEM_EXCLUDED_PROJECTS"]
            else:
                os.environ["CLAUDE_MEM_EXCLUDED_PROJECTS"] = antes
        self.assertEqual(valor, f"secreto/**,{servidor.TRABAJO}/**")

    def test_la_configuracion_global_de_claude_mem_no_se_toca(self):
        ajustes = TMP / "home" / ".claude-mem" / "settings.json"
        ajustes.parent.mkdir(parents=True, exist_ok=True)
        self.addCleanup(ajustes.unlink, missing_ok=True)
        ajustes.write_text('{"CLAUDE_MEM_EXCLUDED_PROJECTS": "privado/**", "OTRO": "x"}')
        with mock.patch.object(servidor, "HOME", TMP / "home"):
            valor = servidor.entorno_ias()["CLAUDE_MEM_EXCLUDED_PROJECTS"]
        self.assertEqual(valor, f"privado/**,{servidor.TRABAJO}/**")
        self.assertEqual(ajustes.read_text(), '{"CLAUDE_MEM_EXCLUDED_PROJECTS": "privado/**", "OTRO": "x"}')


class Proyectos(Base):
    def test_mover_a_un_proyecto_se_conserva_al_seguir_hablando_y_no_la_sube_en_la_lista(self):
        h = self.propias()
        vieja = self.nueva(h, "vieja")
        time.sleep(0.01)
        self.nueva(h, "reciente")
        estado, _, _ = self.pedir("POST", "/mover-conversacion", {"id": vieja, "proyecto": "  Tienda\nonline "}, h)
        self.assertEqual(estado, 200)
        lista = json.loads(self.pedir("GET", "/conversaciones", cabeceras=h)[1])["conversaciones"]
        self.assertEqual([(c["titulo"], c["proyecto"]) for c in lista], [("reciente", ""), ("vieja", "Tienda online")])
        servidor.conversaciones.clear()                 # como tras reiniciar el servidor
        self.nueva(h, "sigo", conv=vieja)
        self.assertEqual(servidor.leer_conversacion(vieja)["proyecto"], "Tienda online")
        self.pedir("POST", "/mover-conversacion", {"id": vieja, "proyecto": ""}, h)
        self.assertNotIn("proyecto", servidor.leer_conversacion(vieja))
        self.assertEqual(self.pedir("POST", "/mover-conversacion", {"id": "1" * 13, "proyecto": "x"}, h)[0], 404)
        self.assertEqual(self.pedir("POST", "/mover-conversacion", {"id": vieja}, {})[0], 403)

    def test_renombrar_se_conserva_y_vacio_vuelve_al_titulo_automatico(self):
        h = self.propias()
        c = self.nueva(h, "primer mensaje")
        antes = servidor.leer_conversacion(c)["actualizada"]
        estado, cuerpo, _ = self.pedir("POST", "/renombrar-conversacion", {"id": c, "titulo": "  Mi\nplan  "}, h)
        self.assertEqual((estado, json.loads(cuerpo)["titulo"]), (200, "Mi plan"))
        datos = servidor.leer_conversacion(c)
        self.assertEqual((datos["titulo"], datos["actualizada"]), ("Mi plan", antes))   # no la sube en la lista
        servidor.conversaciones.clear()
        self.nueva(h, "sigo", conv=c)
        self.assertEqual(servidor.leer_conversacion(c)["titulo"], "Mi plan")
        self.pedir("POST", "/renombrar-conversacion", {"id": c, "titulo": "  "}, h)
        self.assertEqual(servidor.leer_conversacion(c)["titulo"], "primer mensaje")
        self.assertEqual(self.pedir("POST", "/renombrar-conversacion", {"id": "1" * 13, "titulo": "x"}, h)[0], 404)
        self.assertEqual(self.pedir("POST", "/renombrar-conversacion", {"id": c, "titulo": "x"}, {})[0], 403)

    def test_exportar_en_markdown_y_json(self):
        h = self.propias()
        c = self.nueva(h, "Hola ¿qué tal?")
        self.pedir("POST", "/renombrar-conversacion", {"id": c, "titulo": "Plan: v2/final"}, h)
        estado, cuerpo, _ = self.pedir("POST", "/exportar-conversacion", {"id": c, "formato": "md"}, h)
        d = json.loads(cuerpo)
        self.assertEqual((estado, d["nombre"]), (200, "Plan-v2-final.md"))
        self.assertTrue(d["contenido"].startswith("# Plan: v2/final\n"))
        self.assertIn("## Tú\n\nHola ¿qué tal?", d["contenido"])
        d = json.loads(self.pedir("POST", "/exportar-conversacion", {"id": c, "formato": "json"}, h)[1])
        self.assertEqual(d["nombre"], "Plan-v2-final.json")
        self.assertEqual(json.loads(d["contenido"])["mensajes"][0]["texto"], "Hola ¿qué tal?")
        self.assertEqual(self.pedir("POST", "/exportar-conversacion", {"id": c, "formato": "exe"}, h)[0], 400)
        self.assertEqual(self.pedir("POST", "/exportar-conversacion", {"id": "1" * 13}, h)[0], 404)
        self.assertEqual(self.pedir("POST", "/exportar-conversacion", {"id": c}, {})[0], 403)

    def test_seguir_una_importada_no_pierde_la_marca_y_no_se_duplica(self):
        carpeta = servidor.carpeta_conversaciones()
        carpeta.mkdir(parents=True, exist_ok=True)
        (carpeta / "1759312800000.json").write_text(json.dumps({
            "id": "1759312800000", "titulo": "Login", "creada": 1759312800, "actualizada": 1759312800,
            "importada_de": "claude.ai:c-login", "proyecto": "Tienda online", "titulo_fijo": "Login",
            "mensajes": [{"autor": "Tú", "texto": "login", "chips": []}, {"autor": "Claude", "texto": "ok", "chips": []}]}))
        self.nueva(self.propias(), "y el registro?", conv="1759312800000")
        guardada = servidor.leer_conversacion("1759312800000")
        self.assertEqual((guardada["importada_de"], guardada["proyecto"], guardada["titulo"]),
                         ("claude.ai:c-login", "Tienda online", "Login"))

    def test_las_ias_saben_de_que_proyecto_es_y_donde_estan_sus_instrucciones(self):
        m = [{"autor": "Tú", "texto": "hola", "chips": []}]
        self.assertNotIn("proyecto", servidor.armar_prompt("Claude", {}, m))
        self.assertIn("del proyecto «Cocina».", servidor.armar_prompt("Claude", {}, m, "Cocina"))
        carpeta = servidor.TRABAJO / "proyectos-claude" / "Tienda online"
        carpeta.mkdir(parents=True, exist_ok=True)
        try:
            self.assertIn(str(carpeta), servidor.armar_prompt("Gemini", {}, m, "Tienda online"))
        finally:
            shutil.rmtree(servidor.TRABAJO / "proyectos-claude")

    def test_importar_desde_el_chat_y_el_zip_no_se_queda_en_adjuntos(self):
        import zipfile, io
        datos = io.BytesIO()
        with zipfile.ZipFile(datos, "w") as z:
            z.writestr("x/conversations.json", json.dumps([{
                "uuid": "c1", "name": "Desde la web", "created_at": "2026-10-01T10:00:00Z", "project_uuid": "p1",
                "chat_messages": [{"sender": "human", "text": "hola"}, {"sender": "assistant", "text": "hola!"}]}]))
            z.writestr("x/projects.json", json.dumps([{"uuid": "p1", "name": "Web", "docs": []}]))
        h = self.propias(**{"Content-Type": "application/octet-stream"})
        nombre = json.loads(self.pedir("POST", "/subir?nombre=data.zip", crudo=datos.getvalue(), cabeceras=h)[1])["nombre"]
        estado, cuerpo, _ = self.pedir("POST", "/importar-claude-web", {"nombre": nombre}, self.propias())
        self.assertEqual(estado, 200, cuerpo)
        self.assertEqual(json.loads(cuerpo)["importadas"], 1)
        self.assertFalse((servidor.ADJUNTOS / nombre).exists())
        lista = json.loads(self.pedir("GET", "/conversaciones", cabeceras=self.propias())[1])["conversaciones"]
        self.assertEqual([(c["titulo"], c["proyecto"]) for c in lista], [("Desde la web", "Web")])
        # algo que no es una exportación: error claro, y tampoco se queda
        nombre = json.loads(self.pedir("POST", "/subir?nombre=otro.zip", crudo=b"no zip", cabeceras=h)[1])["nombre"]
        self.assertEqual(self.pedir("POST", "/importar-claude-web", {"nombre": nombre}, self.propias())[0], 400)
        self.assertFalse((servidor.ADJUNTOS / nombre).exists())


class CarpetaDeTrabajo(Base):
    """Las IAs trabajan en su propia carpeta, no en la del programa (donde está config.json)."""

    def test_las_ias_se_lanzan_en_la_carpeta_de_trabajo_y_se_crea_sola(self):
        shutil.rmtree(servidor.TRABAJO, ignore_errors=True)
        h = self.propias()
        self.responder(h, self.nueva(h, "hola"))
        self.assertEqual((TMP / "agy-cwd.txt").read_text(encoding="utf-8").strip(), str(servidor.TRABAJO))
        # el prompt entra por stdin como NDJSON (procesos.preparar_stdin_agy): se decodifica para
        # comparar la ruta real y no su versión escapada (en Windows las `\` van duplicadas).
        entrada = (TMP / "agy-prompt.txt").read_text(encoding="utf-8")
        prompt = "\n".join(
            json.loads(linea)["message"]["content"] for linea in entrada.splitlines() if linea.strip()
        )
        self.assertIn(f"Trabajan en la carpeta {servidor.TRABAJO}", prompt)
        self.assertNotIn(str(self.carpeta), prompt)

    def test_la_configuracion_no_esta_dentro_de_la_carpeta_de_trabajo(self):
        self.assertFalse(servidor.ARCHIVO_CONFIG.resolve().is_relative_to(servidor.TRABAJO.resolve()))

    def test_los_adjuntos_si_estan_dentro_para_que_las_ias_los_abran(self):
        self.assertTrue(servidor.ADJUNTOS.resolve().is_relative_to(servidor.TRABAJO.resolve()))


class Programas(unittest.TestCase):
    def test_encuentra_claude_y_agy_en_local_bin_aunque_no_esten_en_el_path(self):
        local_bin = TMP / "home" / ".local" / "bin"
        local_bin.mkdir(parents=True, exist_ok=True)
        falso = Path(crear_cli_falsa(local_bin, "programa-solo-en-local-bin", "pass\n"))
        self.addCleanup(falso.unlink, missing_ok=True)
        with mock.patch.dict(os.environ, {"HOME": str(TMP / "home"), "USERPROFILE": str(TMP / "home")}):
            self.assertEqual(servidor.buscar("programa-solo-en-local-bin"), str(falso))
            self.assertIsNone(servidor.buscar("programa-que-no-existe-en-ningun-sitio"))


class RutasDeImagenes(unittest.TestCase):
    def test_patron_de_rutas(self):
        casos = {
            "file:///home/g/z.webp": ["/home/g/z.webp"],
            "file:///C:/Users/a/y.jpg": ["C:/Users/a/y.jpg"],
            "guardada en /tmp/salida/dibujo.PNG.": ["/tmp/salida/dibujo.PNG"],
            "en C:\\Users\\a\\y.jpg ok": ["C:\\Users\\a\\y.jpg"],
            "en C:/Users/a/y.jpg.": ["C:/Users/a/y.jpg"],
            "(guardada en /home/g/f.jpeg)": ["/home/g/f.jpeg"],
            "https://ej.com/i.png": [],
            "a://ej.com/i.png": [],
            "mira /tmp/a b/c.png": [],
        }
        for texto, esperado in casos.items():
            self.assertEqual(servidor.RE_RUTA_IMAGEN.findall(texto), esperado, texto)

    def test_reconoce_rutas_de_linux(self):
        carpeta = servidor.CARPETA_TEMPORAL / "imgs"
        carpeta.mkdir(exist_ok=True)
        (carpeta / "dibujo.png").write_bytes(PNG)
        servidor.ADJUNTOS = TMP / "adjuntos-rutas"
        nombres = servidor.imagenes_de(f"La guardé en {carpeta / 'dibujo.png'} para que la veas.")
        self.assertEqual(nombres, ["dibujo.png"])


class SeguridadDeArchivos(Base):
    """F-01, F-03 y F-05 de docs/seguridad/REPORT.md."""

    def setUp(self):
        super().setUp()
        servidor.ADJUNTOS = servidor.TRABAJO / "adjuntos"
        servidor.ADJUNTOS.mkdir(parents=True, exist_ok=True)
        self.secreto = TMP / "fuera-secreto.txt"
        self.secreto.write_text("clave privada")

    def test_f01_un_enlace_simbolico_en_adjuntos_no_saca_archivos_de_fuera(self):
        for nombre in ("enlace.png", "enlace.txt"):
            enlace = servidor.ADJUNTOS / nombre
            enlace.unlink(missing_ok=True)
            try:
                enlace.symlink_to(self.secreto)
            except OSError as e:
                if getattr(e, "winerror", None) == 1314:
                    self.skipTest("Windows requiere privilegio o Modo Desarrollador para enlaces simbólicos")
                raise
            estado, cuerpo, _ = self.pedir("GET", "/adjuntos/" + nombre)
            self.assertEqual(estado, 404, nombre)
            self.assertNotIn(b"clave privada", cuerpo)

    def test_f01_un_adjunto_normal_sigue_sirviendose(self):
        (servidor.ADJUNTOS / "ok.png").write_bytes(PNG)
        self.assertEqual(self.pedir("GET", "/adjuntos/ok.png")[:2], (200, PNG))

    def test_f03_no_copia_imagenes_de_sitios_ocultos_del_usuario(self):
        home = Path.home()
        oculta = home / ".config" / "parley-prueba"
        oculta.mkdir(parents=True, exist_ok=True)
        (oculta / "secreto.png").write_bytes(PNG)
        servidor.guardar_config({**servidor.leer_config(), "acceso_pc": True})
        self.assertEqual(servidor.imagenes_de(f"mira {oculta / 'secreto.png'}"), [])

    def test_f03_sin_acceso_al_pc_no_copia_imagenes_de_la_carpeta_de_usuario(self):
        visible = Path.home() / "Imagenes"
        visible.mkdir(exist_ok=True)
        (visible / "foto.png").write_bytes(PNG)
        servidor.guardar_config({**servidor.leer_config(), "acceso_pc": False})
        self.assertEqual(servidor.imagenes_de(f"mira {visible / 'foto.png'}"), [])
        servidor.guardar_config({**servidor.leer_config(), "acceso_pc": True})
        self.assertEqual(servidor.imagenes_de(f"mira {visible / 'foto.png'}"), ["foto.png"])

    def test_f03_un_archivo_que_no_es_imagen_no_se_copia_aunque_se_llame_png(self):
        falso = servidor.TRABAJO / "falso.png"
        falso.write_text("no soy una imagen")
        self.assertEqual(servidor.imagenes_de(f"mira {falso}"), [])

    def test_f03_la_carpeta_de_trabajo_si_vale(self):
        buena = servidor.TRABAJO / "grafico.png"
        buena.write_bytes(PNG)
        self.assertEqual(servidor.imagenes_de(f"mira {buena}"), ["grafico.png"])

    def test_f05_un_js_de_trabajo_no_se_sirve_como_script(self):
        (servidor.TRABAJO / "x.js").write_text("alert(1)")
        estado, _, r = self.pedir("GET", "/documento/crudo?ruta=x.js", cabeceras=self.propias())
        self.assertEqual(estado, 200)
        self.assertNotIn("javascript", (r.getheader("Content-Type") or "").lower())
        self.assertEqual(r.getheader("Content-Disposition", "").split(";")[0], "attachment")

    def test_f05_un_archivo_enorme_se_descarga_en_vez_de_cargarse_entero(self):
        grande = servidor.TRABAJO / "grande.pdf"
        grande.write_bytes(b"%PDF-" + b"0" * 2048)
        anterior = servidor.MAX_VISTA_CRUDA
        servidor.MAX_VISTA_CRUDA = 1024
        try:
            _, _, r = self.pedir("GET", "/documento/crudo?ruta=grande.pdf", cabeceras=self.propias())
        finally:
            servidor.MAX_VISTA_CRUDA = anterior
        self.assertEqual(r.getheader("Content-Disposition", "").split(";")[0], "attachment")

    def test_la_comprobacion_de_actualizacion_responde(self):
        estado, cuerpo, _ = self.pedir("GET", "/actualizacion", cabeceras=self.propias())
        self.assertNotEqual(estado, 404)

    def test_diagnostico_exige_token_y_devuelve_comprobaciones(self):
        estado, _, _ = self.pedir("GET", "/diagnostico")
        self.assertEqual(estado, 403)
        estado, cuerpo, _ = self.pedir("GET", "/diagnostico?refrescar=1", cabeceras=self.propias())
        self.assertEqual(estado, 200)
        datos = json.loads(cuerpo)
        self.assertIn("todo_esencial_ok", datos)
        self.assertIn("comprobaciones", datos)
        ids = [c["id"] for c in datos["comprobaciones"]]
        self.assertEqual(ids, ["python", "claude", "gemini", "codex", "omniroute", "trabajo", "menu"])

    def test_app_angular_inyecta_clave_y_bloquea_traversal(self):
        dist = self.carpeta / "web" / "dist"
        dist.mkdir(parents=True, exist_ok=True)
        (dist / "index.html").write_text('<meta name="chat-token" content="__CHAT_TOKEN__"><p>Angular</p>', encoding="utf-8")
        (dist / "main.js").write_text("console.log('ok');", encoding="utf-8")
        (dist / "main-SKI3VXSM.js").write_text("export const x=1;", encoding="utf-8")
        (dist / "styles-GVDKFIAS.css").write_text("body{}", encoding="utf-8")
        (dist / "chunk-ABC12345.js").write_text("export const y=1;", encoding="utf-8")
        (dist / "index-ABC12345.html").write_text('<meta name="chat-token" content="__CHAT_TOKEN__">', encoding="utf-8")
        secreto = self.carpeta / "secreto.txt"
        secreto.write_text("NO_LEER", encoding="utf-8")
        enlace = dist / "fuga.txt"
        enlace.unlink(missing_ok=True)
        symlink_creado = True
        try:
            enlace.symlink_to(secreto)
        except OSError as e:
            if getattr(e, "winerror", None) == 1314:
                symlink_creado = False
            else:
                raise
        try:
            est_redir, _, r_redir = self.pedir("GET", "/app")
            self.assertEqual(est_redir, 302)
            self.assertEqual(r_redir.getheader("Location"), "/app/")

            est_idx, cuerpo_idx, r_idx = self.pedir("GET", "/app/")
            self.assertEqual(est_idx, 200)
            self.assertIn(servidor.CLAVE.encode(), cuerpo_idx)
            self.assertNotIn(b"__CHAT_TOKEN__", cuerpo_idx)
            self.assertIn("style-src 'self'", r_idx.getheader("Content-Security-Policy", ""))
            self.assertEqual(r_idx.getheader("Cache-Control"), "no-store")

            est_spa, _, r_spa = self.pedir("GET", "/app/chat")
            self.assertEqual(est_spa, 200)
            self.assertEqual(r_spa.getheader("Cache-Control"), "no-store")

            est_js, cuerpo_js, r_js = self.pedir("GET", "/app/main.js")
            self.assertEqual(est_js, 200)
            self.assertIn(b"console.log", cuerpo_js)
            self.assertEqual(r_js.getheader("Cache-Control"), "no-store")

            est_html_hash, cuerpo_html_hash, r_html_hash = self.pedir("GET", "/app/index-ABC12345.html")
            self.assertEqual(est_html_hash, 200)
            self.assertIn(servidor.CLAVE.encode(), cuerpo_html_hash)
            self.assertEqual(r_html_hash.getheader("Cache-Control"), "no-store")

            for estatico in ("main-SKI3VXSM.js", "styles-GVDKFIAS.css", "chunk-ABC12345.js"):
                est_h, _, r_h = self.pedir("GET", f"/app/{estatico}")
                self.assertEqual(est_h, 200)
                self.assertEqual(r_h.getheader("Cache-Control"), "private, max-age=31536000, immutable")
                self.assertEqual(r_h.getheader("X-Content-Type-Options"), "nosniff")
                self.assertIn("style-src 'self'", r_h.getheader("Content-Security-Policy", ""))

            est_trav, _, _ = self.pedir("GET", "/app/../../secreto.txt")
            self.assertEqual(est_trav, 404)

            if symlink_creado:
                est_sym, _, _ = self.pedir("GET", "/app/fuga.txt")
                self.assertEqual(est_sym, 404)
        finally:
            shutil.rmtree(self.carpeta / "web", ignore_errors=True)
            secreto.unlink(missing_ok=True)


class RecorteDeHistorial(unittest.TestCase):
    def test_si_cabe_no_toca_nada(self):
        self.assertEqual(servidor.recortar_historial(["[Tú]: a", "[Claude]: b"], 100), "[Tú]: a\n\n[Claude]: b")

    def test_quita_mensajes_enteros_y_conserva_los_recientes(self):
        lineas = [f"[Tú]: mensaje {i} " + "x" * 40 for i in range(10)]
        r = servidor.recortar_historial(lineas, 200)
        self.assertLessEqual(len(r), 200)
        self.assertTrue(r.startswith("...("))
        self.assertIn(lineas[-1], r)
        cuerpo = r.split("...\n\n", 1)[1]
        for parte in cuerpo.split("\n\n"):
            self.assertIn(parte, lineas)        # ninguno cortado por la mitad
        omitidos = int(r.split("(")[1].split(" ")[0])
        self.assertEqual(omitidos + len(cuerpo.split("\n\n")), len(lineas))

    def test_ultimo_mensaje_enorme_conserva_principio_y_final(self):
        enorme = "[Tú]: INICIO " + "y" * 5000 + " FINAL"
        r = servidor.recortar_historial(["[Claude]: antes", enorme], 300)
        self.assertLessEqual(len(r), 300)
        self.assertIn("INICIO", r)
        self.assertIn("FINAL", r)
        self.assertIn("recortado", r)

    def test_parar_entre_reintentos_marca_detenido(self):
        marcha = {"proc": None, "detenido": False}
        with servidor.candado_proc:
            servidor.en_marcha["conv-prueba"] = marcha
        try:
            self.assertTrue(servidor.parar("conv-prueba"))
            self.assertTrue(marcha["detenido"])
        finally:
            servidor.en_marcha.pop("conv-prueba", None)


class IntegracionProcesosWindows(unittest.TestCase):
    def test_responder_gemini_envia_prompt_por_stdin_ndjson(self):
        from unittest import mock
        config = servidor.leer_config()
        with mock.patch.object(servidor, "AGY", "/usr/bin/agy"), \
             mock.patch.object(servidor, "correr", return_value=None) as correr:
            servidor.responder_gemini(config, lambda _: None, [{"autor": "Tú", "texto": "hola"}])
        comando, entrada = correr.call_args.args[0], correr.call_args.args[1]
        self.assertIn("--input-format", comando)
        self.assertIn("--output-format", comando)
        self.assertNotIn("-p", comando)
        payload = json.loads(entrada)
        self.assertEqual(payload["event"], "user")
        self.assertIn("hola", payload["message"]["content"])

    def test_matar_en_windows_delega_en_procesos_sin_killpg(self):
        from unittest import mock
        proc = mock.Mock(pid=4321)
        proc.poll.return_value = None
        with mock.patch.object(servidor.procesos, "es_windows", return_value=True), \
             mock.patch.object(servidor.procesos, "matar_arbol") as matar_arbol:
            servidor.matar(proc)
        matar_arbol.assert_called_once_with(proc, espera=servidor.ESPERA_DETENER, bloqueante=False, es_windows=True)

    def test_omniroute_vivo_usa_timeout_corto_en_loopback(self):
        from unittest import mock
        servidor._estado_omniroute = (0.0, False)
        with mock.patch.object(servidor.socket, "create_connection", side_effect=OSError("refused")) as crear:
            self.assertFalse(servidor.omniroute_vivo(ttl=0))
        self.assertLessEqual(crear.call_args.kwargs["timeout"], 0.2)

    def test_todas_las_cuotas_consulta_en_paralelo(self):
        from unittest import mock
        import time as _t
        servidor._cache_cuotas.update(t=0.0, datos=None)
        def lento_claude():
            _t.sleep(0.15)
            return {"ok": True, "limites": []}
        def lento_gemini():
            _t.sleep(0.15)
            return {"ok": False, "error": "sin sesión"}
        t0 = _t.monotonic()
        with mock.patch.object(servidor, "cuotas_claude", side_effect=lento_claude), \
             mock.patch.object(servidor, "cuotas_gemini", side_effect=lento_gemini), \
             mock.patch.object(servidor, "cuotas_codex", side_effect=lento_gemini):
            datos = servidor.todas_las_cuotas(forzar=True)
        transcurrido = _t.monotonic() - t0
        self.assertTrue(datos["claude"]["ok"])
        self.assertFalse(datos["gemini"]["ok"])
        self.assertLess(transcurrido, 0.27)


if __name__ == "__main__":
    unittest.main()
