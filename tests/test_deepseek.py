from unittest import mock
"""DeepSeek como tercer colega (solo texto), con una API falsa: no se gasta nada ni se sale a internet.

Ejecutar desde la carpeta del proyecto:  python3 -m unittest discover -s tests -v
"""

import json
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from test_servidor import TMP, Base, servidor

CLAVE_FALSA = "sk-clave-falsa-123456"
PETICIONES = []          # lo que recibió la API falsa: {"auth", "ruta", "cuerpo"}
MODO = {"v": "normal"}   # normal | lento | 401 | 402 | cortado


class ApiFalsa(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"      # como la API real: respuesta en trozos («chunked»)

    def do_POST(self):
        largo = int(self.headers.get("Content-Length") or 0)
        cuerpo = json.loads(self.rfile.read(largo) or b"{}")
        PETICIONES.append({"auth": self.headers.get("Authorization"), "ruta": self.path, "cuerpo": cuerpo})
        codigo = MODO["v"] if MODO["v"] in ("401", "402", "503") else ("503" if MODO["v"] == "503_una" and len(PETICIONES) == 1 else "")
        if codigo:
            self.send_response(int(codigo))
            self.send_header("Content-Type", "application/json")
            error = json.dumps({"error": {"message": f"fallo {codigo} con {CLAVE_FALSA}"}}).encode()
            self.send_header("Content-Length", str(len(error)))
            self.end_headers()
            self.wfile.write(error)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()

        def trozo(datos):
            self.wfile.write(f"{len(datos):x}\r\n".encode() + datos + b"\r\n")
            self.wfile.flush()

        def sse(delta, **extra):
            dato = {"model": "DeepSeek-V4-Pro-0813", "choices": [{"index": 0, "delta": delta}], **extra}
            trozo(b"data: " + json.dumps(dato).encode() + b"\n\n")
        try:
            trozo(b": keep-alive\n\n")
            sse({"role": "assistant", "content": ""})
            sse({"reasoning_content": "Pienso "})
            sse({"reasoning_content": "en el bug."})
            if MODO["v"] == "lento":
                time.sleep(8)
            sse({"content": "Revisa el "})
            sse({"content": "índice."})
            ultimo = {"model": "DeepSeek-V4-Pro-0813",
                      "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
                      "usage": {"prompt_tokens": 100, "completion_tokens": 40, "total_tokens": 140,
                                "prompt_cache_hit_tokens": 0, "prompt_cache_miss_tokens": 100}}
            trozo(b"data: " + json.dumps(ultimo).encode() + b"\n\ndata: [DONE]\n\n")
            self.wfile.write(b"0\r\n\r\n")
            self.wfile.flush()
        except OSError:
            pass

    def log_message(self, *a):
        pass


class BaseDeepSeek(Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.api = ThreadingHTTPServer(("127.0.0.1", 0), ApiFalsa)
        threading.Thread(target=cls.api.serve_forever, daemon=True).start()
        servidor.DEEPSEEK_URL = f"http://127.0.0.1:{cls.api.server_address[1]}"
        servidor.ARCHIVO_CLAVE_DEEPSEEK = TMP / "deepseek.key"

    @classmethod
    def tearDownClass(cls):
        cls.api.shutdown()
        cls.api.server_close()
        super().tearDownClass()

    def setUp(self):
        super().setUp()
        PETICIONES.clear()
        MODO["v"] = "normal"
        servidor.ARCHIVO_CLAVE_DEEPSEEK.write_text(CLAVE_FALSA + "\n")
        servidor.ARCHIVO_CLAVE_DEEPSEEK.chmod(0o600)
        servidor._estado_omniroute = (0.0, False)
        servidor.guardar_config({"consentimiento_terceros": True})   # M-2: estas pruebas parten con el consentimiento dado
        servidor.USO["deepseek"].update(tokens=0, turnos=0, coste=0.0)

    def eventos(self, respuesta):
        return [json.loads(l) for l in respuesta[1].decode().strip().splitlines()]

    def ultimo(self, conv):
        return servidor.leer_conversacion(conv)["mensajes"][-1]


class Respuesta(BaseDeepSeek):
    def test_responde_con_texto_y_razonamiento_aparte(self):
        h = self.propias()
        conv = self.nueva(h, "¿qué falla?")
        r = self.responder(h, conv, "deepseek")
        evs = self.eventos(r)
        self.assertEqual("".join(e["v"] for e in evs if e["t"] == "texto"), "Revisa el índice.")
        self.assertEqual("".join(e["v"] for e in evs if e["t"] == "razonamiento"), "Pienso en el bug.")
        m = self.ultimo(conv)
        self.assertEqual((m["autor"], m["texto"]), ("OpenRouter free", "Revisa el índice."))
        self.assertEqual(m["razonamiento"], "Pienso en el bug.")
        self.assertIn("DeepSeek-V4-Pro", m["modelo"])

    def test_la_peticion_lleva_la_clave_el_modelo_y_el_razonamiento_activo(self):
        h = self.propias()
        self.responder(h, self.nueva(h, "hola"), "deepseek")
        p = PETICIONES[0]
        self.assertEqual(p["auth"], f"Bearer {CLAVE_FALSA}")
        self.assertEqual(p["ruta"], "/chat/completions")
        self.assertEqual(p["cuerpo"]["model"], "openrouter/openrouter/free")
        self.assertTrue(p["cuerpo"]["stream"])
        self.assertEqual(p["cuerpo"]["thinking"], {"type": "enabled"})
        self.assertEqual(p["cuerpo"]["reasoning_effort"], "high")
        self.assertNotIn("tools", p["cuerpo"], "DeepSeek es solo texto: ninguna herramienta")

    def test_el_modelo_es_fijo_y_el_esfuerzo_sale_de_la_configuracion(self):
        h = self.propias()
        self.pedir("POST", "/config", {"deepseek_modelo": "deepseek-flash", "deepseek_esfuerzo": "max"}, h)
        self.responder(h, self.nueva(h, "hola"), "deepseek")
        c = PETICIONES[0]["cuerpo"]
        self.assertEqual((c["model"], c["reasoning_effort"]), ("openrouter/openrouter/free", "max"))

    def test_sin_razonamiento_se_pide_modo_normal(self):
        h = self.propias()
        self.pedir("POST", "/config", {"deepseek_esfuerzo": "none"}, h)
        self.responder(h, self.nueva(h, "hola"), "deepseek")
        c = PETICIONES[0]["cuerpo"]
        self.assertEqual(c["thinking"], {"type": "disabled"})
        self.assertNotIn("reasoning_effort", c)

    def test_el_historial_va_en_la_peticion_pero_el_razonamiento_no_llega_a_las_otras_ias(self):
        h = self.propias()
        conv = self.nueva(h, "pregunta original")
        self.responder(h, conv, "deepseek")
        self.assertIn("pregunta original", PETICIONES[0]["cuerpo"]["messages"][-1]["content"])
        p = servidor.armar_prompt("Claude", servidor.leer_config(), servidor.leer_conversacion(conv)["mensajes"])
        self.assertIn("[OpenRouter free]: Revisa el índice.", p)
        self.assertNotIn("Pienso en el bug", p)

    def test_el_uso_se_apunta(self):
        h = self.propias()
        self.responder(h, self.nueva(h, "hola"), "deepseek")
        u = servidor.USO["deepseek"]
        self.assertEqual((u["tokens"], u["turnos"]), (140, 1))
        self.assertEqual(u["coste"], 0)   # el modelo por defecto es OpenRouter free: sin coste
        _, c, _ = self.pedir("GET", "/estado", cabeceras=h)
        self.assertEqual(json.loads(c)["uso"]["deepseek"]["tokens"], 140)


class Errores(BaseDeepSeek):
    def mensaje_de_error(self, h):
        conv = self.nueva(h, "hola")
        self.responder(h, conv, "deepseek")
        return self.ultimo(conv)["texto"]

    def test_sin_clave_igualmente_llama_a_omniroute_sin_cabecera_auth(self):
        # El slot apunta a OmniRoute local, que no pide clave: sin deepseek.key la petición sale sin Authorization.
        servidor.ARCHIVO_CLAVE_DEEPSEEK.unlink()
        self.mensaje_de_error(self.propias())
        self.assertEqual(len(PETICIONES), 1)
        self.assertIsNone(PETICIONES[0]["auth"])

    def test_clave_invalida_no_filtra_la_clave(self):
        MODO["v"] = "401"
        texto = self.mensaje_de_error(self.propias())
        self.assertIn("clave", texto.lower())
        self.assertNotIn(CLAVE_FALSA, texto)

    def test_sin_saldo_lo_dice(self):
        MODO["v"] = "402"
        texto = self.mensaje_de_error(self.propias())
        self.assertIn("saldo", texto.lower())
        self.assertNotIn(CLAVE_FALSA, texto)

    def test_clave_vacia_no_se_envia(self):
        servidor.ARCHIVO_CLAVE_DEEPSEEK.write_text("  \n")
        self.mensaje_de_error(self.propias())
        self.assertIsNone(PETICIONES[-1]["auth"])


class Reintentos(BaseDeepSeek):
    def setUp(self):
        super().setUp()
        self.esperas = servidor.ESPERAS_REINTENTO
        servidor.ESPERAS_REINTENTO = (0.05, 0.05)

    def tearDown(self):
        servidor.ESPERAS_REINTENTO = self.esperas
        super().tearDown()

    def test_un_fallo_transitorio_se_reintenta_solo(self):
        MODO["v"] = "503_una"
        h = self.propias()
        conv = self.nueva(h, "hola")
        ev = self.eventos(self.responder(h, conv, "deepseek"))
        self.assertEqual(len(PETICIONES), 2)
        self.assertEqual([e["t"] for e in ev if e["t"] == "reintento"], ["reintento"])
        self.assertIn("índice", self.ultimo(conv)["texto"])
        self.assertFalse(self.ultimo(conv)["texto"].startswith("⚠️"))

    def test_si_sigue_fallando_se_rinde_tras_los_reintentos(self):
        MODO["v"] = "503"
        h = self.propias()
        conv = self.nueva(h, "hola")
        self.responder(h, conv, "deepseek")
        self.assertEqual(len(PETICIONES), 3)           # 1 intento + 2 reintentos
        self.assertTrue(self.ultimo(conv)["texto"].startswith("⚠️"))

    def test_un_error_que_no_es_transitorio_no_se_reintenta(self):
        MODO["v"] = "401"
        h = self.propias()
        self.responder(h, self.nueva(h, "hola"), "deepseek")
        self.assertEqual(len(PETICIONES), 1)

    def test_el_boton_reintentar_sustituye_el_mensaje_de_error(self):
        MODO["v"] = "402"
        h = self.propias()
        conv = self.nueva(h, "hola")
        self.responder(h, conv, "deepseek")
        self.assertTrue(self.ultimo(conv)["texto"].startswith("⚠️"))
        MODO["v"] = "normal"
        self.assertEqual(self.pedir("POST", "/ronda", {"ias": ["deepseek"], "conv": conv, "reintentar": True}, h)[0], 200)
        self.pedir("GET", f"/ronda/eventos?conv={conv}&desde=0", None, h)
        msgs = servidor.leer_conversacion(conv)["mensajes"]
        self.assertEqual([m["autor"] for m in msgs], ["Tú", "OpenRouter free"])
        self.assertIn("índice", msgs[-1]["texto"])

    def test_reintentar_sin_error_previo_se_rechaza(self):
        h = self.propias()
        conv = self.nueva(h, "hola")
        self.responder(h, conv, "deepseek")
        self.assertEqual(self.pedir("POST", "/ronda", {"ias": ["deepseek"], "conv": conv, "reintentar": True}, h)[0], 400)

    def test_regenerar_sustituye_una_respuesta_correcta(self):
        h = self.propias()
        conv = self.nueva(h, "hola")
        self.responder(h, conv, "deepseek")
        self.assertFalse(self.ultimo(conv)["texto"].startswith("⚠️"))
        peticion = {"ias": ["deepseek"], "conv": conv, "reintentar": True}
        self.assertEqual(self.pedir("POST", "/ronda", peticion, h)[0], 400)   # sin «regenerar» sigue exigiendo un error
        self.assertEqual(self.pedir("POST", "/ronda", {**peticion, "regenerar": True}, h)[0], 200)
        self.pedir("GET", f"/ronda/eventos?conv={conv}&desde=0", None, h)
        msgs = servidor.leer_conversacion(conv)["mensajes"]
        self.assertEqual([m["autor"] for m in msgs], ["Tú", "OpenRouter free"])

    def test_regenerar_rechaza_respuestas_con_rol(self):
        h = self.propias()
        conv = self.nueva(h, "hola")
        self.responder(h, conv, "deepseek")
        servidor.conversaciones[conv]["mensajes"][-1]["rol"] = "ejecutor"
        estado = self.pedir("POST", "/ronda", {"ias": ["deepseek"], "conv": conv, "reintentar": True, "regenerar": True}, h)[0]
        self.assertEqual(estado, 400)


class SkillsPorConversacion(BaseDeepSeek):
    def test_se_guardan_en_la_conversacion_y_se_validan(self):
        h = self.propias()
        conv = self.nueva(h, "hola")
        nombre = "skill-de-prueba"
        parche = mock.patch.object(servidor, "SKILLS", {**servidor.SKILLS, nombre: "/tmp/x"} if isinstance(servidor.SKILLS, dict)
                                   else [*servidor.SKILLS, nombre])
        parche.start()
        self.addCleanup(parche.stop)
        self.assertEqual(self.pedir("POST", "/skills-conversacion", {"conv": conv, "skills": ["no-existe-xyz"]}, h)[0], 400)
        self.assertEqual(self.pedir("POST", "/skills-conversacion", {"conv": conv, "skills": [nombre, nombre]}, h)[0], 400)
        self.assertEqual(self.pedir("POST", "/skills-conversacion", {"conv": "999999", "skills": []}, h)[0], 404)
        self.assertEqual(self.pedir("POST", "/skills-conversacion", {"conv": conv, "skills": [nombre]}, h)[0], 200)
        self.assertEqual(servidor.leer_conversacion(conv)["skills_fijas"], [nombre])
        d = json.loads(self.pedir("POST", "/reanudar", {"id": conv}, h)[1])
        self.assertEqual(d["skills_fijas"], [nombre])


class Parar(BaseDeepSeek):
    def test_parar_corta_la_respuesta_enseguida_y_guarda_lo_que_llevaba(self):
        MODO["v"] = "lento"          # la API falsa se queda 8 s tras el razonamiento
        h = self.propias()
        conv = self.nueva(h, "hola")
        hilo, res = self.en_hilo(h, conv, "deepseek")
        time.sleep(0.8)
        inicio = time.monotonic()
        self.assertTrue(json.loads(self.pedir("POST", "/parar", {"conv": conv}, h)[1])["parado"])
        hilo.join()
        self.assertLess(time.monotonic() - inicio, 2.0)
        m = self.ultimo(conv)
        self.assertIn("Detenido", m["texto"])
        self.assertEqual(m["razonamiento"], "Pienso en el bug.")
        self.assertEqual(servidor.respondiendo(), [])


class ConfiguracionYEstado(BaseDeepSeek):
    def test_esfuerzo_desconocido_se_rechaza(self):
        h = self.propias()
        self.assertEqual(self.pedir("POST", "/config", {"deepseek_esfuerzo": "enorme"}, h)[0], 400)
        self.assertEqual(self.pedir("POST", "/config", {"deepseek_modelo": "--opcion"}, h)[0], 400)
        self.assertEqual(self.pedir("POST", "/config", {"deepseek_modelo": "deepseek-flash"}, h)[0], 200)

    def test_el_estado_siempre_tiene_el_slot_y_nunca_la_clave(self):
        h = self.propias()
        _, c, _ = self.pedir("GET", "/estado", cabeceras=h)
        self.assertTrue(json.loads(c)["deepseek"])
        self.assertNotIn(CLAVE_FALSA, c.decode())

    def test_estado_comprueba_de_verdad_si_omniroute_esta_vivo(self):
        h = self.propias()
        viva = servidor.DEEPSEEK_URL
        try:
            servidor._estado_omniroute = (0.0, False)
            self.assertTrue(json.loads(self.pedir("GET", "/estado", cabeceras=h)[1])["deepseek"])
            servidor.DEEPSEEK_URL = "http://127.0.0.1:1"      # nadie escucha ahí
            servidor._estado_omniroute = (0.0, True)
            self.assertFalse(json.loads(self.pedir("GET", "/estado", cabeceras=h)[1])["deepseek"])
        finally:
            servidor.DEEPSEEK_URL = viva
            servidor._estado_omniroute = (0.0, False)

    def test_omniroute_apagado_da_un_error_que_lo_explica(self):
        h = self.propias()
        viva = servidor.DEEPSEEK_URL
        try:
            servidor.DEEPSEEK_URL = "http://127.0.0.1:1"
            conv = self.nueva(h, "hola")
            self.responder(h, conv, "deepseek")
            texto = self.ultimo(conv)["texto"]
        finally:
            servidor.DEEPSEEK_URL = viva
        self.assertIn("OmniRoute no responde", texto)
        self.assertNotIn("DeepSeek", texto)

    def test_la_lista_de_deepseek_solo_tiene_el_router_fijo(self):
        # (/modelos también consulta a Claude y Gemini, que aquí son falsos y no contestan: se prueba la parte de DeepSeek)
        self.assertEqual([m["id"] for m in servidor.modelos("deepseek")], ["openrouter/openrouter/free"])


class Prompt(BaseDeepSeek):
    MSG = [{"autor": "Tú", "texto": "hola", "chips": []}]

    def test_deepseek_sabe_que_es_solo_texto(self):
        p = servidor.armar_prompt("OpenRouter free", {}, self.MSG)
        self.assertIn("Tú eres OpenRouter free", p)
        self.assertIn("SOLO TEXTO", p)
        self.assertIn("Claude", p)
        self.assertIn("Gemini", p)
        self.assertNotIn("puedes leer, crear y editar archivos", p)
        self.assertIn("ninguno manda", p)

    def test_las_otras_dos_conocen_al_slot_aunque_no_haya_clave(self):
        con = servidor.armar_prompt("Claude", {}, self.MSG)
        self.assertIn("OpenRouter free", con)
        self.assertIn("solo texto", con)
        servidor.ARCHIVO_CLAVE_DEEPSEEK.unlink()
        sin = servidor.armar_prompt("Claude", {}, self.MSG)
        self.assertIn("OpenRouter free", sin)


if __name__ == "__main__":
    unittest.main()
