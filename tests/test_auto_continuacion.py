"""Pruebas de continuación automática al llegar al límite de 10 minutos (tope de 3 y luego pregunta)."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("CHAT_IAS_SIN_AISLAMIENTO", "1")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import servidor  # noqa: E402


class AutoContinuacionTiempo(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._carpeta = Path(self._tmp.name)
        self._orig_conversaciones = dict(servidor.conversaciones)
        self._patch_carpeta = mock.patch.object(servidor, "carpeta_conversaciones", return_value=self._carpeta)
        self._patch_carpeta.start()
        self.conv = {"id": "c-auto", "titulo": "Prueba", "creada": "2026-11-30T12:00:00",
                     "mensajes": [{"autor": "Tú", "texto": "haz la tarea", "chips": []}]}
        servidor.conversaciones.clear()
        servidor.conversaciones["c-auto"] = self.conv

    def tearDown(self):
        self._patch_carpeta.stop()
        servidor.conversaciones.clear()
        servidor.conversaciones.update(self._orig_conversaciones)
        self._tmp.cleanup()

    def test_prompt_incluye_instruccion_solo_en_continuacion(self):
        normal = servidor.armar_prompt("Gemini", {}, self.conv["mensajes"])
        self.assertNotIn("continuación automática", normal)
        cont = servidor.armar_prompt("Gemini", {}, self.conv["mensajes"], continuacion=(2, 3))
        self.assertIn("continuación automática 2 de 3", cont)
        self.assertIn("sin repetir", cont)

    def test_continua_una_vez_y_sigue_con_la_siguiente_ia(self):
        llamadas = []

        def falso_gemini(config, enviar, mensajes, marcha=None, proyecto=None, rol=None, equipo=None, continuacion=None):
            llamadas.append(("gemini", continuacion))
            if continuacion is None:
                marcha["tiempo_agotado"] = True
                return "Avance parcial 1", None, "gemini-test"
            return "Trabajo terminado", None, "gemini-test"

        def falso_claude(config, enviar, mensajes, marcha=None, proyecto=None, rol=None, equipo=None, continuacion=None):
            llamadas.append(("claude", continuacion))
            return "Visto por Claude", None, "claude-test"

        ronda = servidor.Ronda(self.conv, ["gemini", "claude"], "libre")
        with mock.patch.object(servidor, "AGY", "agy-fake"), \
             mock.patch.object(servidor, "CLAUDE", "claude-fake"), \
             mock.patch.object(servidor, "responder_gemini", side_effect=falso_gemini), \
             mock.patch.object(servidor, "responder_claude", side_effect=falso_claude), \
             mock.patch.object(servidor, "leer_config", return_value={}):
            servidor.ejecutar_ronda(ronda, self.conv)

        self.assertEqual(llamadas, [("gemini", None), ("gemini", (1, 3)), ("claude", None)])
        self.assertEqual(ronda.motivo, "fin")
        msgs = self.conv["mensajes"]
        self.assertEqual(len(msgs), 4)
        self.assertIn("Continúa automáticamente (1/3)", msgs[1]["texto"])
        self.assertEqual(msgs[2]["texto"], "Trabajo terminado")
        self.assertEqual(msgs[3]["texto"], "Visto por Claude")
        turnos = [e for e in ronda.eventos if e.get("t") == "turno"]
        self.assertEqual(turnos[1].get("continuacion"), 1)
        self.assertEqual(turnos[1].get("max_continuaciones"), 3)

    def test_tope_de_3_continuaciones_pregunta_y_pausa_ronda(self):
        llamadas = []

        def siempre_agota(config, enviar, mensajes, marcha=None, proyecto=None, rol=None, equipo=None, continuacion=None):
            llamadas.append(continuacion)
            marcha["tiempo_agotado"] = True
            return f"Bloque {continuacion}", None, "gemini-test"

        claude_mock = mock.MagicMock(return_value=("No debería hablar", None, "claude-test"))
        ronda = servidor.Ronda(self.conv, ["gemini", "claude"], "libre")
        with mock.patch.object(servidor, "AGY", "agy-fake"), \
             mock.patch.object(servidor, "CLAUDE", "claude-fake"), \
             mock.patch.object(servidor, "responder_gemini", side_effect=siempre_agota), \
             mock.patch.object(servidor, "responder_claude", claude_mock), \
             mock.patch.object(servidor, "leer_config", return_value={}):
            servidor.ejecutar_ronda(ronda, self.conv)

        # Turno inicial + 3 continuaciones automáticas = 4 intentos
        self.assertEqual(llamadas, [None, (1, 3), (2, 3), (3, 3)])
        self.assertEqual(ronda.motivo, "pregunta")
        claude_mock.assert_not_called()
        ultimo = self.conv["mensajes"][-1]["texto"]
        self.assertIn("tras 3 continuaciones automáticas", ultimo)
        self.assertIn("❓ ¿Quieres que Gemini siga", ultimo)
        self.assertIn("🔘 Sí, continuar", ultimo)
        self.assertIn("🔘 Parar aquí", ultimo)

    def test_detenido_por_usuario_corta_sin_continuar(self):
        llamadas = []

        def detiene(config, enviar, mensajes, marcha=None, proyecto=None, rol=None, equipo=None, continuacion=None):
            llamadas.append(continuacion)
            marcha["detenido"] = True
            marcha["tiempo_agotado"] = True
            return "Parcial", None, "gemini-test"

        ronda = servidor.Ronda(self.conv, ["gemini"], "libre")
        with mock.patch.object(servidor, "AGY", "agy-fake"), \
             mock.patch.object(servidor, "responder_gemini", side_effect=detiene), \
             mock.patch.object(servidor, "leer_config", return_value={}):
            servidor.ejecutar_ronda(ronda, self.conv)

        self.assertEqual(llamadas, [None])
        self.assertEqual(ronda.motivo, "parada")

    def test_modo_revisar_conserva_hubo_cambios_entre_continuaciones(self):
        llamadas = []

        def ejecutor(config, enviar, mensajes, marcha=None, proyecto=None, rol=None, equipo=None, continuacion=None):
            llamadas.append(("ejecutor", continuacion))
            if continuacion is None:
                marcha["tiempo_agotado"] = True
                return "```python\nx = 1\n```", None, "gemini-test"
            return "Listo, resumen sin bloques de código.", None, "gemini-test"

        def revisor(config, enviar, mensajes, marcha=None, proyecto=None, rol=None, equipo=None, continuacion=None):
            llamadas.append(("revisor", rol))
            return "Revisado OK", None, "claude-test"

        ronda = servidor.Ronda(self.conv, ["gemini", "claude"], "revisar")
        with mock.patch.object(servidor, "AGY", "agy-fake"), \
             mock.patch.object(servidor, "CLAUDE", "claude-fake"), \
             mock.patch.object(servidor, "responder_gemini", side_effect=ejecutor), \
             mock.patch.object(servidor, "responder_claude", side_effect=revisor), \
             mock.patch.object(servidor, "leer_config", return_value={}):
            servidor.ejecutar_ronda(ronda, self.conv)

        self.assertEqual(llamadas, [("ejecutor", None), ("ejecutor", (1, 3)), ("revisor", "revisor")])
        self.assertEqual(ronda.motivo, "fin")

    def test_conversacion_borrada_no_lanza_continuacion(self):
        llamadas = []

        def borra_y_agota(config, enviar, mensajes, marcha=None, proyecto=None, rol=None, equipo=None, continuacion=None):
            llamadas.append(continuacion)
            servidor.conversaciones.pop("c-auto", None)
            marcha["tiempo_agotado"] = True
            return "Parcial", None, "gemini-test"

        ronda = servidor.Ronda(self.conv, ["gemini"], "libre")
        with mock.patch.object(servidor, "AGY", "agy-fake"), \
             mock.patch.object(servidor, "responder_gemini", side_effect=borra_y_agota), \
             mock.patch.object(servidor, "leer_config", return_value={}):
            servidor.ejecutar_ronda(ronda, self.conv)

        self.assertEqual(llamadas, [None])

    def test_tope_cero_usa_aviso_clasico_sin_continuar(self):
        llamadas = []

        def agota(config, enviar, mensajes, marcha=None, proyecto=None, rol=None, equipo=None, continuacion=None):
            llamadas.append(continuacion)
            marcha["tiempo_agotado"] = True
            return "Parcial", None, "gemini-test"

        ronda = servidor.Ronda(self.conv, ["gemini"], "libre")
        with mock.patch.object(servidor, "MAX_CONTINUACIONES_TIEMPO", 0), \
             mock.patch.object(servidor, "AGY", "agy-fake"), \
             mock.patch.object(servidor, "responder_gemini", side_effect=agota), \
             mock.patch.object(servidor, "leer_config", return_value={}):
            servidor.ejecutar_ronda(ronda, self.conv)

        self.assertEqual(llamadas, [None])
        self.assertIn("más pequeño", self.conv["mensajes"][-1]["texto"])


if __name__ == "__main__":
    unittest.main()
