import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import estudio  # noqa: E402


class EstudioTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.raiz = Path(self._tmp.name)
        (self.raiz / "curso").mkdir()
        (self.raiz / "curso" / "a.md").write_text("# Titulo\nlinea dos\nlinea tres\nlinea cuatro\n", encoding="utf-8")
        (self.raiz / "curso" / "imagen.png").write_bytes(b"\x89PNG")
        (self.raiz / "curso" / ".oculto.md").write_text("secreto", encoding="utf-8")
        (self.raiz / "curso" / "node_modules").mkdir()
        (self.raiz / "curso" / "node_modules" / "x.md").write_text("no", encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def _temario(self, **cambios):
        cita = {"archivo": "curso/a.md", "desde": 2, "hasta": 3}
        leccion = {"titulo": "Intro", "resumen": "Qué es esto", "citas": [cita]}
        leccion.update(cambios)
        return json.dumps([leccion])

    def test_lee_solo_fuentes_de_estudio(self):
        self.assertEqual(list(estudio.leer_fuentes(self.raiz, "curso")), ["curso/a.md"])

    def test_no_sale_de_la_raiz(self):
        with self.assertRaises(ValueError):
            estudio.leer_fuentes(self.raiz, "..")

    def test_ignora_enlaces_a_fuera(self):
        fuera = tempfile.TemporaryDirectory()
        try:
            (Path(fuera.name) / "s.md").write_text("fuera", encoding="utf-8")
            os.symlink(fuera.name, self.raiz / "curso" / "enlace")
            os.symlink(Path(fuera.name) / "s.md", self.raiz / "curso" / "s.md")
            self.assertEqual(list(estudio.leer_fuentes(self.raiz, "curso")), ["curso/a.md"])
        finally:
            fuera.cleanup()

    def test_copia_el_fragmento_del_archivo(self):
        fuentes = estudio.leer_fuentes(self.raiz, "curso")
        lecciones = estudio.leer_temario(self._temario(), fuentes)
        self.assertEqual(lecciones[0]["citas"][0]["texto"], "linea dos\nlinea tres")

    def test_acepta_json_envuelto_en_bloque(self):
        fuentes = estudio.leer_fuentes(self.raiz, "curso")
        self.assertEqual(len(estudio.leer_temario("```json\n" + self._temario() + "\n```", fuentes)), 1)

    def test_rechaza_citas_inventadas(self):
        fuentes = estudio.leer_fuentes(self.raiz, "curso")
        malas = [
            {"archivo": "curso/otro.md", "desde": 1, "hasta": 1},
            {"archivo": "curso/a.md", "desde": 1, "hasta": 99},
            {"archivo": "curso/a.md", "desde": 3, "hasta": 2},
            {"archivo": "curso/a.md", "desde": "1", "hasta": 2},
            {"archivo": "../etc/passwd", "desde": 1, "hasta": 1},
        ]
        for cita in malas:
            with self.subTest(cita=cita), self.assertRaises(ValueError):
                estudio.leer_temario(self._temario(citas=[cita]), fuentes)

    def test_rechaza_formas_invalidas(self):
        fuentes = estudio.leer_fuentes(self.raiz, "curso")
        for texto in ("no es json", "{}", "[]", self._temario(titulo=""), self._temario(citas=[])):
            with self.subTest(texto=texto[:30]), self.assertRaises(ValueError):
                estudio.leer_temario(texto, fuentes)

    def test_indice_numera_lineas(self):
        fuentes = estudio.leer_fuentes(self.raiz, "curso")
        self.assertIn("2: linea dos", estudio.indice_para_ia(fuentes))

    def _carpeta_grande(self, n=100, lineas=300):
        g = self.raiz / "grande"
        g.mkdir()
        for i in range(n):
            (g / f"f{i:03d}.md").write_text("\n".join(f"linea {j} del archivo {i}" for j in range(lineas)),
                                            encoding="utf-8")

    def test_reparto_parejo_ve_todos_los_archivos_leidos(self):
        self._carpeta_grande(n=50)
        info = {}
        fuentes = estudio.leer_fuentes(self.raiz, "grande", info)
        indice = estudio.indice_para_ia(fuentes)
        self.assertLessEqual(len(indice), estudio.MAX_CARACTERES_TOTAL + 50 * 100)
        for rel in fuentes:
            self.assertIn(f"=== {rel} (", indice)
        vis = estudio.lineas_visibles(fuentes)
        self.assertTrue(all(1 <= n < 300 for n in vis.values()))
        self.assertLessEqual(max(vis.values()) - min(vis.values()), 6)   # las líneas miden distinto

    def test_lo_que_sobra_de_un_archivo_corto_va_a_los_largos(self):
        self._carpeta_grande(n=3, lineas=400)
        (self.raiz / "grande" / "corto.md").write_text("una\ndos", encoding="utf-8")
        fuentes = estudio.leer_fuentes(self.raiz, "grande")
        vis = estudio.lineas_visibles(fuentes, presupuesto=3000)
        self.assertEqual(vis["grande/corto.md"], 2)
        self.assertGreater(vis["grande/f000.md"], 3000 // 4 // 25)

    def test_elige_archivos_de_toda_la_carpeta_y_avisa(self):
        self._carpeta_grande(n=100, lineas=3)
        info = {}
        fuentes = estudio.leer_fuentes(self.raiz, "grande", info)
        self.assertEqual((info["encontrados"], info["leidos"]), (100, estudio.MAX_FUENTES))
        self.assertGreater(max(fuentes), "grande/f090")
        cob = estudio.cobertura(fuentes, info)
        self.assertEqual((cob["archivos_encontrados"], cob["archivos_leidos"]), (100, estudio.MAX_FUENTES))

    def test_cobertura_cuenta_archivos_recortados(self):
        self._carpeta_grande(n=50)
        info = {}
        fuentes = estudio.leer_fuentes(self.raiz, "grande", info)
        self.assertEqual(estudio.cobertura(fuentes, info)["archivos_recortados"], 50)

    def test_la_ruta_guarda_la_cobertura(self):
        with tempfile.TemporaryDirectory() as d:
            cob = {"archivos_encontrados": 9, "archivos_leidos": 5, "archivos_recortados": 1}
            ruta = estudio.guardar_ruta(d, "curso", "claude", [{"n": 1}], cob)
            self.assertEqual(estudio.leer_ruta(d, ruta["id"])["cobertura"], cob)
            self.assertEqual(estudio.listar_rutas(d)[0]["cobertura"], cob)


if __name__ == "__main__":
    unittest.main()
