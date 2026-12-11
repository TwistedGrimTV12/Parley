"""Modo Estudiante en el servidor: la IA corre en una conversación oculta y la ruta se valida y se guarda."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("CHAT_IAS_SIN_AISLAMIENTO", "1")
import servidor  # noqa: E402
from test_servidor import Base  # noqa: E402

TEMARIO = json.dumps([{"titulo": "Intro", "resumen": "Qué es", "citas": [{"archivo": "curso/a.md", "desde": 1, "hasta": 2}]}])


class EstudioServidor(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        tmp = Path(self._tmp.name)
        self.trabajo = tmp / "trabajo"
        (self.trabajo / "curso").mkdir(parents=True)
        (self.trabajo / "curso" / "a.md").write_text("# Titulo\nlinea dos\nlinea tres\n", encoding="utf-8")
        (self.trabajo / "vacia").mkdir()
        self.convs, self.estudio = tmp / "convs", tmp / "estudio"
        self.parches = [
            patch.dict(os.environ, {"CHAT_IAS_CONVERSACIONES": str(self.convs), "CHAT_IAS_ESTUDIO": str(self.estudio)}),
            patch.object(servidor, "TRABAJO", self.trabajo),
            patch.object(servidor, "leer_config", return_value={"consentimiento_terceros": True}),
        ]
        for p in self.parches:
            p.start()
        self.visto = {}
        self.eventos = []

    def tearDown(self):
        for p in reversed(self.parches):
            p.stop()
        self._tmp.cleanup()

    def turno(self, texto, **resultado):
        def falso(conv, ia, salida, **kw):
            self.visto.update(rol=kw.get("rol"), oculta=conv.get("oculta"), id=conv["id"],
                              prompt=conv["mensajes"][0]["texto"])
            conv["mensajes"].append({"autor": "Claude", "texto": texto})
            servidor.guardar(conv)      # como el turno real: la conversación llega a disco
            return {"texto": texto, "error": False, "detenido": False, **resultado}
        return patch.object(servidor, "correr_turno", side_effect=falso)

    def crear(self, carpeta="curso"):
        return servidor.crear_ruta_estudio(carpeta, "claude", self.eventos.append)

    def test_crea_la_ruta_con_el_texto_copiado_y_sin_dejar_la_conversacion(self):
        with self.turno(TEMARIO):
            ruta = self.crear()
        self.assertEqual(ruta["lecciones"][0]["citas"][0]["texto"], "# Titulo\nlinea dos")
        self.assertEqual(self.visto["rol"], "consejero")          # solo lectura
        self.assertTrue(self.visto["oculta"])
        self.assertIn("curso/a.md", self.visto["prompt"])
        self.assertNotIn(self.visto["id"], servidor.conversaciones)
        self.assertFalse((self.convs / f"{self.visto['id']}.json").exists())
        self.assertEqual(servidor.listar_conversaciones(), [])
        self.assertEqual([e["t"] for e in self.eventos][:1], ["estudio"])
        self.assertEqual(self.eventos[0]["conv"], self.visto["id"])
        self.assertEqual(estudio_listado(self.estudio)[0]["id"], ruta["id"])

    def test_conversacion_oculta_no_sale_en_el_historial_mientras_corre(self):
        listas = []

        def falso(conv, ia, salida, **kw):
            conv["mensajes"].append({"autor": "Claude", "texto": TEMARIO})
            servidor.guardar(conv)
            listas.append(servidor.listar_conversaciones())
            return {"texto": TEMARIO, "error": False, "detenido": False}
        with patch.object(servidor, "correr_turno", side_effect=falso):
            self.crear()
        self.assertEqual(listas, [[]])

    def test_temario_invalido_se_rechaza_y_no_guarda_nada(self):
        malo = json.dumps([{"titulo": "X", "resumen": "y", "citas": [{"archivo": "curso/otro.md", "desde": 1, "hasta": 1}]}])
        with self.turno(malo):
            with self.assertRaises(servidor.ErrorPeticion) as c:
                self.crear()
        self.assertEqual(c.exception.codigo, 422)
        self.assertEqual(estudio_listado(self.estudio), [])
        self.assertNotIn(self.visto["id"], servidor.conversaciones)

    def test_error_de_la_ia_y_detenido(self):
        with self.turno("⚠️ Claude devolvió un error:\nboom", error=True):
            with self.assertRaises(servidor.ErrorPeticion) as c:
                self.crear()
        self.assertEqual(c.exception.codigo, 502)
        with self.turno("", detenido=True):
            with self.assertRaises(servidor.ErrorPeticion) as c:
                self.crear()
        self.assertEqual(c.exception.codigo, 409)
        self.assertEqual(servidor.conversaciones, {k: v for k, v in servidor.conversaciones.items() if not v.get("oculta")})

    def test_carpeta_no_valida_no_lanza_la_ia(self):
        with patch.object(servidor, "correr_turno") as turno:
            for malo in ("", "..", "../fuera", "/etc", ".oculta", "no-existe"):
                with self.assertRaises(servidor.ErrorPeticion, msg=malo):
                    self.crear(malo)
            with self.assertRaises(servidor.ErrorPeticion):     # carpeta sin archivos de estudio
                self.crear("vacia")
            with self.assertRaises(servidor.ErrorPeticion):
                servidor.crear_ruta_estudio("curso", "no-existe", lambda e: None)
        turno.assert_not_called()


def estudio_listado(carpeta):
    import estudio
    return estudio.listar_rutas(carpeta)


class RutasGuardadas(unittest.TestCase):
    def test_id_no_valido_no_sale_de_la_carpeta(self):
        import estudio
        with tempfile.TemporaryDirectory() as d:
            ruta = estudio.guardar_ruta(d, "curso", "claude", [{"n": 1}])
            self.assertEqual(estudio.leer_ruta(d, ruta["id"])["carpeta"], "curso")
            for malo in ("../x", "", None, "ZZZ", ruta["id"] + "0", 5):
                self.assertIsNone(estudio.leer_ruta(d, malo))
            self.assertEqual(oct(os.stat(Path(d) / f"{ruta['id']}.json").st_mode & 0o777), "0o600")


class EstudioHTTP(Base):
    def setUp(self):
        super().setUp()
        self._tmp = tempfile.TemporaryDirectory()
        p = patch.dict(os.environ, {"CHAT_IAS_ESTUDIO": self._tmp.name})
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(self._tmp.cleanup)
        (servidor.TRABAJO / "curso").mkdir(parents=True, exist_ok=True)
        (servidor.TRABAJO / "curso" / "a.md").write_text("# Titulo\nlinea dos\nlinea tres\n", encoding="utf-8")
        servidor.guardar_config({"consentimiento_terceros": True})

    def falso(self, texto):
        def f(conv, ia, salida, **kw):
            conv["mensajes"].append({"autor": "Claude", "texto": texto})
            salida({"t": "fin", "texto": texto})
            return {"texto": texto, "error": False, "detenido": False}
        return patch.object(servidor, "correr_turno", side_effect=f)

    def test_crear_listar_y_abrir(self):
        h = self.propias()
        with self.falso(TEMARIO):
            estado, cuerpo, _ = self.pedir("POST", "/estudio/crear", {"carpeta": "curso", "ia": "claude"}, h)
        self.assertEqual(estado, 200, cuerpo)
        eventos = [json.loads(l) for l in cuerpo.decode().splitlines()]
        self.assertEqual([e["t"] for e in eventos], ["estudio", "fin", "ruta"])
        id_ = eventos[-1]["ruta"]["id"]
        _, lista, _ = self.pedir("GET", "/estudio", cabeceras=h)
        self.assertEqual([r["id"] for r in json.loads(lista)["rutas"]], [id_])
        _, ficha, _ = self.pedir("GET", f"/estudio/ruta?id={id_}", cabeceras=h)
        self.assertEqual(json.loads(ficha)["lecciones"][0]["citas"][0]["texto"], "# Titulo\nlinea dos")
        self.assertEqual(self.pedir("GET", "/estudio/ruta?id=../x", cabeceras=h)[0], 404)
        _, convs, _ = self.pedir("GET", "/conversaciones", cabeceras=h)
        self.assertEqual(json.loads(convs)["conversaciones"], [])

    def test_temario_malo_llega_como_evento_de_error(self):
        with self.falso("no es json"):
            estado, cuerpo, _ = self.pedir("POST", "/estudio/crear", {"carpeta": "curso", "ia": "claude"}, self.propias())
        eventos = [json.loads(l) for l in cuerpo.decode().splitlines()]
        self.assertEqual(eventos[-1]["t"], "error")
        self.assertNotIn("ruta", [e["t"] for e in eventos])

    def test_peticiones_no_validas(self):
        h = self.propias()
        self.assertEqual(self.pedir("POST", "/estudio/crear", {"carpeta": "..", "ia": "claude"}, h)[0], 400)
        self.assertEqual(self.pedir("POST", "/estudio/crear", {"carpeta": 5}, h)[0], 400)
        self.assertEqual(self.pedir("POST", "/estudio/crear", {"carpeta": "curso", "ia": "claude"}, {})[0], 403)


if __name__ == "__main__":
    unittest.main()
