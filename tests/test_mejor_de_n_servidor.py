"""Mejor de N conectado al servidor: rutas, espacios por IA, aplicar, conflictos, ⏹ y que no se cuele en otros chats."""
import json
import shutil
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import servidor  # noqa: E402
from test_servidor import Base, programa_falso_py  # noqa: E402


class MejorDeNServidor(Base):
    def setUp(self):
        super().setUp()
        self.h = self.propias()
        self.proyecto = servidor.TRABAJO / "demo"
        shutil.rmtree(self.proyecto, ignore_errors=True)
        self.proyecto.mkdir(parents=True)
        (self.proyecto / "comun.txt").write_text("original", encoding="utf-8")
        self.addCleanup(self._limpiar_mejores)

    def _limpiar_mejores(self):
        for id_ in list(servidor.mejores):
            servidor.descartar_mejor_de_n(id_)

    def post(self, ruta, cuerpo):
        estado, contenido, _ = self.pedir("POST", ruta, cuerpo, self.h)
        return estado, json.loads(contenido or b"{}")

    def get(self, ruta):
        estado, contenido, _ = self.pedir("GET", ruta, None, self.h)
        return estado, json.loads(contenido or b"{}")

    def agregar(self, nombre, codigo):
        prog = programa_falso_py("ia-" + nombre.lower(), codigo)
        estado, r = self.post("/ias/agregar", {"nombre": nombre, "comando": f"{prog} {{prompt}}",
                                               "entrada": "argumento", "plan": "gratuita"})
        self.assertEqual(estado, 200, r)
        ia = r["ia"]["id"]
        self.addCleanup(lambda: self.post("/ias/quitar", {"id": ia}))
        return ia

    def conv(self):
        id_ = str(int(time.time() * 1000))[:13]
        with servidor.candado:
            servidor.conversaciones[id_] = {"id": id_, "creada": time.time(),
                                            "mensajes": [{"autor": "Tú", "texto": "Haz la tarea"}]}
        return servidor.conversaciones[id_]

    def esperar_ronda(self, conv_id, tope=20):
        fin = time.monotonic() + tope
        while time.monotonic() < fin:
            r = servidor.ronda_de(conv_id)
            if r and r.terminada:
                return r
            time.sleep(0.05)
        self.fail("la ronda de Mejor de N no terminó")

    def dos_ias(self):
        alfa = self.agregar("Alfa", """
            import sys
            from pathlib import Path
            Path("alfa.txt").write_text("de alfa", encoding="utf-8")
            Path("comun.txt").write_text("alfa cambió", encoding="utf-8")
            print("RESPUESTA-ALFA", flush=True)
            """)
        beta = self.agregar("Beta", """
            import os, sys
            from pathlib import Path
            Path("beta.txt").write_text("vio_alfa=" + str("RESPUESTA-ALFA" in sys.argv[-1]), encoding="utf-8")
            print("cwd=" + os.getcwd(), flush=True)
            """)
        return alfa, beta

    def lanzar(self, ias, proyecto="demo"):
        conv = self.conv()
        estado, r = self.post("/mejor-de-n", {"conv": conv["id"], "ias": ias, "proyecto": proyecto, "texto": "x"})
        return conv, estado, r

    def test_cada_ia_en_su_espacio_y_aplicar_solo_la_elegida(self):
        alfa, beta = self.dos_ias()
        conv, estado, r = self.lanzar([alfa, beta])
        self.assertEqual(estado, 200, r)
        ronda = self.esperar_ronda(conv["id"])
        self.assertEqual(ronda.motivo, "fin")
        tipos = [e for e in ronda.eventos if e["t"] == "espacio"]
        self.assertEqual([(e["ia"], e["tipo"]) for e in tipos], [(alfa, "copia"), (beta, "copia")])
        listo = next(e for e in ronda.eventos if e["t"] == "mejor_de_n_listo")
        self.assertEqual(listo["id"], r["id"])
        props = {p["ia"]: {c["ruta"]: c["estado"] for c in p["cambios"]} for p in listo["propuestas"]}
        self.assertEqual(props[alfa], {"alfa.txt": "nuevo", "comun.txt": "modificado"})
        self.assertEqual(props[beta], {"beta.txt": "nuevo"})
        # Nada llega al proyecto hasta aplicar; Beta no vio la respuesta de Alfa y trabajó fuera de TRABAJO.
        self.assertEqual(sorted(p.name for p in self.proyecto.iterdir()), ["comun.txt"])
        texto_beta = conv["mensajes"][-1]["texto"]
        self.assertNotIn(str(servidor.TRABAJO.resolve()) + "/demo", texto_beta)
        estado, d = self.get(f"/mejor-de-n/diff?id={r['id']}&ia={beta}&ruta=beta.txt")
        self.assertEqual((estado, d), (200, {"antes": "", "despues": "vio_alfa=False"}))
        estado, d = self.get(f"/mejor-de-n/diff?id={r['id']}&ia={alfa}&ruta=comun.txt")
        self.assertEqual(d, {"antes": "original", "despues": "alfa cambió"})
        self.assertEqual(self.get(f"/mejor-de-n/diff?id={r['id']}&ia={alfa}&ruta=../../etc/passwd")[0], 404)

        estado, a = self.post("/mejor-de-n/aplicar", {"id": r["id"], "ia": alfa})
        self.assertEqual(estado, 200, a)
        self.assertEqual(sorted(p.name for p in self.proyecto.iterdir()), ["alfa.txt", "comun.txt"])
        self.assertEqual((self.proyecto / "comun.txt").read_text(encoding="utf-8"), "alfa cambió")
        # lo aplicado queda en el mensaje de Alfa para que «revertir ronda» lo deshaga
        msg_alfa = next(m for m in conv["mensajes"] if m.get("ia") == alfa)
        self.assertEqual(sorted(d["ruta"] for d in msg_alfa["documentos"]), ["demo/alfa.txt", "demo/comun.txt"])
        self.assertNotIn(r["id"], servidor.mejores)
        self.assertEqual(self.post("/mejor-de-n/aplicar", {"id": r["id"], "ia": beta})[0], 404)
        self.assertFalse(list(Path(servidor.tempfile.gettempdir()).glob("parley-mejor-de-n-*/" + alfa)))

    def test_conflicto_pide_forzar(self):
        alfa, beta = self.dos_ias()
        conv, _, r = self.lanzar([alfa, beta])
        self.esperar_ronda(conv["id"])
        (self.proyecto / "comun.txt").write_text("lo cambié yo", encoding="utf-8")
        estado, a = self.post("/mejor-de-n/aplicar", {"id": r["id"], "ia": alfa})
        self.assertEqual((estado, a.get("conflictos"), a.get("codigo")), (409, ["comun.txt"], "conflicto"))
        self.assertEqual((self.proyecto / "comun.txt").read_text(encoding="utf-8"), "lo cambié yo")
        self.assertFalse((self.proyecto / "alfa.txt").exists())
        estado, a = self.post("/mejor-de-n/aplicar", {"id": r["id"], "ia": alfa, "forzar": True})
        self.assertEqual(estado, 200, a)
        self.assertEqual((self.proyecto / "comun.txt").read_text(encoding="utf-8"), "alfa cambió")

    def test_descartar_borra_los_espacios(self):
        alfa, beta = self.dos_ias()
        conv, _, r = self.lanzar([alfa, beta])
        self.esperar_ronda(conv["id"])
        rutas = [e.raiz_borrar for e in servidor.mejores[r["id"]]["espacios"].values()]
        self.assertTrue(all(p.exists() for p in rutas))
        self.assertEqual(self.post("/mejor-de-n/descartar", {"id": r["id"]}), (200, {"ok": True}))
        self.assertFalse(any(p.exists() for p in rutas))
        self.assertEqual(sorted(p.name for p in self.proyecto.iterdir()), ["comun.txt"])

    def test_parar_deja_solo_las_propuestas_terminadas(self):
        alfa = self.agregar("Alfa", """
            from pathlib import Path
            Path("alfa.txt").write_text("de alfa")
            print("hecho", flush=True)
            """)
        lenta = self.agregar("Lenta", """
            import time
            from pathlib import Path
            Path("lenta.txt").write_text("a medias")
            print("empiezo", flush=True)
            time.sleep(30)
            """)
        conv, _, r = self.lanzar([alfa, lenta])
        fin = time.monotonic() + 10
        while time.monotonic() < fin:      # hasta que la lenta esté en marcha
            m = servidor.en_marcha.get(conv["id"])
            if m and m.get("ia") == lenta and m.get("proc") and m.get("t_primera_linea"):
                break
            time.sleep(0.05)
        t0 = time.monotonic()
        self.assertEqual(self.post("/parar", {"conv": conv["id"]})[0], 200)
        ronda = self.esperar_ronda(conv["id"])
        self.assertLess(time.monotonic() - t0, 3)
        self.assertEqual(ronda.motivo, "parada")
        listo = next(e for e in ronda.eventos if e["t"] == "mejor_de_n_listo")
        self.assertEqual([p["ia"] for p in listo["propuestas"]], [alfa])
        self.assertEqual(list(servidor.mejores[r["id"]]["espacios"]), [alfa])

    def test_otro_chat_sigue_en_la_carpeta_de_trabajo(self):
        alfa, beta = self.dos_ias()
        conv, _, _ = self.lanzar([alfa, beta])
        self.esperar_ronda(conv["id"])
        r = servidor.correr_turno(self.conv(), beta, lambda e: None)
        self.assertIn("cwd=" + str(servidor.TRABAJO), r["texto"])

    def test_aislamiento_y_prompt_apuntan_al_espacio(self):
        espacio = servidor.CARPETA_TEMPORAL / "espacio-prueba"
        espacio.mkdir(exist_ok=True)
        marca = servidor._TRABAJO_TURNO.set(espacio)
        try:
            prompt = servidor.armar_prompt("Claude", {}, [{"autor": "Tú", "texto": "hola"}])
            comando = servidor.aislar(["claude", "-p"], "claude", {}, False)
        finally:
            servidor._TRABAJO_TURNO.reset(marca)
        self.assertIn("MEJOR DE N", prompt)
        self.assertIn(str(espacio), prompt)
        if comando[0].endswith("bwrap"):      # con bubblewrap: solo el espacio es editable, TRABAJO no
            binds = [comando[i + 1] for i, x in enumerate(comando[:-1]) if x == "--bind"]
            self.assertIn(str(espacio.resolve()), binds)
            self.assertNotIn(str(servidor.TRABAJO.resolve()), binds)
        self.assertNotIn("MEJOR DE N", servidor.armar_prompt("Claude", {}, [{"autor": "Tú", "texto": "hola"}]))

    def test_espacio_nunca_monta_home_en_escritura(self):
        visto = {}
        orig = servidor.aislamiento.envolver_comando

        def espia(comando, **k):
            visto.update(k)
            return list(comando)
        servidor.aislamiento.envolver_comando = espia
        marca = servidor._TRABAJO_TURNO.set(servidor.CARPETA_TEMPORAL)
        try:
            servidor.aislar(["claude"], "claude", {"acceso_pc": True}, False)
        finally:
            servidor._TRABAJO_TURNO.reset(marca)
            servidor.aislamiento.envolver_comando = orig
        self.assertFalse(visto["acceso_pc"])

    def test_diff_binario_da_tamano_y_aplicar_doble_da_404(self):
        alfa = self.agregar("Alfa", """
            from pathlib import Path
            Path("bin.dat").write_bytes(b"\\0" * 10)
            print("ok", flush=True)
            """)
        beta = self.agregar("Beta", 'print("ok", flush=True)')
        conv, _, r = self.lanzar([alfa, beta])
        ronda = self.esperar_ronda(conv["id"])
        self.assertTrue(any(e["t"] == "aviso_aislamiento" for e in ronda.eventos))   # IAs propias: sin barrera
        estado, d = self.get(f"/mejor-de-n/diff?id={r['id']}&ia={alfa}&ruta=bin.dat")
        self.assertEqual(d, {"binario": True, "tamano_antes": 0, "tamano_despues": 10})
        self.assertEqual(self.post("/mejor-de-n/aplicar", {"id": r["id"], "ia": alfa})[0], 200)
        self.assertEqual(self.post("/mejor-de-n/aplicar", {"id": r["id"], "ia": alfa})[0], 404)
        self.assertEqual((self.proyecto / "bin.dat").read_bytes(), b"\0" * 10)

    def test_validaciones(self):
        alfa, beta = self.dos_ias()
        self.assertEqual(self.lanzar([alfa])[1], 400)
        self.assertEqual(self.lanzar([alfa, alfa])[1], 400)
        self.assertEqual(self.lanzar([alfa, beta], proyecto="no-existe")[1], 400)
        self.assertEqual(self.lanzar([alfa, beta], proyecto="../")[1], 400)
        self.assertEqual(self.lanzar([alfa, beta], proyecto="")[1], 400)
        self.assertEqual(self.lanzar([alfa, "deepseek"])[1], 400)
        conv, estado, r = self.lanzar([alfa, beta])
        self.assertEqual(estado, 200, r)
        self.esperar_ronda(conv["id"])
        self.assertEqual(self.get("/mejor-de-n/diff?id=nada&ia=x&ruta=y")[0], 404)


if __name__ == "__main__":
    unittest.main()
