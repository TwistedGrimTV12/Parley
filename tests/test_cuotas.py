import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
# «servidor» se importa dentro de cada prueba, no aquí: test_servidor.py redirige HOME a una carpeta temporal
# antes de importarlo, y si este archivo (que va antes por orden alfabético) lo importara primero, rompería esa redirección.

SALIDA = (
    "Gemini Models\tWeekly Limit Remaining\t79%\t2026-11-28T15:29:36Z\n"
    "Gemini Models\tFive Hour Limit Remaining\t81.5%\t2026-11-23T23:33:12Z\n"
    "Claude and GPT models\tWeekly Limit Remaining\t100%\t2026-11-30T20:10:04Z\n"
    "linea de ruido sin tabuladores\n"
)


class CuotasGemini(unittest.TestCase):
    def correr(self, salida):
        import servidor
        r = mock.Mock(stdout=salida)
        with mock.patch.object(servidor, "AGY", "/bin/agy"), mock.patch.object(servidor.subprocess, "run", return_value=r):
            return servidor.cuotas_gemini()

    def test_agrupa_y_convierte(self):
        d = self.correr(SALIDA)
        self.assertTrue(d["ok"])
        self.assertEqual([g["grupo"] for g in d["grupos"]], ["Gemini Models", "Claude and GPT models"])
        l = d["grupos"][0]["limites"]
        self.assertEqual((l[0]["restante"], l[1]["restante"]), (79.0, 81.5))
        self.assertIsInstance(l[0]["reinicia"], float)

    def test_sin_datos_da_error_legible(self):
        d = self.correr("no hay sesión\n")
        self.assertFalse(d["ok"])
        self.assertIn("error", d)

    def test_sin_agy(self):
        import servidor
        with mock.patch.object(servidor, "AGY", None):
            self.assertFalse(servidor.cuotas_gemini()["ok"])


USO_CODEX = {
    "plan_type": "plus",
    "rate_limit": {
        "limit_reached": True,
        "primary_window": {"used_percent": 100, "limit_window_seconds": 18000, "reset_at": 1795918697},
        "secondary_window": {"used_percent": 16, "limit_window_seconds": 604800, "reset_at": 1796447658},
    },
}


class CuotasCodex(unittest.TestCase):
    def correr(self, auth, respuesta=None, error=None):
        import json, tempfile
        import servidor
        with tempfile.TemporaryDirectory() as tmp:
            casa = Path(tmp)
            if auth is not None:
                (casa / ".codex").mkdir()
                (casa / ".codex" / "auth.json").write_text(json.dumps(auth), encoding="utf-8")
            abrir = mock.MagicMock()
            if error:
                abrir.side_effect = error
            else:
                cm = abrir.return_value.__enter__.return_value
                cm.read.return_value = json.dumps(respuesta).encode()
            with mock.patch.object(servidor, "HOME", casa), \
                 mock.patch.object(servidor.urllib.request, "urlopen", abrir):
                return servidor.cuotas_codex(), abrir

    def test_lee_ventanas_de_5h_y_semanal_como_porcentaje_usado(self):
        auth = {"tokens": {"access_token": "tok-secreto", "account_id": "cuenta-1"}}
        d, abrir = self.correr(auth, USO_CODEX)
        self.assertTrue(d["ok"])
        self.assertEqual(d["plan"], "plus")
        self.assertTrue(d["agotado"])
        nombres = [l["nombre"] for l in d["limites"]]
        self.assertEqual(nombres, ["Sesión actual (5 h)", "Semanal"])
        self.assertEqual(d["limites"][0]["usado"], 100.0)
        self.assertEqual(d["limites"][1]["reinicia"], 1796447658.0)
        pet = abrir.call_args.args[0]
        self.assertEqual(pet.get_header("Authorization"), "Bearer tok-secreto")
        self.assertEqual(pet.get_header("Chatgpt-account-id"), "cuenta-1")
        self.assertEqual(abrir.call_args.kwargs["timeout"], 15)

    def test_sin_sesion_no_llama_a_la_red(self):
        d, abrir = self.correr(None)
        self.assertFalse(d["ok"])
        abrir.assert_not_called()

    def test_con_clave_api_en_vez_de_cuenta_explica_que_no_hay_limites(self):
        d, abrir = self.correr({"auth_mode": "apikey", "OPENAI_API_KEY": "sk-x", "tokens": None})
        self.assertFalse(d["ok"])
        abrir.assert_not_called()

    def test_error_de_red_no_filtra_el_token(self):
        auth = {"tokens": {"access_token": "tok-secreto", "account_id": "c"}}
        d, _ = self.correr(auth, error=OSError("tok-secreto rechazado"))
        self.assertFalse(d["ok"])
        self.assertNotIn("tok-secreto", d["error"])

    def test_respuesta_rara_no_rompe(self):
        auth = {"tokens": {"access_token": "t", "account_id": "c"}}
        d, _ = self.correr(auth, {"rate_limit": {"primary_window": {"used_percent": "x"}}})
        self.assertFalse(d["ok"])


class UsoClaudeSesion(unittest.TestCase):
    def test_rate_limit_event_guarda_cinco_h_con_uso_sin_romper_siete_d(self):
        import json
        import servidor

        eventos = [
            {
                "type": "rate_limit_event",
                "rate_limit_info": {
                    "rateLimitType": "five_hour",
                    "utilization": 0.24,
                    "resetsAt": 1800000000,
                    "status": "allowed",
                    "unifiedWindows": {
                        "five_hour": {"utilization": 0.28, "resetsAt": 1800000100, "status": "allowed"},
                        "seven_day": {"utilization": 0.61, "resetsAt": 1800500000},
                    },
                },
            }
        ]
        prev = {k: dict(v) if isinstance(v, dict) else v for k, v in servidor.USO["claude"].items()}

        def correr_falso(cmd, prompt, enviar, interpretar, **kwargs):
            for ev in eventos:
                interpretar(json.dumps(ev))
            return None

        try:
            with mock.patch.object(servidor, "guardar_uso"), \
                 mock.patch.object(servidor, "correr", side_effect=correr_falso):
                enviados = []
                servidor.responder_claude({}, enviados.append, [{"autor": "Tú", "texto": "hola"}], {"detenido": False})
            self.assertEqual(servidor.USO["claude"]["cinco_h"], {
                "uso": 0.28, "reinicia": 1800000100, "estado": "allowed",
            })
            self.assertEqual(servidor.USO["claude"]["siete_d"], {
                "uso": 0.61, "reinicia": 1800500000,
            })
            self.assertTrue(any(e.get("t") == "uso" and e["uso"]["cinco_h"]["uso"] == 0.28 for e in enviados))
        finally:
            servidor.USO["claude"].clear()
            servidor.USO["claude"].update(prev)


if __name__ == "__main__":
    unittest.main()
