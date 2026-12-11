"""Delegación coordinada por Parley: el coordinador reparte, los ayudantes trabajan a la vez y él integra el resultado."""
import json
import sys
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import os
os.environ.setdefault("CHAT_IAS_SIN_AISLAMIENTO", "1")
import servidor  # noqa: E402
from test_servidor import Base  # noqa: E402

IAS = ["claude", "gemini", "codex"]


def plan(*deps):
    return json.dumps([{"tarea": f"Paso {n}", "depende_de": d} for n, d in enumerate(deps, 1)])


class Escenario:
    def __init__(self, texto_plan, trabajo=None):
        self.texto_plan, self.trabajo = texto_plan, trabajo or (lambda ia: None)
        self.llamadas = []     # (ia, rol, tarea)

    def __call__(self, conv, ia, emitir, **kw):
        rol = kw.get("rol")
        self.llamadas.append((ia, rol, kw.get("tarea")))
        if rol == "planificador":
            emitir({"t": "fin", "segundos": 0})
            return {"texto": self.texto_plan, "error": False, "detenido": False}
        if rol == "integrador":
            emitir({"t": "texto", "v": "resumen"})
            emitir({"t": "fin", "segundos": 0})
            return {"texto": "resumen", "error": False, "detenido": False}
        error = self.trabajo(ia)
        emitir({"t": "fin", "segundos": 1, "modelo": "m"})
        return {"texto": f"hecho {ia}", "error": bool(error), "detenido": False}


def correr(esc, ias=IAS):
    r = servidor.Ronda("prueba", ias, "delegado")
    with patch.object(servidor, "correr_turno", side_effect=esc):
        servidor.ejecutar_ronda(r, {"id": "prueba"})
    return r


class Delegacion(unittest.TestCase):
    def test_roles_y_coordinador_repetido_al_final(self):
        r = servidor.Ronda("p", IAS, "delegado")
        self.assertEqual(r.ias, ["claude", "gemini", "codex", "claude"])
        self.assertEqual(r.roles, ["planificador", "constructor", "constructor", "integrador"])
        self.assertEqual(r.equipo, ["Claude", "Gemini", "Codex"])
        self.assertEqual([n["nombre"] for n in r.nodos], ["Claude", "Gemini", "Codex", "Claude"])

    def test_flujo_completo_el_coordinador_integra_al_final(self):
        esc = Escenario(plan([], []))
        r = correr(esc)
        self.assertEqual([(i, rol) for i, rol, _ in esc.llamadas[:1] + esc.llamadas[-1:]],
                         [("claude", "planificador"), ("claude", "integrador")])
        self.assertEqual(r.motivo, "fin")
        self.assertEqual([n["estado"] for n in r.nodos], ["ok"] * 4)
        self.assertEqual([n.get("grupo") for n in r.nodos[1:3]], [1, 1])

    def test_un_solo_ayudante_vale(self):
        esc = Escenario(plan([]))
        r = correr(esc, ["claude", "gemini"])
        self.assertEqual(r.roles, ["planificador", "constructor", "integrador"])
        self.assertEqual(r.motivo, "fin")

    def test_dos_ayudantes_corren_a_la_vez(self):
        barrera = threading.Barrier(2, timeout=5)    # en serie, la barrera se rompe
        esc = Escenario(plan([], []), lambda ia: barrera.wait() and None)
        self.assertEqual(correr(esc).motivo, "fin")

    def test_el_integrador_conoce_lo_que_fallo(self):
        esc = Escenario(plan([], []), lambda ia: ia == "gemini")
        r = correr(esc)
        resumen = esc.llamadas[-1][2]
        self.assertEqual(esc.llamadas[-1][:2], ("claude", "integrador"))
        self.assertIn("Tarea 1 · Gemini: falló", resumen)
        self.assertIn("Tarea 2 · Codex: completada", resumen)
        self.assertEqual(r.motivo, "error")

    def test_si_el_plan_es_invalido_no_hay_integracion(self):
        esc = Escenario("no es json")
        r = correr(esc)
        self.assertEqual([c[1] for c in esc.llamadas], ["planificador"])
        self.assertEqual(r.motivo, "error")

    def test_prompt_del_coordinador_y_del_integrador(self):
        cfg = {"_constructores": servidor._AyudantesDelegados(["Gemini", "Codex"]), "_paralelo": True, "_delegado": True}
        txt = servidor.armar_prompt("Claude", cfg, [], rol="planificador", equipo=["Claude", "Gemini", "Codex"])
        self.assertIn("COORDINADOR", txt)
        self.assertIn("A LA VEZ", txt)
        uno = dict(cfg, _constructores=servidor._AyudantesDelegados(["Gemini"]))
        self.assertNotIn("A LA VEZ", servidor.armar_prompt("Claude", uno, [], rol="planificador", equipo=["Claude", "Gemini"]))
        txt = servidor.armar_prompt("Claude", {"_resumen_delegacion": "- Tarea 1: falló"}, [], rol="integrador",
                                    equipo=["Claude", "Gemini"])
        self.assertIn("INTEGRACIÓN DE SOLO LECTURA", txt)
        self.assertIn("Tarea 1: falló", txt)


class Validacion(Base):
    def pedir_ronda(self, ias):
        h = self.propias()
        conv = self.nueva(h, "Delega esto")
        estado, cuerpo, _ = self.pedir("POST", "/ronda", {"conv": conv, "ias": ias, "modo": "delegado"}, h)
        return estado, json.loads(cuerpo)

    def test_codigos_de_error_estables(self):
        casos = [(["claude", "gemini", "codex", "deepseek", "aistudio"], "delegado_demasiados_ayudantes"),
                 (["claude", "gemini", "codex", "deepseek"], None),     # DeepSeek no tiene herramientas
                 (["gemini", "claude"], "delegado_coordinador_invalido"),   # integra leyendo archivos; Gemini va sin herramientas
                 (["gemini", "claude", "codex"], "delegado_coordinador_invalido"),
                 (["deepseek", "claude"], "delegado_coordinador_invalido"),   # solo texto: no puede abrir los archivos
                 (["aistudio", "claude", "codex"], "delegado_coordinador_invalido"),
                 (["claude", "deepseek"], None)]
        for ias, codigo in casos:
            with self.subTest(ias=ias):
                estado, cuerpo = self.pedir_ronda(ias)
                self.assertEqual(estado, 400)
                self.assertEqual(cuerpo.get("codigo"), codigo)

    def test_un_solo_ayudante_se_acepta(self):
        with patch.object(servidor, "ejecutar_ronda"):
            estado, cuerpo = self.pedir_ronda(["claude", "gemini"])
        self.assertEqual(estado, 200, cuerpo)

    def test_claude_o_codex_pueden_coordinar(self):
        for ias in (["claude", "gemini"], ["codex", "gemini", "claude"]):
            with self.subTest(ias=ias), patch.object(servidor, "ejecutar_ronda"):
                estado, cuerpo = self.pedir_ronda(ias)
                self.assertEqual(estado, 200, cuerpo)


if __name__ == "__main__":
    unittest.main()
