"""M-2: consentimiento antes de enviar la conversación a proveedores externos + filtro de secretos.

Ejecutar desde la carpeta tests:  python3 -m unittest test_consentimiento_terceros -v
"""

import json
import unittest
from unittest import mock

from test_deepseek import CLAVE_FALSA, PETICIONES, BaseDeepSeek
from test_servidor import programa_falso_py, servidor

SK = "sk-" + "a1B2c3D4e5F6g7H8i9J0k1L2"
OCULTO = "[SECRETO OCULTADO]"


class BaseConsentimiento(BaseDeepSeek):
    def setUp(self):
        super().setUp()
        # estos tests parten SIN consentimiento (la base de DeepSeek lo concede para sus propias pruebas)
        servidor.guardar_config({"consentimiento_terceros": False})

    def ronda(self, h, conv, ias, **extra):
        return self.pedir("POST", "/ronda", {"conv": conv, "ias": ias, **extra}, h)


class BloqueoRonda(BaseConsentimiento):
    def test_sin_consentimiento_deepseek_y_aistudio_dan_428(self):
        h = self.propias()
        conv = self.nueva(h, "hola")
        for ias in (["deepseek"], ["aistudio"], ["claude", "deepseek"], ["gemini", "aistudio"]):
            estado, cuerpo, _ = self.ronda(h, conv, ias)
            self.assertEqual(estado, 428, ias)
            datos = json.loads(cuerpo)
            self.assertEqual(datos["codigo"], "consentimiento_terceros")
            self.assertTrue(datos["error"])
        self.assertEqual(PETICIONES, [])

    def test_solo_ias_locales_no_se_bloquean(self):
        # codex falso (como BaseCodex): jamás se lanza el binario real
        codex_previo = servidor.CODEX
        self.addCleanup(setattr, servidor, "CODEX", codex_previo)
        servidor.CODEX = programa_falso_py(
            "codex",
            """
            import sys
            sys.stdin.read()
            print('{"type":"item.completed","item":{"id":"i3","type":"agent_message","text":"hola"}}', flush=True)
            print('{"type":"turn.completed","usage":{"input_tokens":1,"output_tokens":1}}', flush=True)
            """,
        )
        h = self.propias()
        conv = self.nueva(h, "hola")
        estado, cuerpo, _ = self.ronda(h, conv, ["claude", "gemini", "codex"])
        self.assertNotEqual(estado, 428, cuerpo)
        # esperar a que la ronda termine antes de salir
        _, ev, _ = self.pedir("GET", f"/ronda/eventos?conv={conv}&desde=0", None, h)
        ultimo = json.loads(ev.decode().strip().splitlines()[-1])
        self.assertEqual(ultimo["t"], "ronda_fin")

    def test_tras_aceptar_ya_no_hay_428(self):
        h = self.propias()
        conv = self.nueva(h, "hola")
        self.assertEqual(self.ronda(h, conv, ["deepseek"])[0], 428)
        self.assertEqual(self.pedir("POST", "/config", {"consentimiento_terceros": True}, h)[0], 200)
        self.assertEqual(self.ronda(h, conv, ["deepseek"])[0], 200)
        self.pedir("GET", f"/ronda/eventos?conv={conv}&desde=0", None, h)

    def test_reintento_tambien_exige_consentimiento(self):
        h = self.propias()
        conv = self.nueva(h, "hola")
        c = servidor.leer_conversacion(conv)
        c["mensajes"].append({"autor": "OpenRouter free", "texto": "⚠️ fallo"})
        servidor.guardar(c)
        servidor.conversaciones.clear()
        estado, cuerpo, _ = self.ronda(h, conv, ["deepseek"], reintentar=True)
        self.assertEqual(estado, 428, cuerpo)


class BloqueoResponder(BaseConsentimiento):
    def test_responder_sin_consentimiento_da_428(self):
        h = self.propias()
        conv = self.nueva(h, "hola")
        for ia in ("deepseek", "aistudio"):
            estado, cuerpo, _ = self.responder(h, conv, ia)
            self.assertEqual(estado, 428, ia)
            self.assertEqual(json.loads(cuerpo)["codigo"], "consentimiento_terceros")
        self.assertEqual(PETICIONES, [])

    def test_responder_con_consentimiento_funciona(self):
        servidor.guardar_config({"consentimiento_terceros": True})
        h = self.propias()
        conv = self.nueva(h, "hola")
        self.assertEqual(self.responder(h, conv, "deepseek")[0], 200)


class ConfigConsentimiento(BaseConsentimiento):
    def test_por_defecto_es_falso(self):
        self.assertIs(servidor.leer_config()["consentimiento_terceros"], False)

    def test_acepta_booleano_y_vive_solo_en_la_sesion(self):
        h = self.propias()
        self.assertEqual(self.pedir("POST", "/config", {"consentimiento_terceros": True}, h)[0], 200)
        en_disco = json.loads(servidor.ARCHIVO_CONFIG.read_text(encoding="utf-8"))
        self.assertNotIn("consentimiento_terceros", en_disco)
        self.assertIs(servidor.leer_config()["consentimiento_terceros"], True)
        self.assertEqual(self.pedir("POST", "/config", {"consentimiento_terceros": False}, h)[0], 200)
        self.assertIs(servidor.leer_config()["consentimiento_terceros"], False)

    def test_rechaza_no_booleanos(self):
        h = self.propias()
        for malo in ("si", 1, None, "true", []):
            self.assertEqual(self.pedir("POST", "/config", {"consentimiento_terceros": malo}, h)[0], 400, malo)


class PermisoPorSesion(BaseConsentimiento):
    def test_config_json_a_mano_no_concede_el_permiso(self):
        servidor.ARCHIVO_CONFIG.write_text(json.dumps({"consentimiento_terceros": True}), encoding="utf-8")
        self.assertIs(servidor.leer_config()["consentimiento_terceros"], False)
        h = self.propias()
        conv = self.nueva(h, "hola")
        self.assertEqual(self.ronda(h, conv, ["deepseek"])[0], 428)
        self.assertEqual(PETICIONES, [])

    def test_guardar_config_no_escribe_la_clave_en_disco(self):
        servidor.guardar_config({"consentimiento_terceros": True})
        self.assertIs(servidor.leer_config()["consentimiento_terceros"], True)
        en_disco = json.loads(servidor.ARCHIVO_CONFIG.read_text(encoding="utf-8"))
        self.assertNotIn("consentimiento_terceros", en_disco)


class RevocarAMitadDeRonda(BaseConsentimiento):
    MENSAJES = [{"autor": "Tú", "texto": "hola"}]

    def llamar(self, al_crear_conexion=None):
        servidor.guardar_config({"consentimiento_terceros": True})
        config = servidor.leer_config()            # el config recibido todavía dice True
        self.assertIs(config["consentimiento_terceros"], True)
        conn = mock.MagicMock()

        def crear(*a, **k):
            if al_crear_conexion:
                al_crear_conexion()
            return conn
        with mock.patch.object(servidor.http.client, "HTTPConnection", side_effect=crear) as clase, \
                mock.patch.object(servidor.http.client, "HTTPSConnection", side_effect=crear):
            r = servidor.responder_omniroute("deepseek", config, lambda e: None, list(self.MENSAJES))
        return r, conn, clase

    def comprobar(self, r, conn):
        self.assertEqual(conn.request.call_count, 0)
        self.assertEqual(r, ("", "Permiso retirado: no se envió la conversación a un proveedor externo.", None))
        self.assertFalse(servidor.es_transitorio(r[1]))

    def test_retirado_antes_de_conectar(self):
        servidor.guardar_config({"consentimiento_terceros": True})
        config = servidor.leer_config()
        servidor.guardar_config({"consentimiento_terceros": False})
        conn = mock.MagicMock()
        with mock.patch.object(servidor.http.client, "HTTPConnection", return_value=conn) as clase:
            r = servidor.responder_omniroute("deepseek", config, lambda e: None, list(self.MENSAJES))
        self.comprobar(r, conn)
        self.assertEqual(clase.call_count, 0)

    def test_retirado_justo_antes_del_request(self):
        revocar = lambda: servidor.guardar_config({"consentimiento_terceros": False})
        r, conn, _ = self.llamar(revocar)
        self.comprobar(r, conn)


class RedactarSecretos(unittest.TestCase):
    def test_bearer_en_minusculas_se_oculta(self):
        t = "bearer " + "t" * 24
        self.assertEqual(servidor.redactar_secretos(f"x {t} y"), f"x {OCULTO} y")

    def test_bearer_no_cruza_la_linea(self):
        t = "Bearer\n" + "t" * 24
        self.assertEqual(servidor.redactar_secretos(t), t)

    def test_valores_exactos_extra_se_ocultan(self):
        r = servidor.redactar_secretos("a clave-exacta-1 b", extra=("clave-exacta-1",))
        self.assertEqual(r, f"a {OCULTO} b")

    def test_extra_vacio_o_corto_se_ignora(self):
        t = "abc abcdefg hola"
        self.assertEqual(servidor.redactar_secretos(t, extra=("", None, "abc", "abcdefg")), t)

    def test_patrones_se_ocultan(self):
        casos = [
            "sk-" + "A" * 20,
            "sk-ant-api03-" + "abcDEF12_-" * 3,
            "sk-or-v1-" + "0123456789abcdef" * 2,
            "AIza" + "B" * 35,
            "ghp_" + "a" * 36, "gho_" + "b" * 36, "ghu_" + "c" * 36, "ghs_" + "d" * 36, "ghr_" + "e" * 36,
            "github_pat_" + "F" * 22 + "_x",
            "AKIA" + "0123456789ABCDEF",
            "xoxb-1234567890-abc", "xoxp-1234567890-abc", "xoxa-1234567890-abc",
            "xoxr-1234567890-abc", "xoxs-1234567890-abc",
            "Bearer " + "t" * 24,
            "-----BEGIN RSA PRIVATE KEY-----\nMIIEvQIBADANBg\nlinea2/+=\n-----END RSA PRIVATE KEY-----",
            "-----BEGIN PRIVATE KEY-----\nabc\n-----END PRIVATE KEY-----",
        ]
        for secreto in casos:
            r = servidor.redactar_secretos(f"antes {secreto} después")
            self.assertEqual(r, f"antes {OCULTO} después", secreto)

    def test_texto_normal_no_cambia(self):
        for t in ("hola mundo", "la palabra sk- suelta", "un skill nuevo", "sk-corto", "Bearer corto",
                  "AIza demasiado corto", "ghp_corta", "xoxb-1", "AKIA123", "código: def f(): return 1\n"):
            self.assertEqual(servidor.redactar_secretos(t), t)

    def test_varios_en_el_mismo_texto(self):
        r = servidor.redactar_secretos(f"a {SK} b AKIA0123456789ABCDEF c")
        self.assertEqual(r, f"a {OCULTO} b {OCULTO} c")


class SecretosAlProveedor(BaseConsentimiento):
    def test_el_cuerpo_enviado_lleva_el_secreto_redactado(self):
        servidor.guardar_config({"consentimiento_terceros": True})
        h = self.propias()
        conv = self.nueva(h, f"mi clave es {SK} ¿la ves?")
        self.assertEqual(self.responder(h, conv, "deepseek")[0], 200)
        enviado = json.dumps(PETICIONES[0]["cuerpo"], ensure_ascii=False)
        self.assertNotIn(SK, enviado)
        self.assertIn(OCULTO, enviado)

    def test_secreto_de_acceso_y_clave_de_omniroute_se_ocultan(self):
        servidor.guardar_config({"consentimiento_terceros": True})
        h = self.propias()
        acceso = servidor.SECRETO_ACCESO
        self.assertGreaterEqual(len(acceso), 8)
        token, cookie = servidor.CLAVE, servidor.cookie_de_sesion()[1]
        self.assertNotEqual(token, cookie)
        conv = self.nueva(h, f"acceso {acceso} y clave {CLAVE_FALSA}\n"
                             f"curl -H 'X-Chat-Token: {token}' -H 'Cookie: parley=x{cookie}x'")
        self.assertEqual(self.responder(h, conv, "deepseek")[0], 200)
        self.assertEqual(len(PETICIONES), 1)
        enviado = json.dumps(PETICIONES[0]["cuerpo"], ensure_ascii=False)
        self.assertNotIn(acceso, enviado)
        self.assertNotIn(token, enviado)
        self.assertNotIn(cookie, enviado)
        self.assertNotIn(CLAVE_FALSA, enviado)
        self.assertIn(OCULTO, enviado)

    def test_se_oculta_antes_de_recortar_el_historial(self):
        servidor.guardar_config({"consentimiento_terceros": True})
        h = self.propias()
        cuerpo_pem = "\n".join(f"MATERIALSECRETO{i:03d}abcdefghijklmnopqrstuvwxyz0123456789" for i in range(60))
        pem = f"-----BEGIN RSA PRIVATE KEY-----\n{cuerpo_pem}\n-----END RSA PRIVATE KEY-----"
        # relleno tras END: así el final que conserva el recorte ya no incluye END y, si se redactara
        # después de recortar, quedaría un BEGIN huérfano con material secreto que la regex no atrapa
        texto = pem + "\n" + "z" * 1500
        recortado = servidor.recortar_historial([texto], 600)
        self.assertIn("MATERIALSECRETO", recortado)          # precondición: el corte sí parte la clave
        self.assertNotIn("END RSA PRIVATE KEY", recortado)
        self.assertIn("MATERIALSECRETO", servidor.redactar_secretos(recortado))
        conv = self.nueva(h, texto)
        with mock.patch.object(servidor, "MAX_HISTORIAL", 600):
            self.assertEqual(self.responder(h, conv, "deepseek")[0], 200)
        self.assertEqual(len(PETICIONES), 1)
        enviado = json.dumps(PETICIONES[0]["cuerpo"], ensure_ascii=False)
        self.assertNotIn("MATERIALSECRETO", enviado)
        # no se mutó la conversación guardada
        self.assertIn("MATERIALSECRETO", servidor.leer_conversacion(conv)["mensajes"][0]["texto"])


if __name__ == "__main__":
    unittest.main()
