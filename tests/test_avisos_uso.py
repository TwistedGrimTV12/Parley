"""Pruebas de avisos-uso.js (lógica pura) ejecutándolo con node. Se salta si node no está instalado."""

import json
import shutil
import subprocess
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")

GUION = """
const A = require(process.argv[1]);
const salida = (() => { %s })();
process.stdout.write(JSON.stringify(salida));
"""


def en_node(cuerpo):
    r = subprocess.run([NODE, "-e", GUION % cuerpo, str(RAIZ / "avisos-uso.js")],
                       capture_output=True, text=True, encoding="utf-8", timeout=30, cwd=RAIZ)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@unittest.skipUnless(NODE, "node no está instalado")
class AvisosUso(unittest.TestCase):
    def test_sesion_avisa_al_90_y_una_sola_vez_por_ventana(self):
        r = en_node("""
          const l = [{ ia: "claude", tipo: "sesion", usado: 92, reinicia: 36000 }];
          const a = A.decidirAvisos(l, {});
          const b = A.decidirAvisos(l, a.vistos);
          const c = A.decidirAvisos([{ ...l[0], reinicia: 36000 + 5 * 3600 }], b.vistos);   // ventana nueva
          return [a.avisos.length, b.avisos.length, c.avisos.length];
        """)
        self.assertEqual(r, [1, 0, 1])

    def test_umbrales_exactos(self):
        r = en_node("""
          const f = (tipo, usado) => A.decidirAvisos([{ ia: "claude", tipo, usado, reinicia: 100 }], {}).avisos.length;
          return [f("sesion", 89.9), f("sesion", 90), f("semana", 49.9), f("semana", 50)];
        """)
        self.assertEqual(r, [0, 1, 0, 1])

    def test_el_reinicio_con_unos_segundos_de_diferencia_es_la_misma_ventana(self):
        r = en_node("""
          const a = A.decidirAvisos([{ ia: "gemini", tipo: "semana", usado: 60, reinicia: 3599 }], {});
          const b = A.decidirAvisos([{ ia: "gemini", tipo: "semana", usado: 61, reinicia: 3600 }], a.vistos);
          return b.avisos.length;
        """)
        self.assertEqual(r, 0)

    def test_gemini_se_invierte_de_restante_a_usado(self):
        r = en_node("""
          const d = { gemini: { ok: true, grupos: [{ grupo: "Gemini", limites: [
            { nombre: "Five Hour Limit Remaining", restante: 5, reinicia: 100 },
            { nombre: "Weekly Limit Remaining", restante: 40, reinicia: 200 }] }] } };
          return A.limitesDeCuotas(d);
        """)
        self.assertEqual([(x["tipo"], x["usado"]) for x in r], [("sesion", 95), ("semana", 60)])

    def test_claude_toma_el_semanal_mas_gastado(self):
        r = en_node("""
          const d = { claude: { ok: true, limites: [
            { nombre: "Sesión actual (5 h)", usado: 10, reinicia: 1 },
            { nombre: "Semanal · todos los modelos", usado: 30, reinicia: 2 },
            { nombre: "Semanal · solo Opus", usado: 55, reinicia: 3 }] } };
          return A.limitesDeCuotas(d);
        """)
        self.assertEqual([(x["tipo"], x["usado"]) for x in r], [("sesion", 10), ("semana", 55)])

    def test_sin_datos_no_hay_avisos(self):
        r = en_node("""
          return [A.limitesDeCuotas({ claude: { ok: false }, gemini: { ok: false } }).length,
                  A.limitesDeCuotas(null).length, A.limitesDeCuotas({}).length];
        """)
        self.assertEqual(r, [0, 0, 0])

    def test_revisar_guarda_lo_visto_y_lanza_el_aviso(self):
        r = en_node("""
          const guardado = {}, avisos = [];
          const almacen = { getItem: k => guardado[k] ?? null, setItem: (k, v) => { guardado[k] = v; } };
          const d = { claude: { ok: true, limites: [{ nombre: "Sesión actual (5 h)", usado: 93.4, reinicia: 7200 }] } };
          const ctx = { hasta: () => "2 h", toast: (m, tipo, ms) => avisos.push([m, tipo, ms]), almacen };
          A.revisar(d, ctx); A.revisar(d, ctx);
          return avisos;
        """)
        self.assertEqual(r, [["Claude: llevas el 93 % de la sesión de 5 h. Se restablece en 2 h.", "aviso", 12000]])

    def test_notificacion_solo_con_permiso_y_pestana_oculta(self):
        r = en_node("""
          const hechas = [];
          class N { constructor(t, o) { hechas.push([t, o.body, o.tag]); } }
          const f = (permiso, oculta) => { N.permission = permiso; return A.notificarSiOculta("claude:sesion", "hola", { N, oculta: () => oculta }); };
          return [f("granted", true), f("granted", false), f("default", true), f("denied", true), A.notificarSiOculta("x", "y", { N: undefined, oculta: () => true }), hechas];
        """)
        self.assertEqual(r, [True, False, False, False, False, [["Parley: aviso de uso", "hola", "parley-uso-claude:sesion"]]])

    def test_revisar_ofrece_pedir_permiso_y_notifica_si_oculta(self):
        r = en_node("""
          const g = {}, toasts = [], hechas = [];
          const almacen = { getItem: k => g[k] ?? null, setItem: (k, v) => { g[k] = v; } };
          const d = { claude: { ok: true, limites: [{ nombre: "Sesión actual (5 h)", usado: 95, reinicia: 7200 }] } };
          let pedido = 0;
          class N { constructor(t, o) { hechas.push(o.body); } static requestPermission() { pedido++; } }
          N.permission = "default";
          A.revisar(d, { hasta: () => "2 h", toast: (m, tipo, ms, acc) => toasts.push(acc && acc.texto), almacen, notif: { N, oculta: () => true } });
          // Otra ventana de reinicio y ya con permiso: sin botón y con notificación.
          N.permission = "granted";
          d.claude.limites[0].reinicia = 7200 + 5 * 3600;
          A.revisar(d, { hasta: () => "2 h", toast: (m, tipo, ms, acc) => toasts.push(acc && acc.texto), almacen, notif: { N, oculta: () => true } });
          return [toasts, hechas.length];
        """)
        self.assertEqual(r, [["Activar avisos del navegador", None], 1])


if __name__ == "__main__":
    unittest.main()
