"""Colmena: los constructores independientes trabajan a la vez, con tope, y el plan respeta sus dependencias."""
import json
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import os
os.environ.setdefault("CHAT_IAS_SIN_AISLAMIENTO", "1")
import servidor  # noqa: E402
from test_servidor import Base, TMP, programa_falso_py  # noqa: E402

IAS = ["deepseek", "claude", "gemini", "codex"]


def plan(*deps):
    return json.dumps([{"tarea": f"Paso {n}", "depende_de": d} for n, d in enumerate(deps, 1)])


class Escenario:
    """correr_turno falso: el planificador devuelve el plan; los constructores ejecutan `trabajo(ia)`."""
    def __init__(self, texto_plan, trabajo=None):
        self.texto_plan, self.trabajo = texto_plan, trabajo or (lambda ia: None)
        self.activos = self.maximo = 0
        self.orden = []
        self.sub = {}
        self.cerrojo = threading.Lock()

    def __call__(self, conv, ia, emitir, **kw):
        if kw.get("rol") == "planificador":
            emitir({"t": "fin", "segundos": 0})
            return {"texto": self.texto_plan, "error": False, "detenido": False}
        with self.cerrojo:
            self.activos += 1
            self.maximo = max(self.maximo, self.activos)
            self.orden.append(("ini", ia))
            self.sub[ia] = kw.get("sub")
        try:
            error = self.trabajo(ia)
        finally:
            with self.cerrojo:
                self.activos -= 1
                self.orden.append(("fin", ia))
        emitir({"t": "texto", "v": f"hecho {ia}"})
        emitir({"t": "fin", "segundos": 1, "modelo": "m"})
        return {"texto": f"hecho {ia}", "error": bool(error), "detenido": False}


def correr(esc, ias=IAS, auditor=False, tope=None):
    r = servidor.Ronda("prueba", ias, "colmena", auditor)
    ctx = [patch.object(servidor, "correr_turno", side_effect=esc)]
    if tope:
        ctx.append(patch.object(servidor, "hilos_colmena", threading.BoundedSemaphore(tope)))
    for c in ctx:
        c.start()
    try:
        servidor.ejecutar_ronda(r, {"id": "prueba"})
    finally:
        for c in ctx:
            c.stop()
    return r


class Paralelo(unittest.TestCase):
    def test_dos_constructores_solo_terminan_si_corren_a_la_vez(self):
        barrera = threading.Barrier(2, timeout=5)   # en serie, el primero espera en vano y rompe la barrera
        esc = Escenario(plan([], []), lambda ia: barrera.wait() and None)
        r = correr(esc, IAS[:3])
        self.assertEqual([n["estado"] for n in r.grafo()["nodos"]], ["ok", "ok", "ok"])
        self.assertEqual(r.motivo, "fin")
        self.assertEqual(esc.maximo, 2)
        self.assertEqual(set(esc.sub.values()), {"c1", "c2"})   # cada uno con su propia clave de turno

    def test_grupos_en_el_grafo_y_dependencias_respetadas(self):
        esc = Escenario(plan([], [], [1, 2]), lambda ia: time.sleep(0.1))
        r = correr(esc)
        nodos = r.grafo()["nodos"]
        self.assertEqual([n.get("grupo") for n in nodos], [None, 1, 1, 2])
        self.assertEqual(esc.orden.index(("ini", "codex")) > max(esc.orden.index(("fin", "claude")),
                                                                  esc.orden.index(("fin", "gemini"))), True)
        self.assertEqual(esc.maximo, 2)

    def test_tope_de_hilos_en_todo_el_servidor(self):
        esc = Escenario(plan([], [], []), lambda ia: time.sleep(0.15))
        correr(esc, tope=2)
        self.assertEqual(esc.maximo, 2)

    def test_un_fallo_omite_dependientes_pero_no_a_los_hermanos(self):
        esc = Escenario(plan([], [], [1]), lambda ia: ia == "claude")
        r = correr(esc)
        self.assertEqual([n["estado"] for n in r.grafo()["nodos"]], ["ok", "error", "ok", "omitido"])
        self.assertEqual(r.motivo, "error")

    def test_el_auditor_corre_despues_de_todos(self):
        esc = Escenario(plan([], []))
        r = correr(esc, ["deepseek", "claude", "gemini", "codex"], auditor=True)
        self.assertEqual(r.roles, ["planificador", "constructor", "constructor", "auditor"])
        iniciales = [i for i in esc.orden if i[0] == "ini"]
        self.assertEqual(iniciales[-1], ("ini", "codex"))
        self.assertEqual([n["grupo"] for n in r.grafo()["nodos"][1:3]], [1, 1])

    def test_los_eventos_de_cada_constructor_entran_juntos(self):
        esc = Escenario(plan([], []), lambda ia: time.sleep(0.05))
        r = correr(esc, IAS[:3])
        tipos = [e["t"] for e in r.eventos if e["t"] in ("turno", "fin")]
        self.assertEqual(tipos[2:], ["turno", "fin", "turno", "fin"])   # cada bloque completo, sin intercalar

    def test_parar_a_mitad_marca_detenidos_y_termina(self):
        liberar = threading.Event()
        esc = Escenario(plan([], []), lambda ia: liberar.wait(5))
        r = servidor.Ronda("prueba", IAS[:3], "colmena")
        with patch.object(servidor, "correr_turno", side_effect=esc):
            hilo = threading.Thread(target=servidor.ejecutar_ronda, args=(r, {"id": "prueba"}))
            hilo.start()
            for _ in range(100):
                if esc.activos == 2:
                    break
                time.sleep(0.02)
            self.assertEqual([n["estado"] for n in r.grafo()["nodos"]][1:], ["curso", "curso"])
            r.parar = True
            liberar.set()
            hilo.join(5)
        self.assertTrue(r.terminada)
        self.assertEqual(r.motivo, "parada")


class Validacion(Base):
    def pedir_ronda(self, ias, auditor=False):
        h = self.propias()
        conv = self.nueva(h, "Reparte el trabajo")
        estado, cuerpo, _ = self.pedir("POST", "/ronda", {"conv": conv, "ias": ias, "modo": "colmena",
                                                          "auditor": auditor}, h)
        return estado, json.loads(cuerpo)

    def test_codigos_de_error_estables(self):
        casos = [(["claude", "gemini"], False, "colmena_pocos_constructores"),
                 (["claude", "gemini", "codex"], True, "colmena_pocos_constructores"),
                 (["claude", "gemini", "codex", "claude"], False, None),
                 (["claude", "gemini", "codex", "deepseek", "aistudio"], False, "colmena_demasiados_constructores"),
                 (["claude", "gemini", "codex", "deepseek"], True, "colmena_auditor_invalido")]
        for ias, auditor, codigo in casos:
            with self.subTest(ias=ias, auditor=auditor):
                estado, cuerpo = self.pedir_ronda(ias, auditor)
                self.assertEqual(estado, 400)
                self.assertEqual(cuerpo.get("codigo"), codigo)

    def test_ronda_valida_arranca_y_grafo_lleva_roles(self):
        with patch.object(servidor, "correr_turno", side_effect=Escenario(plan([], []))):
            estado, cuerpo = self.pedir_ronda(["claude", "gemini", "codex"])
            self.assertEqual(estado, 200, cuerpo)
            conv = cuerpo["conv"]
            for _ in range(100):
                if servidor.ronda_de(conv).terminada:
                    break
                time.sleep(0.05)
        self.assertEqual([n["rol"] for n in servidor.ronda_de(conv).grafo()["nodos"]],
                         ["planificador", "constructor", "constructor"])


class NucleoReal(Base):
    def setUp(self):
        super().setUp()
        # Se prueba el solape real de dos turnos, no la cola de recursos: con el perfil «normal» un equipo de
        # 4 núcleos o menos admite 1 IA a la vez y los dos turnos se ponen en fila.
        servidor.guardar_config({**servidor.leer_config(), "recursos": "sin_limites"})

    def test_dos_turnos_reales_de_la_misma_conversacion_se_solapan_y_parar_corta_ambos(self):
        servidor.CLAUDE = programa_falso_py("claude-lento", """
            import sys, time
            sys.stdin.read()
            time.sleep(1.2)
            print('{"type":"result","result":"hecho"}', flush=True)
            """)
        h = self.propias()
        conv = servidor.leer_conversacion(self.nueva(h, "Trabajo"))
        res = {}

        def uno(sub):
            res[sub] = servidor.correr_turno(conv, "claude", lambda e: None, rol="constructor", tarea="x", sub=sub)
        inicio = time.monotonic()
        hilos = [threading.Thread(target=uno, args=(s,)) for s in ("c1", "c2")]
        for t in hilos:
            t.start()
        for t in hilos:
            t.join(10)
        self.assertLess(time.monotonic() - inicio, 2.2)   # en serie serían ≥ 2.4 s
        self.assertEqual([res[s]["texto"] for s in ("c1", "c2")], ["hecho", "hecho"])
        # ⏹ corta los dos a la vez
        hilos = [threading.Thread(target=uno, args=(s,)) for s in ("c3", "c4")]
        for t in hilos:
            t.start()
        for _ in range(100):
            if len(servidor.en_marcha) == 2 and all(m["proc"] for m in servidor.en_marcha.values()):
                break
            time.sleep(0.05)
        self.assertEqual(servidor.respondiendo(), [conv["id"]])
        self.assertTrue(servidor.parar(conv["id"]))
        for t in hilos:
            t.join(10)
        self.assertTrue(res["c3"]["detenido"] and res["c4"]["detenido"])


if __name__ == "__main__":
    unittest.main()
