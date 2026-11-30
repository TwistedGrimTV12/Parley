"""Pruebas de recursos.py: perfiles, cola de procesos (FIFO, cancelable, límite en caliente),
lectura de RAM libre, prioridad (nice/ionice) y variables de hilos."""

import os
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import recursos  # noqa: E402
os.environ.setdefault("CHAT_IAS_SIN_AISLAMIENTO", "1")   # las IAs falsas viven en /tmp, que bwrap oculta; el aislamiento real se prueba en test_aislamiento
import servidor  # noqa: E402
from test_servidor import Base  # noqa: E402


class TestPerfiles(unittest.TestCase):
    def test_perfil_desconocido_cae_en_normal(self):
        self.assertEqual(recursos.perfil("cualquiera")["nombre"], "normal")
        self.assertEqual(recursos.perfil(None)["nombre"], "normal")

    def test_ligero_es_mas_estricto_que_normal(self):
        lig, nor = recursos.perfil("ligero"), recursos.perfil("normal")
        self.assertLessEqual(lig["procesos"], nor["procesos"])
        self.assertGreaterEqual(lig["ram_min_mb"], nor["ram_min_mb"])
        self.assertGreaterEqual(lig["nice"], nor["nice"])
        self.assertLessEqual(lig["hilos"], nor["hilos"])

    def test_normal_respeta_el_tope_de_procesos_segun_los_nucleos(self):
        with mock.patch.object(recursos.os, "cpu_count", return_value=24):
            self.assertEqual(recursos.perfil("normal")["procesos"], 3)
        with mock.patch.object(recursos.os, "cpu_count", return_value=2):
            self.assertEqual(recursos.perfil("normal")["procesos"], 1)
        with mock.patch.object(recursos.os, "cpu_count", return_value=None):
            self.assertEqual(recursos.perfil("normal")["procesos"], 1)

    def test_sin_limites_no_limita_nada(self):
        p = recursos.perfil("sin_limites")
        self.assertEqual((p["procesos"], p["ram_min_mb"], p["nice"], p["hilos"]), (0, 0, 0, 0))
        self.assertEqual(recursos.prefijo_prioridad("sin_limites"), [])
        self.assertEqual(recursos.entorno_hilos("sin_limites"), {})
        self.assertEqual(recursos.pauta_para_ia("sin_limites", 99999), "")


class TestMemoria(unittest.TestCase):
    def test_lee_memoria_disponible_de_proc_meminfo(self):
        texto = "MemTotal:       30000000 kB\nMemFree: 100 kB\nMemAvailable:   2097152 kB\n"
        with mock.patch.object(recursos, "_es_windows", return_value=False), \
             mock.patch.object(recursos, "_leer_meminfo", return_value=texto):
            self.assertEqual(recursos.memoria_disponible_mb(), 2048)

    def test_sin_meminfo_devuelve_none(self):
        with mock.patch.object(recursos, "_es_windows", return_value=False):
            with mock.patch.object(recursos, "_leer_meminfo", side_effect=OSError):
                self.assertIsNone(recursos.memoria_disponible_mb())
            with mock.patch.object(recursos, "_leer_meminfo", return_value="basura"):
                self.assertIsNone(recursos.memoria_disponible_mb())


class TestPrioridad(unittest.TestCase):
    def test_prefijo_usa_nice_e_ionice_si_existen(self):
        with mock.patch.object(recursos, "_es_windows", return_value=False), \
             mock.patch.object(recursos.shutil, "which", side_effect=lambda n: f"/usr/bin/{n}"):
            pre = recursos.prefijo_prioridad("ligero")
        self.assertTrue(any(p.endswith("/nice") for p in pre))
        self.assertIn("-n", pre)
        self.assertTrue(any(p.endswith("/ionice") for p in pre))

    def test_prefijo_omite_lo_que_no_existe(self):
        with mock.patch.object(recursos, "_es_windows", return_value=False):
            with mock.patch.object(recursos.shutil, "which", return_value=None):
                self.assertEqual(recursos.prefijo_prioridad("ligero"), [])
            with mock.patch.object(recursos.shutil, "which", side_effect=lambda n: "/x/nice" if n == "nice" else None):
                pre = recursos.prefijo_prioridad("normal")
        self.assertEqual(pre[0], "/x/nice")
        self.assertNotIn("ionice", " ".join(pre))

    def test_entorno_hilos_fija_las_librerias_numericas(self):
        env = recursos.entorno_hilos("ligero")
        for clave in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
            self.assertEqual(env[clave], str(recursos.perfil("ligero")["hilos"]))


class TestPauta(unittest.TestCase):
    def test_pauta_menciona_lo_importante(self):
        t = recursos.pauta_para_ia("ligero", 20000)
        for palabra in ("secuencial", "ffmpeg", "GPU", "subagentes"):
            self.assertIn(palabra, t)

    def test_pauta_se_endurece_con_poca_ram(self):
        self.assertIn("POCA MEMORIA", recursos.pauta_para_ia("normal", 500))
        self.assertNotIn("POCA MEMORIA", recursos.pauta_para_ia("normal", 20000))


class TestCola(unittest.TestCase):
    def test_respeta_el_limite_y_el_orden_fifo(self):
        cola = recursos.Cola()
        orden, dentro, maximo = [], [0], [0]
        candado = threading.Lock()

        def trabajo(n):
            with cola.plaza(lambda: 2, lambda: False, lambda *a: None, ram_min=lambda: 0) as ok:
                self.assertTrue(ok)
                with candado:
                    dentro[0] += 1
                    maximo[0] = max(maximo[0], dentro[0])
                    orden.append(n)
                time.sleep(0.15)
                with candado:
                    dentro[0] -= 1

        hilos = []
        for n in range(5):
            h = threading.Thread(target=trabajo, args=(n,))
            h.start()
            hilos.append(h)
            time.sleep(0.03)     # llegada escalonada para fijar el orden
        for h in hilos:
            h.join(5)
        self.assertEqual(maximo[0], 2)
        self.assertEqual(orden, [0, 1, 2, 3, 4])
        self.assertEqual(cola.estado(), {"activos": 0, "esperando": 0})

    def test_avisa_de_su_posicion_mientras_espera(self):
        cola = recursos.Cola()
        avisos = []
        suelta = threading.Event()

        def primero():
            with cola.plaza(lambda: 1, lambda: False, lambda *a: None, ram_min=lambda: 0):
                suelta.wait(5)

        h = threading.Thread(target=primero)
        h.start()
        time.sleep(0.1)
        hilo2 = threading.Thread(target=lambda: cola.plaza(
            lambda: 1, lambda: False, lambda *a: avisos.append(a), ram_min=lambda: 0).__enter__())
        # el segundo debe quedarse esperando: lo liberamos tras comprobar el aviso
        hilo2.start()
        time.sleep(0.5)
        self.assertTrue(avisos, "no avisó de que estaba en cola")
        self.assertEqual(avisos[0][0], "procesos")
        self.assertEqual(avisos[0][1], 1)       # posición 1 = el siguiente
        suelta.set()
        h.join(5)
        hilo2.join(5)

    def test_cancelar_mientras_espera_devuelve_false_sin_ocupar_plaza(self):
        cola = recursos.Cola()
        cancelar = threading.Event()
        suelta = threading.Event()
        resultado = []

        def primero():
            with cola.plaza(lambda: 1, lambda: False, lambda *a: None, ram_min=lambda: 0):
                suelta.wait(5)

        def segundo():
            with cola.plaza(lambda: 1, cancelar.is_set, lambda *a: None, ram_min=lambda: 0) as ok:
                resultado.append(ok)

        h1 = threading.Thread(target=primero)
        h1.start()
        time.sleep(0.1)
        h2 = threading.Thread(target=segundo)
        h2.start()
        time.sleep(0.2)
        cancelar.set()
        h2.join(3)
        self.assertEqual(resultado, [False])
        self.assertEqual(cola.estado()["esperando"], 0)
        suelta.set()
        h1.join(5)
        self.assertEqual(cola.estado()["activos"], 0)

    def test_limite_cero_es_ilimitado(self):
        cola = recursos.Cola()
        dentro = []

        def trabajo():
            with cola.plaza(lambda: 0, lambda: False, lambda *a: None, ram_min=lambda: 0) as ok:
                dentro.append(ok)
                time.sleep(0.2)

        hilos = [threading.Thread(target=trabajo) for _ in range(6)]
        t0 = time.monotonic()
        for h in hilos:
            h.start()
        for h in hilos:
            h.join(3)
        self.assertEqual(dentro, [True] * 6)
        self.assertLess(time.monotonic() - t0, 0.9)    # en paralelo, no uno tras otro

    def test_espera_a_que_haya_memoria_y_luego_sigue(self):
        cola = recursos.Cola()
        lecturas = iter([300, 300, 5000, 5000])
        avisos = []
        with mock.patch.object(recursos, "memoria_disponible_mb", side_effect=lambda: next(lecturas)):
            with cola.plaza(lambda: 2, lambda: False, lambda *a: avisos.append(a),
                            ram_min=lambda: 1024, sondeo=0.01) as ok:
                self.assertTrue(ok)
        self.assertTrue(any(a[0] == "memoria" for a in avisos))

    def test_con_poca_memoria_no_espera_para_siempre(self):
        cola = recursos.Cola()
        with mock.patch.object(recursos, "memoria_disponible_mb", return_value=100):
            t0 = time.monotonic()
            with cola.plaza(lambda: 2, lambda: False, lambda *a: None,
                            ram_min=lambda: 1024, sondeo=0.01, espera_max_ram=0.1) as ok:
                self.assertTrue(ok)
            self.assertLess(time.monotonic() - t0, 2)

    def test_memoria_desconocida_no_bloquea(self):
        cola = recursos.Cola()
        with mock.patch.object(recursos, "memoria_disponible_mb", return_value=None):
            with cola.plaza(lambda: 2, lambda: False, lambda *a: None, ram_min=lambda: 4096) as ok:
                self.assertTrue(ok)

    def test_la_plaza_se_libera_aunque_el_trabajo_falle(self):
        cola = recursos.Cola()
        with self.assertRaises(RuntimeError):
            with cola.plaza(lambda: 1, lambda: False, lambda *a: None, ram_min=lambda: 0):
                raise RuntimeError("boom")
        self.assertEqual(cola.estado()["activos"], 0)


class TestIntegracion(Base):
    """El perfil viaja por /config, entra en el prompt, baja la prioridad del proceso y pone en fila los turnos."""

    def _conv(self, texto="hola"):
        with servidor.candado:
            conv = servidor.nueva_conversacion()
            conv["mensajes"].append({"autor": "Tú", "texto": texto})
        return conv

    def _turno(self, conv, eventos, resultado, ia="gemini"):
        resultado.append(servidor.correr_turno(conv, ia, eventos.append))

    def test_config_acepta_solo_perfiles_validos(self):
        h = self.propias()
        self.assertEqual(self.pedir("POST", "/config", {"recursos": "turbo"}, h)[0], 400)
        self.assertEqual(servidor.leer_config()["recursos"], "normal")
        self.assertEqual(self.pedir("POST", "/config", {"recursos": "ligero"}, h)[0], 200)
        self.assertEqual(servidor.leer_config()["recursos"], "ligero")

    def test_el_prompt_lleva_la_pauta_segun_el_perfil(self):
        msgs = [{"autor": "Tú", "texto": "hola"}]
        normal = servidor.armar_prompt("Claude", {"recursos": "normal"}, msgs)
        libre = servidor.armar_prompt("Claude", {"recursos": "sin_limites"}, msgs)
        texto_solo = servidor.armar_prompt("OpenRouter free", {"recursos": "normal"}, msgs)
        self.assertIn("Cuida los recursos", normal)
        self.assertNotIn("Cuida los recursos", libre)
        self.assertNotIn("Cuida los recursos", texto_solo)    # sin herramientas: nada que limitar

    def test_el_proceso_arranca_con_prioridad_baja_y_sin_limites_no(self):
        if not recursos.prefijo_prioridad("ligero"):
            self.skipTest("este sistema no tiene nice")
        base = os.nice(0)
        leido = []
        servidor.guardar_config({"recursos": "ligero"})
        servidor.correr(["sh", "-c", "ps -o ni= -p $$"], None, lambda e: None, lambda l: leido.append(l.strip()))
        self.assertEqual(int(leido[0]), min(19, base + recursos.perfil("ligero")["nice"]))
        leido.clear()
        servidor.guardar_config({"recursos": "sin_limites"})
        servidor.correr(["sh", "-c", "ps -o ni= -p $$"], None, lambda e: None, lambda l: leido.append(l.strip()))
        self.assertEqual(int(leido[0]), base)

    def test_el_entorno_lleva_el_tope_de_hilos(self):
        self.assertEqual(servidor.entorno_ias({"recursos": "ligero"})["OMP_NUM_THREADS"], "2")
        if "OMP_NUM_THREADS" not in os.environ:
            self.assertNotIn("OMP_NUM_THREADS", servidor.entorno_ias({"recursos": "sin_limites"}))

    def test_con_perfil_ligero_el_segundo_turno_espera_y_no_cuenta_la_espera(self):
        servidor.guardar_config({"recursos": "ligero"})
        a, b = self._conv(), self._conv()
        ev_a, ev_b, res = [], [], []
        ha = threading.Thread(target=self._turno, args=(a, ev_a, res))
        hb = threading.Thread(target=self._turno, args=(b, ev_b, res))
        ha.start()
        time.sleep(0.4)
        hb.start()
        ha.join(15)
        hb.join(15)
        colas = [e for e in ev_b if e.get("t") == "cola"]
        self.assertTrue(colas and colas[0]["motivo"] == "procesos" and colas[0]["posicion"] == 1, ev_b)
        self.assertEqual(colas[-1]["motivo"], "fin")           # al empezar, la interfaz quita el aviso
        self.assertFalse([e for e in ev_a if e.get("t") == "cola"])
        fin = [e for e in ev_b if e.get("t") == "fin"][0]
        self.assertLess(fin["segundos"], 2.6)                  # ~1,5 s de agy; la espera (~1,1 s) no cuenta
        self.assertEqual(len(res), 2)

    def test_parar_mientras_espera_en_la_fila_no_lanza_el_proceso(self):
        servidor.guardar_config({"recursos": "ligero"})
        a, b = self._conv(), self._conv()
        ev_a, ev_b, res = [], [], []
        ha = threading.Thread(target=self._turno, args=(a, ev_a, res))
        hb = threading.Thread(target=self._turno, args=(b, ev_b, res))
        ha.start()
        time.sleep(0.4)
        hb.start()
        time.sleep(0.4)
        self.assertTrue(servidor.parar(b["id"]))
        hb.join(5)
        self.assertFalse(hb.is_alive())
        ha.join(15)
        fin = [e for e in ev_b if e.get("t") == "fin"][0]
        self.assertTrue(fin["detenido"])
        self.assertFalse([e for e in ev_b if e.get("t") == "texto"])

    def test_sin_limites_los_turnos_corren_en_paralelo(self):
        servidor.guardar_config({"recursos": "sin_limites"})
        a, b = self._conv(), self._conv()
        ev_a, ev_b, res = [], [], []
        t0 = time.monotonic()
        hilos = [threading.Thread(target=self._turno, args=(c, e, res)) for c, e in ((a, ev_a), (b, ev_b))]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join(15)
        self.assertLess(time.monotonic() - t0, 2.8)            # dos de 1,5 s en serie serían > 3 s
        self.assertFalse([e for e in ev_a + ev_b if e.get("t") == "cola"])


if __name__ == "__main__":
    unittest.main()
