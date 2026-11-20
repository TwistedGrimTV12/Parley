"""Pruebas del servidor con IAs falsas: no se llama a Claude ni a Antigravity de verdad.

Ejecutar desde la carpeta del proyecto:  python3 -m unittest discover -s tests -v
"""

import base64
import http.client
import json
import os
import shutil
import stat
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="chat-ias-pruebas-"))
os.environ["HOME"] = str(TMP / "home")          # que no lea las skills reales del usuario
(TMP / "home").mkdir()
sys.path.insert(0, str(RAIZ))
import servidor  # noqa: E402

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=")


def programa_falso(nombre, cuerpo):
    ruta = TMP / "bin" / nombre
    ruta.parent.mkdir(exist_ok=True)
    ruta.write_text("#!/bin/sh\n" + cuerpo)
    ruta.chmod(ruta.stat().st_mode | stat.S_IEXEC)
    return str(ruta)


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.carpeta = TMP / "app"
        cls.carpeta.mkdir(exist_ok=True)
        for nombre in ("index.html", "app.js", "estilos-basico.css"):
            shutil.copy(RAIZ / nombre, cls.carpeta / nombre)
        (cls.carpeta / "iconos").mkdir(exist_ok=True)
        shutil.copy(RAIZ / "iconos" / "chat-ias.svg", cls.carpeta / "iconos" / "chat-ias.svg")
        servidor.CARPETA = cls.carpeta
        servidor.TRABAJO = TMP / "trabajo"
        servidor.ADJUNTOS = servidor.TRABAJO / "adjuntos"
        servidor.ARCHIVO_CONFIG = cls.carpeta / "config.json"
        servidor.ARCHIVO_USO = cls.carpeta / "uso.json"   # que los tests no toquen el uso real
        # agy falso que tarda un poco (para ver que el servidor no se bloquea entero)
        # y apunta en qué carpeta lo lanzaron y con qué prompt.
        servidor.AGY = programa_falso(
            "agy", f"pwd > {TMP}/agy-cwd.txt\nfor a; do ultimo=$a; done\nprintf '%s' \"$ultimo\" > {TMP}/agy-prompt.txt\n"
            "sleep 1.5\necho '{\"event\":\"result\",\"result\":{\"status\":\"SUCCESS\",\"response\":\"hola\"}}'\n")
        servidor.CLAUDE = programa_falso("claude", "cat >/dev/null\necho '{\"type\":\"result\",\"result\":\"hola\"}'\n")
        cls.srv = servidor.ThreadingHTTPServer(("127.0.0.1", 0), servidor.Manejador)
        cls.puerto = cls.srv.server_address[1]
        servidor.PUERTO = cls.puerto
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def setUp(self):
        servidor.ARCHIVO_CONFIG.unlink(missing_ok=True)
        servidor.historial.clear()
        servidor.conversacion.update(id=None, creada=None)
        shutil.rmtree(servidor.carpeta_conversaciones(), ignore_errors=True)

    def pedir(self, metodo, ruta, cuerpo=None, cabeceras=None, crudo=None):
        c = http.client.HTTPConnection("127.0.0.1", self.puerto, timeout=10)
        datos = crudo if crudo is not None else (json.dumps(cuerpo).encode() if cuerpo is not None else None)
        h = {"Host": f"127.0.0.1:{self.puerto}"}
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

    def test_sin_clave_no_se_lanza_ninguna_ia(self):
        estado, _, _ = self.pedir("POST", "/responder", {"ia": "gemini"}, {"Content-Type": "text/plain"})
        self.assertEqual(estado, 403)
        self.assertEqual(servidor.historial, [])

    def test_sin_clave_no_se_escribe_en_el_historial(self):
        estado, _, _ = self.pedir("POST", "/mensaje", {"texto": "hola"})
        self.assertEqual(estado, 403)
        self.assertEqual(servidor.historial, [])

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
        estado, _, _ = self.pedir("POST", "/mensaje", {"texto": "hola"}, self.propias())
        self.assertEqual(estado, 200)
        self.assertEqual(servidor.historial[-1]["texto"], "hola")
        estado, cuerpo, _ = self.pedir("GET", "/estado", cabeceras=self.propias())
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
        return self.pedir("POST", "/subir", {"nombre": nombre, "datos": base64.b64encode(datos).decode()},
                          self.propias())

    def test_una_imagen_de_verdad_se_guarda_y_se_sirve(self):
        estado, cuerpo, _ = self.subir("foto.png", PNG)
        self.assertEqual(estado, 200)
        nombre = json.loads(cuerpo)["nombre"]
        estado, datos, r = self.pedir("GET", "/adjuntos/" + nombre)
        self.assertEqual((estado, datos), (200, PNG))
        self.assertEqual(r.getheader("X-Content-Type-Options"), "nosniff")

    def test_una_pagina_html_disfrazada_no_se_acepta(self):
        estado, _, _ = self.subir("trampa.html", b"<script>alert(1)</script>")
        self.assertEqual(estado, 400)
        estado, _, _ = self.subir("trampa.png", b"<script>alert(1)</script>")
        self.assertEqual(estado, 400)
        self.assertFalse(any(servidor.ADJUNTOS.glob("*trampa*")) if servidor.ADJUNTOS.exists() else False)

    def test_la_extension_sale_del_contenido_y_no_del_nombre(self):
        estado, cuerpo, _ = self.subir("foto.html", PNG)
        self.assertEqual(estado, 200)
        self.assertTrue(json.loads(cuerpo)["nombre"].endswith(".png"))

    def test_base64_roto_da_error_y_no_tumba_la_conexion(self):
        estado, _, _ = self.pedir("POST", "/subir", {"nombre": "a.png", "datos": "esto no es base64!!"},
                                  self.propias())
        self.assertEqual(estado, 400)

    def test_un_cuerpo_enorme_se_rechaza_sin_leerlo(self):
        h = self.propias()
        h["Content-Length"] = str(servidor.MAX_CUERPO + 1)
        estado, _, _ = self.pedir("POST", "/subir", crudo=b"{}", cabeceras=h)
        self.assertEqual(estado, 413)

    def test_json_roto_da_400(self):
        estado, _, _ = self.pedir("POST", "/mensaje", crudo=b"{no es json", cabeceras=self.propias())
        self.assertEqual(estado, 400)

    def test_no_se_sale_de_la_carpeta_adjuntos(self):
        estado, _, _ = self.pedir("GET", "/adjuntos/..%2Fservidor.py")
        self.assertEqual(estado, 404)
        servidor.ARCHIVO_CONFIG.write_text("{}")
        self.pedir("POST", "/mensaje", {"texto": "x", "imagenes": ["../config.json", "../../etc/passwd"]},
                   self.propias())
        self.assertEqual(servidor.historial[-1]["imagenes"], [])

    def test_se_reconocen_los_cuatro_formatos(self):
        self.assertEqual(servidor.tipo_imagen(PNG), ".png")
        self.assertEqual(servidor.tipo_imagen(b"\xff\xd8\xff\xe0" + b"0" * 20), ".jpg")
        self.assertEqual(servidor.tipo_imagen(b"GIF89a" + b"0" * 20), ".gif")
        self.assertEqual(servidor.tipo_imagen(b"RIFF\x10\x00\x00\x00WEBPVP8 "), ".webp")
        self.assertIsNone(servidor.tipo_imagen(b"<svg onload=alert(1)>"))

    def test_solo_se_sirven_imagenes_desde_adjuntos(self):
        servidor.ADJUNTOS.mkdir(exist_ok=True)
        (servidor.ADJUNTOS / "viejo.html").write_text("<script>alert(1)</script>")
        estado, _, _ = self.pedir("GET", "/adjuntos/viejo.html")
        self.assertEqual(estado, 404)


class Concurrencia(Base):
    def test_mientras_una_ia_responde_el_resto_del_servidor_sigue_contestando(self):
        h = self.propias()
        hilo = threading.Thread(target=self.pedir, args=("POST", "/responder", {"ia": "gemini"}, h))
        hilo.start()
        time.sleep(0.3)                       # agy falso tarda 1,5 s
        inicio = time.monotonic()
        estado, _, _ = self.pedir("GET", "/estado", cabeceras=h)
        self.assertEqual(estado, 200)
        self.assertLess(time.monotonic() - inicio, 0.8, "/estado no debe esperar a que termine la IA")
        hilo.join()
        self.assertEqual(servidor.historial[-1]["texto"], "hola")


class HistorialDeConversaciones(Base):
    def mensaje(self, h, texto):
        return self.pedir("POST", "/mensaje", {"texto": texto}, h)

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
        self.mensaje(h, "primera pregunta")
        [c] = self.lista(h)
        self.assertEqual((c["titulo"], c["mensajes"], c["actual"]), ("primera pregunta", 1, True))
        self.pedir("POST", "/reiniciar", {}, h)
        self.assertEqual(servidor.historial, [])
        self.mensaje(h, "otra cosa")
        self.assertEqual(len(self.lista(h)), 2)
        estado, cuerpo, _ = self.pedir("POST", "/reanudar", {"id": c["id"]}, h)
        self.assertEqual(estado, 200)
        self.assertEqual([m["texto"] for m in json.loads(cuerpo)["historial"]], ["primera pregunta"])
        self.assertEqual([m["texto"] for m in servidor.historial], ["primera pregunta"])
        self.mensaje(h, "sigo aquí")    # se añade a la reanudada, no crea otra
        self.assertEqual(len(self.lista(h)), 2)
        self.assertEqual(servidor.leer_conversacion(c["id"])["mensajes"][-1]["texto"], "sigo aquí")

    def test_la_respuesta_de_la_ia_tambien_se_guarda(self):
        h = self.propias()
        self.mensaje(h, "hola")
        self.pedir("POST", "/responder", {"ia": "claude"}, h)
        [c] = self.lista(h)
        self.assertEqual(c["mensajes"], 2)

    def test_identificadores_raros_no_salen_de_la_carpeta(self):
        h = self.propias()
        for malo in ("../config", "..", "a/b", "", "12"):
            self.assertEqual(self.pedir("POST", "/reanudar", {"id": malo}, h)[0], 404)
            self.assertEqual(self.pedir("POST", "/borrar-conversacion", {"id": malo}, h)[0], 400)

    def test_un_archivo_danado_no_rompe_la_lista(self):
        h = self.propias()
        self.mensaje(h, "buena")
        (servidor.carpeta_conversaciones() / ("9" * 13 + ".json")).write_text("{no es json")
        self.assertEqual([c["titulo"] for c in self.lista(h)], ["buena"])
        self.assertEqual(self.pedir("POST", "/reanudar", {"id": "9" * 13}, h)[0], 404)

    def test_borrar_la_actual_vacia_el_chat(self):
        h = self.propias()
        self.mensaje(h, "borrame")
        [c] = self.lista(h)
        _, cuerpo, _ = self.pedir("POST", "/borrar-conversacion", {"id": c["id"]}, h)
        self.assertTrue(json.loads(cuerpo)["era_la_actual"])
        self.assertEqual((self.lista(h), servidor.historial), ([], []))

    def test_no_se_cambia_de_conversacion_mientras_una_ia_responde(self):
        h = self.propias()
        self.mensaje(h, "antes")
        [c] = self.lista(h)
        hilo = threading.Thread(target=self.pedir, args=("POST", "/responder", {"ia": "gemini"}, h))
        hilo.start()
        time.sleep(0.3)
        self.assertEqual(self.pedir("POST", "/reanudar", {"id": c["id"]}, h)[0], 409)
        hilo.join()


class NoSeMezclanConversaciones(Base):
    """Bug real: se abrió una conversación nueva mientras Claude respondía y su respuesta acabó en la nueva."""

    def conv(self, h):
        return json.loads(self.pedir("GET", "/estado", cabeceras=h)[1])["conv"]

    def test_no_se_empieza_otra_mientras_una_ia_responde(self):
        h = self.propias()
        self.pedir("POST", "/mensaje", {"texto": "benchmarking"}, h)
        hilo = threading.Thread(target=self.pedir, args=("POST", "/responder", {"ia": "gemini"}, h))
        hilo.start()
        time.sleep(0.3)
        self.assertEqual(self.pedir("POST", "/reiniciar", {}, h)[0], 409)
        hilo.join()
        self.assertEqual([m["autor"] for m in servidor.historial], ["Tú", "Gemini"])

    def test_si_la_conversacion_cambia_igual_la_respuesta_va_a_la_suya(self):
        h = self.propias()
        self.pedir("POST", "/mensaje", {"texto": "benchmarking"}, h)
        vieja = servidor.conversacion["id"]
        hilo = threading.Thread(target=self.pedir, args=("POST", "/responder", {"ia": "gemini"}, h))
        hilo.start()
        time.sleep(0.3)
        with servidor.candado:        # cambio que se cuela (p. ej. otra ventana justo a la vez)
            servidor.nueva_conversacion()
        self.pedir("POST", "/mensaje", {"texto": "el mando"}, h)
        hilo.join()
        self.assertEqual([m["texto"] for m in servidor.historial], ["el mando"])
        guardada = servidor.leer_conversacion(vieja)["mensajes"]
        self.assertEqual([(m["autor"], m["texto"]) for m in guardada], [("Tú", "benchmarking"), ("Gemini", "hola")])

    def test_una_ventana_con_otra_conversacion_no_puede_hablar_en_esta(self):
        h = self.propias()
        vieja = self.conv(h)
        self.pedir("POST", "/mensaje", {"texto": "uno", "conv": vieja}, h)
        self.pedir("POST", "/reiniciar", {}, h)
        self.assertNotEqual(self.conv(h), vieja)
        self.assertEqual(self.pedir("POST", "/mensaje", {"texto": "dos", "conv": vieja}, h)[0], 409)
        self.assertEqual(self.pedir("POST", "/responder", {"ia": "claude", "conv": vieja}, h)[0], 409)
        self.assertEqual(servidor.historial, [])

    def test_las_respuestas_traen_la_conversacion_nueva(self):
        h = self.propias()
        _, c, _ = self.pedir("POST", "/reiniciar", {}, h)
        self.assertEqual(json.loads(c)["conv"], self.conv(h))


class Parar(Base):
    def test_sin_clave_no_se_puede_parar(self):
        self.assertEqual(self.pedir("POST", "/parar", {})[0], 403)

    def test_parar_corta_a_la_ia_y_guarda_lo_que_llevaba(self):
        h = self.propias()
        self.pedir("POST", "/mensaje", {"texto": "hola"}, h)
        res = {}
        hilo = threading.Thread(target=lambda: res.update(r=self.pedir("POST", "/responder", {"ia": "gemini"}, h)))
        hilo.start()
        time.sleep(0.4)                       # agy falso tarda 1,5 s
        inicio = time.monotonic()
        _, c, _ = self.pedir("POST", "/parar", {}, h)
        self.assertTrue(json.loads(c)["parado"])
        hilo.join()
        self.assertLess(time.monotonic() - inicio, 1.0, "la IA debe cortarse enseguida")
        ultimo = servidor.historial[-1]
        self.assertEqual(ultimo["autor"], "Gemini")
        self.assertIn("Detenido", ultimo["texto"])
        fin = json.loads(res["r"][1].decode().strip().splitlines()[-1])
        self.assertTrue(fin.get("detenido"))
        self.assertFalse(servidor.turno.locked())

    def test_parar_sin_nada_en_marcha_no_falla(self):
        _, c, _ = self.pedir("POST", "/parar", {}, self.propias())
        self.assertFalse(json.loads(c)["parado"])


class Prompt(Base):
    def test_las_ias_saben_proponer_opciones_y_no_mezclar_otras_sesiones(self):
        servidor.historial.append({"autor": "Tú", "texto": "hola", "chips": []})
        p = servidor.armar_prompt("Claude", {})
        self.assertIn("🔘", p)
        self.assertIn("otras conversaciones", p)

    def test_los_resumenes_de_compactacion_importados_no_llegan_a_las_ias(self):
        servidor.historial.append({"autor": "Tú", "texto": "This session is being continued from a previous "
                                   "conversation. Continue without asking the user", "chips": []})
        servidor.historial.append({"autor": "Tú", "texto": "lo de ahora", "chips": []})
        p = servidor.armar_prompt("Gemini", {})
        self.assertNotIn("Continue without asking", p)
        self.assertIn("lo de ahora", p)


class CarpetaDeTrabajo(Base):
    """Las IAs trabajan en su propia carpeta, no en la del programa (donde está config.json)."""

    def test_las_ias_se_lanzan_en_la_carpeta_de_trabajo_y_se_crea_sola(self):
        shutil.rmtree(servidor.TRABAJO, ignore_errors=True)
        self.pedir("POST", "/mensaje", {"texto": "hola"}, self.propias())
        self.pedir("POST", "/responder", {"ia": "gemini"}, self.propias())
        self.assertEqual((TMP / "agy-cwd.txt").read_text().strip(), str(servidor.TRABAJO))
        prompt = (TMP / "agy-prompt.txt").read_text()
        self.assertIn(f"Trabajan juntos en la carpeta {servidor.TRABAJO}", prompt)
        self.assertNotIn(str(self.carpeta), prompt)

    def test_la_configuracion_no_esta_dentro_de_la_carpeta_de_trabajo(self):
        self.assertFalse(servidor.ARCHIVO_CONFIG.resolve().is_relative_to(servidor.TRABAJO.resolve()))

    def test_los_adjuntos_si_estan_dentro_para_que_las_ias_los_abran(self):
        self.assertTrue(servidor.ADJUNTOS.resolve().is_relative_to(servidor.TRABAJO.resolve()))


class Programas(unittest.TestCase):
    def test_encuentra_claude_y_agy_en_local_bin_aunque_no_esten_en_el_path(self):
        local_bin = TMP / "home" / ".local" / "bin"
        local_bin.mkdir(parents=True, exist_ok=True)
        falso = local_bin / "programa-solo-en-local-bin"
        falso.write_text("#!/bin/sh\n")
        falso.chmod(0o755)
        self.assertEqual(servidor.buscar("programa-solo-en-local-bin"), str(falso))
        self.assertIsNone(servidor.buscar("programa-que-no-existe-en-ningun-sitio"))


class RutasDeImagenes(unittest.TestCase):
    def test_patron_de_rutas(self):
        casos = {
            "file:///home/g/z.webp": ["/home/g/z.webp"],
            "guardada en /tmp/salida/dibujo.PNG.": ["/tmp/salida/dibujo.PNG"],
            "en C:\\Users\\a\\y.jpg ok": [],
            "(guardada en /home/g/f.jpeg)": ["/home/g/f.jpeg"],
            "https://ej.com/i.png": [],
            "mira /tmp/a b/c.png": [],
        }
        for texto, esperado in casos.items():
            self.assertEqual(servidor.RE_RUTA_IMAGEN.findall(texto), esperado, texto)

    def test_reconoce_rutas_de_linux(self):
        carpeta = TMP / "imgs"
        carpeta.mkdir(exist_ok=True)
        (carpeta / "dibujo.png").write_bytes(PNG)
        servidor.ADJUNTOS = TMP / "adjuntos-rutas"
        nombres = servidor.imagenes_de(f"La guardé en {carpeta / 'dibujo.png'} para que la veas.")
        self.assertEqual(nombres, ["dibujo.png"])


if __name__ == "__main__":
    unittest.main()
