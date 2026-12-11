"""Control de gasto y turnos (control_gasto.py): cupo de llamadas de pago, Detener en menos de 2 s,
aviso de IA sin señales y las rutas /costo /contexto /tareas /doctor /cupo."""
import json
import sys
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import servidor  # noqa: E402
import control_gasto  # noqa: E402
from test_servidor import Base, TMP, programa_falso_py  # noqa: E402


class CupoUnidad(unittest.TestCase):
    def setUp(self):
        self.ruta = TMP / "cupo-unidad.json"
        self.ruta.unlink(missing_ok=True)
        self.cupo = control_gasto.Cupo(self.ruta)

    def test_sin_cupo_no_limita(self):
        for _ in range(5):
            self.assertTrue(self.cupo.reservar()[0])
        self.assertEqual(self.cupo.estado()["usadas"], 0)
        self.assertIsNone(self.cupo.estado()["restantes"])

    def test_agota_y_bloquea(self):
        self.cupo.ajustar(2)
        self.assertTrue(self.cupo.reservar()[0])
        self.assertTrue(self.cupo.reservar()[0])
        ok, est, _ = self.cupo.reservar()
        self.assertFalse(ok)
        self.assertEqual((est["usadas"], est["restantes"], est["agotado"]), (2, 0, True))

    def test_devolver_y_reiniciar(self):
        self.cupo.ajustar(1)
        _, _, ticket = self.cupo.reservar()
        self.cupo.devolver(ticket)
        self.assertEqual(self.cupo.estado()["usadas"], 0)
        self.cupo.reservar()
        self.assertEqual(self.cupo.ajustar(3, reiniciar=True)["usadas"], 0)

    def test_no_devuelve_una_reserva_de_antes_de_ajustar(self):
        _, _, sin_limite = self.cupo.reservar()          # sin cupo: no descontó nada
        self.cupo.ajustar(5)
        self.cupo.reservar()
        self.cupo.devolver(sin_limite)
        _, _, vieja = self.cupo.reservar()
        self.cupo.ajustar(5)                              # el usuario cambia el cupo mientras la IA arranca
        self.cupo.devolver(vieja)
        self.assertEqual(self.cupo.estado()["usadas"], 2)

    def test_concurrencia_un_cupo_una_llamada(self):
        self.cupo.ajustar(1)
        resultados = []
        hilos = [threading.Thread(target=lambda: resultados.append(self.cupo.reservar()[0])) for _ in range(16)]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join()
        self.assertEqual(resultados.count(True), 1)

    def test_valores_invalidos(self):
        for v in (-1, 1.5, "3", True, control_gasto.MAX_AUTORIZADAS + 1):
            with self.subTest(v=v), self.assertRaises(ValueError):
                self.cupo.ajustar(v)

    def test_archivo_danado_bloquea_en_vez_de_quitar_el_limite(self):
        for contenido in ("{no es json", "[1, 2]", '{"usadas": 0}', '{"autorizadas": "9", "usadas": 0}'):
            with self.subTest(contenido=contenido):
                self.ruta.write_text(contenido, encoding="utf-8")
                est = self.cupo.estado()
                self.assertTrue(est["agotado"] and est.get("danado"))
                self.assertFalse(self.cupo.reservar()[0])
        self.assertNotIn("danado", self.cupo.ajustar(4))      # fijar el cupo lo repara
        self.assertTrue(self.cupo.reservar()[0])


class VigiaUnidad(unittest.TestCase):
    def test_avisa_repite_y_se_limpia(self):
        avisos = []
        v = control_gasto.VigiaSilencio(avisos.append, primer=0.3, repetir=0.4, paso=0.05).empezar()
        try:
            time.sleep(0.45)
            self.assertEqual(len(avisos), 1)
            time.sleep(0.45)
            self.assertEqual(len(avisos), 2)
            v.actividad()
            time.sleep(0.15)
            self.assertEqual(avisos[-1], 0)
        finally:
            v.parar()

    def test_stderr_cuenta_como_actividad(self):
        avisos, tam = [], [0]

        def crecer():
            tam[0] += 1
            return tam[0]
        v = control_gasto.VigiaSilencio(avisos.append, otra_actividad=crecer, primer=0.2, paso=0.05).empezar()
        time.sleep(0.5)
        v.parar()
        self.assertEqual(avisos, [])


class ContextoUnidad(unittest.TestCase):
    def test_cuenta_y_omitidos(self):
        msgs = [{"autor": "Tú", "texto": "x" * 100} for _ in range(10)]
        r = control_gasto.contexto(msgs, 1000)
        self.assertEqual(r["mensajes"], 10)
        self.assertLessEqual(r["caracteres_enviados"], 1000)
        self.assertGreater(r["omitidos"], 0)
        self.assertEqual(r["porcentaje"], 100)
        self.assertEqual(control_gasto.contexto([], 1000)["porcentaje"], 0)


class Integracion(Base):
    def setUp(self):
        super().setUp()
        self.marca = TMP / "gasto-lanzada.txt"
        self.marca.unlink(missing_ok=True)
        (servidor.ESTADO / "cupo.json").unlink(missing_ok=True)
        servidor._CUPOS.clear()

    def post(self, h, ruta, cuerpo):
        estado, contenido, _ = self.pedir("POST", ruta, cuerpo, h)
        return estado, json.loads(contenido or b"{}")

    def get(self, h, ruta):
        estado, contenido, _ = self.pedir("GET", ruta, None, h)
        return estado, json.loads(contenido or b"{}")

    def agregar(self, h, codigo, plan="pago"):
        prog = programa_falso_py("ia-gasto", codigo)
        estado, r = self.post(h, "/ias/agregar", {"nombre": "Gasto", "comando": f"{prog} {{prompt}}",
                                                  "entrada": "argumento", "plan": plan})
        self.assertEqual(estado, 200, r)
        self.addCleanup(lambda: self.post(h, "/ias/quitar", {"id": "p-gasto"}))
        return "p-gasto"

    def conv(self):
        id_ = str(int(time.time() * 1000))[:13]
        with servidor.candado:
            servidor.conversaciones[id_] = {"id": id_, "creada": time.time(),
                                            "mensajes": [{"autor": "Tú", "texto": "hola"}]}
        return servidor.conversaciones[id_]

    def test_cupo_agotado_la_llamada_nunca_se_lanza(self):
        h = self.propias()
        ia = self.agregar(h, f"""
            from pathlib import Path
            Path({str(self.marca)!r}).write_text("x")
            print("hola", flush=True)
            """)
        self.assertEqual(self.post(h, "/cupo", {"autorizadas": 1, "reiniciar": True})[0], 200)
        eventos = []
        r = servidor.correr_turno(self.conv(), ia, eventos.append)
        self.assertTrue(self.marca.exists())
        self.assertNotIn("cupo", r["texto"])
        self.marca.unlink()
        eventos.clear()
        r = servidor.correr_turno(self.conv(), ia, eventos.append)
        self.assertFalse(self.marca.exists(), "con el cupo agotado no debe arrancar el programa")
        self.assertIn("cupo de llamadas de pago está agotado", r["texto"])
        self.assertTrue(any(e.get("t") == "cupo_agotado" for e in eventos))
        est = self.get(h, "/costo")[1]["cupo"]
        self.assertEqual((est["usadas"], est["autorizadas"], est["agotado"]), (1, 1, True))

    def test_ia_gratuita_no_gasta_cupo(self):
        h = self.propias()
        ia = self.agregar(h, 'print("hola", flush=True)', plan="gratuita")
        self.post(h, "/cupo", {"autorizadas": 0, "reiniciar": True})
        r = servidor.correr_turno(self.conv(), ia, lambda e: None)
        self.assertIn("hola", r["texto"])
        self.assertEqual(self.get(h, "/costo")[1]["cupo"]["usadas"], 0)

    def test_programa_que_no_arranca_devuelve_el_cupo(self):
        h = self.propias()
        ia = self.agregar(h, 'print("hola", flush=True)')
        self.post(h, "/cupo", {"autorizadas": 5, "reiniciar": True})
        orig = servidor.subprocess.Popen

        def falla(*a, **k):
            raise OSError("no existe")
        servidor.subprocess.Popen = falla
        try:
            servidor.correr_turno(self.conv(), ia, lambda e: None)
        finally:
            servidor.subprocess.Popen = orig
        self.assertEqual(self.get(h, "/costo")[1]["cupo"]["usadas"], 0)

    def test_detener_corta_en_menos_de_2_segundos_aunque_ignore_sigterm(self):
        h = self.propias()
        ia = self.agregar(h, """
            import signal, time
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
            print("empiezo", flush=True)
            time.sleep(60)
            """, plan="gratuita")
        conv = self.conv()
        hecho = {}
        hilo = threading.Thread(target=lambda: hecho.update(r=servidor.correr_turno(conv, ia, lambda e: None)))
        hilo.start()
        limite = time.monotonic() + 10
        while time.monotonic() < limite:
            m = servidor.en_marcha.get(conv["id"])
            if m and m.get("proc") and m.get("lineas_salida"):
                break
            time.sleep(0.05)
        t0 = time.monotonic()
        self.assertTrue(servidor.parar(conv["id"]))
        hilo.join(5)
        self.assertLess(time.monotonic() - t0, 2.0)
        self.assertTrue(hecho["r"]["detenido"])

    def test_detener_mata_tambien_al_nieto_que_ignora_sigterm(self):
        """El líder muere con SIGTERM, pero su hijo lo ignora y mantiene abierto stdout: hace falta SIGKILL al grupo."""
        h = self.propias()
        ia = self.agregar(h, """
            import subprocess, sys, time
            subprocess.Popen([sys.executable, "-c",
                              "import signal,time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(60)"])
            print("empiezo", flush=True)
            time.sleep(60)
            """, plan="gratuita")
        conv = self.conv()
        hecho = {}
        hilo = threading.Thread(target=lambda: hecho.update(r=servidor.correr_turno(conv, ia, lambda e: None)))
        hilo.start()
        limite = time.monotonic() + 10
        while time.monotonic() < limite:
            m = servidor.en_marcha.get(conv["id"])
            if m and m.get("proc") and m.get("lineas_salida"):
                break
            time.sleep(0.05)
        time.sleep(0.3)      # que el nieto haya instalado su manejador
        t0 = time.monotonic()
        servidor.parar(conv["id"])
        hilo.join(5)
        self.assertFalse(hilo.is_alive(), "⏹ se quedó colgado esperando al nieto")
        self.assertLess(time.monotonic() - t0, 2.0)

    def test_aviso_de_silencio_y_tareas(self):
        h = self.propias()
        ia = self.agregar(h, """
            import time
            print("empiezo", flush=True)
            time.sleep(1.2)
            print("sigo", flush=True)
            """, plan="gratuita")
        orig = control_gasto.PRIMER_AVISO_S, control_gasto.VigiaSilencio.__init__.__defaults__
        d = list(control_gasto.VigiaSilencio.__init__.__defaults__)
        d[1], d[3] = 0.5, 0.1          # primer aviso a 0,5 s, comprobando cada 0,1 s
        control_gasto.VigiaSilencio.__init__.__defaults__ = tuple(d)
        conv = self.conv()
        eventos, tareas = [], []
        try:
            hilo = threading.Thread(target=lambda: servidor.correr_turno(conv, ia, eventos.append))
            hilo.start()
            time.sleep(0.8)
            tareas = self.get(h, "/tareas")[1]["tareas"]
            hilo.join(10)
        finally:
            control_gasto.VigiaSilencio.__init__.__defaults__ = orig[1]
        silencios = [e["segundos"] for e in eventos if e.get("t") == "silencio"]
        self.assertTrue(silencios and silencios[0] > 0, eventos)
        self.assertEqual(silencios[-1], 0)
        mia = [t for t in tareas if t["conv"] == conv["id"]]
        self.assertEqual(mia[0]["ia"], ia)
        self.assertTrue(mia[0]["lanzada"])

    def test_rutas_costo_contexto_doctor_y_cupo(self):
        h = self.propias()
        conv = self.conv()
        servidor.guardar(conv)
        estado, r = self.get(h, f"/contexto?conv={conv['id']}")
        self.assertEqual(estado, 200, r)
        self.assertEqual(r["mensajes"], 1)
        self.assertEqual(self.get(h, "/contexto?conv=../../etc")[0], 404)
        estado, r = self.get(h, "/doctor")
        self.assertEqual(estado, 200)
        self.assertIn(r["listo"], (True, False))
        self.assertTrue(all(c["estado"] in ("ok", "aviso", "falla") for c in r["comprobaciones"]))
        self.assertEqual(self.post(h, "/cupo", {"autorizadas": -3})[0], 400)
        self.post(h, "/cupo", {"autorizadas": 2})
        self.assertEqual(self.post(h, "/cupo", {"reiniciar": True})[0], 400)    # sin el campo no se quita el límite
        self.assertEqual(self.get(h, "/costo")[1]["cupo"]["autorizadas"], 2)
        self.assertEqual(self.post(h, "/cupo", {"autorizadas": None})[1]["autorizadas"], None)
        self.assertEqual(self.pedir("GET", "/costo", sesion=False)[0], 403)
        self.assertEqual(self.pedir("POST", "/cupo", {"autorizadas": 99})[0], 403)


if __name__ == "__main__":
    unittest.main()
