"""Pruebas de integración de Documentos (Artifacts):
- Instantánea antes/después de un turno (creados, modificados, diff +N -M, limpieza temporal)
- Protección de adjuntos del usuario editados por una IA (original restaurado + copia en `archivos modificados/`)
- Persistencia en el mensaje, eventos de ronda y /reanudar
- Endpoints /documento, /documento/crudo, /documento/descargar y /panel-documentos.js
- Seguridad: auth, Sec-Fetch-Site, CSP sandbox, rechazo de `..`, rutas absolutas, symlinks y carpetas ocultas
"""

import io
import json
import os
import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock
from urllib.parse import quote, urlencode

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import documentos  # noqa: E402
os.environ.setdefault("CHAT_IAS_SIN_AISLAMIENTO", "1")   # las IAs falsas viven en /tmp, que bwrap oculta; el aislamiento real se prueba en test_aislamiento
import servidor  # noqa: E402
from test_servidor import Base, PNG, TMP, programa_falso_py  # noqa: E402


def _hacer_docx(parrafos):
    cuerpo = "".join(
        f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in parrafos
    )
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{cuerpo}</w:body></w:document>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("word/document.xml", xml.encode("utf-8"))
    return buf.getvalue()


def _tocar_distinto(path, contenido):
    """Escribe contenido garantizando mtime_ns distinto (evita ticks iguales en ext4/tmpfs)."""
    antes = path.stat().st_mtime_ns if path.exists() else 0
    if isinstance(contenido, bytes):
        path.write_bytes(contenido)
    else:
        path.write_text(contenido, encoding="utf-8")
    nuevo = max(antes + 10_000_000, path.stat().st_mtime_ns)
    os.utime(path, ns=(nuevo, nuevo))


class TestInstantaneaUnidad(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="docs-unit-"))
        self.trabajo = self.tmp / "trabajo"
        self.trabajo.mkdir()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_detecta_creados_y_modificados_y_limpia_temporal(self):
        existente = self.trabajo / "notas.txt"
        existente.write_text("linea 1\nlinea 2\n", encoding="utf-8")
        sin_cambios = self.trabajo / "igual.txt"
        sin_cambios.write_text("intacto\n", encoding="utf-8")

        foto = documentos.Instantanea(self.trabajo)
        self.assertTrue(foto.tmp.is_dir())

        (self.trabajo / "sub").mkdir()
        (self.trabajo / "sub" / "nuevo.py").write_text("a = 1\nb = 2\nc = 3\n", encoding="utf-8")
        _tocar_distinto(existente, "linea 1\nlinea 2 editada\nlinea 3\n")

        docs = foto.cerrar()
        self.assertFalse(foto.tmp.exists(), "la carpeta _tmp-* debe borrarse al cerrar")

        por_ruta = {d["ruta"]: d for d in docs}
        self.assertEqual(set(por_ruta), {"notas.txt", "sub/nuevo.py"})

        nuevo = por_ruta["sub/nuevo.py"]
        self.assertEqual(nuevo["estado"], "creado")
        self.assertEqual((nuevo["mas"], nuevo["menos"]), (3, 0))
        self.assertIsNone(nuevo["version"])
        self.assertIsNone(nuevo["antes"])

        mod = por_ruta["notas.txt"]
        self.assertEqual(mod["estado"], "modificado")
        self.assertEqual((mod["mas"], mod["menos"]), (2, 1))
        self.assertEqual(mod["version"], foto.token)
        self.assertEqual(mod["antes"], "notas.txt")

        v = documentos.vista(self.trabajo, mod["ruta"], mod["version"], mod["antes"])
        self.assertIsNotNone(v)
        self.assertTrue(v["diff"]["tiene_diff"])
        self.assertEqual((v["diff"]["mas"], v["diff"]["menos"]), (2, 1))

    def test_ignora_ocultos_carpetas_excluidas_symlinks_y_subidas_en_adjuntos(self):
        fuera = self.tmp / "fuera.txt"
        fuera.write_text("secreto", encoding="utf-8")
        foto = documentos.Instantanea(self.trabajo)

        (self.trabajo / ".oculto").write_text("no", encoding="utf-8")
        (self.trabajo / ".git").mkdir()
        (self.trabajo / ".git" / "config").write_text("no", encoding="utf-8")
        for carpeta in ("node_modules", "__pycache__", "venv", "archivos modificados"):
            (self.trabajo / carpeta).mkdir()
            (self.trabajo / carpeta / "x.txt").write_text("no", encoding="utf-8")
        (self.trabajo / "adjuntos").mkdir()
        (self.trabajo / "adjuntos" / "1700000000_subido.txt").write_text("del usuario", encoding="utf-8")
        with self.subTest(comprobacion="enlace simbolico"):
            try:
                (self.trabajo / "enlace.txt").symlink_to(fuera, target_is_directory=fuera.is_dir())
            except OSError as exc:
                if getattr(exc, "winerror", None) != 1314:
                    raise
                self.skipTest("Windows no permite crear symlinks sin privilegio o Developer Mode")

        docs = foto.cerrar()
        self.assertEqual(docs, [])

    def test_arbol_bfs_profundidad_limites_y_enlaces_internos(self):
        (self.trabajo / "a").mkdir()
        for i in range(4):
            (self.trabajo / "a" / f"f{i}.txt").write_text("x", encoding="utf-8")
        (self.trabajo / "b").mkdir()
        (self.trabajo / "b" / "uno.txt").write_text("hola", encoding="utf-8")
        with self.subTest(comprobacion="enlace simbolico"):
            try:
                (self.trabajo / "enlace_interno").symlink_to(self.trabajo / "b", target_is_directory=(self.trabajo / "b").is_dir())
            except OSError as exc:
                if getattr(exc, "winerror", None) != 1314:
                    raise
                self.skipTest("Windows no permite crear symlinks sin privilegio o Developer Mode")

        # En anchura (BFS), con max_nodos=4 entran ambas carpetas del nivel 1 antes de agotar el cupo en a/
        res = documentos.arbol(self.trabajo, profundidad=2, max_nodos=4)
        self.assertIsNotNone(res)
        self.assertTrue(res["truncado"])
        self.assertEqual(res["total_nodos"], 4)
        self.assertEqual([n["nombre"] for n in res["nodos"]], ["a", "b"])
        self.assertEqual(len(res["nodos"][0]["hijos"]), 2)
        self.assertTrue(res["nodos"][0]["truncado"])
        self.assertEqual(res["nodos"][1]["hijos"], [])
        self.assertTrue(res["nodos"][1]["truncado"])

        # Enlace simbólico interno también se rechaza al pedirlo como raíz
        self.assertIsNone(documentos.arbol(self.trabajo, ruta="enlace_interno"))

    def test_protege_adjunto_editado_y_no_pisa_ediciones_repetidas(self):
        adj = self.trabajo / "adjuntos"
        adj.mkdir()
        orig = adj / "1700000000_informe.md"
        orig.write_text("# Informe\nVersión original\n", encoding="utf-8")

        # Primera edición por la IA
        foto1 = documentos.Instantanea(self.trabajo)
        _tocar_distinto(orig, "# Informe\nVersión editada 1\n")
        [doc1] = foto1.cerrar()

        self.assertEqual(orig.read_text(encoding="utf-8"), "# Informe\nVersión original\n")
        self.assertEqual(doc1["ruta"], "archivos modificados/informe.md")
        self.assertEqual(doc1["nombre"], "informe.md")
        self.assertEqual(doc1["estado"], "modificado")
        self.assertEqual(doc1["adjunto_original"], "adjuntos/1700000000_informe.md")
        self.assertEqual((doc1["mas"], doc1["menos"]), (1, 1))
        self.assertEqual((self.trabajo / doc1["ruta"]).read_text(encoding="utf-8"), "# Informe\nVersión editada 1\n")

        # Diff desde vista() compara versión guardada en .versiones con el nuevo archivo en archivos modificados/
        v1 = documentos.vista(self.trabajo, doc1["ruta"], doc1["version"], doc1["antes"])
        self.assertTrue(v1["diff"]["tiene_diff"])
        self.assertIn("-Versión original", v1["diff"]["lineas"])
        self.assertIn("+Versión editada 1", v1["diff"]["lineas"])

        # Segunda edición rápida del mismo adjunto: no debe sobrescribir la primera copia
        foto2 = documentos.Instantanea(self.trabajo)
        _tocar_distinto(orig, "# Informe\nVersión editada 2\n")
        [doc2] = foto2.cerrar()

        self.assertEqual(orig.read_text(encoding="utf-8"), "# Informe\nVersión original\n")
        self.assertNotEqual(doc2["ruta"], doc1["ruta"])
        self.assertTrue((self.trabajo / doc1["ruta"]).is_file())
        self.assertTrue((self.trabajo / doc2["ruta"]).is_file())
        self.assertIn("Versión editada 1", (self.trabajo / doc1["ruta"]).read_text(encoding="utf-8"))
        self.assertIn("Versión editada 2", (self.trabajo / doc2["ruta"]).read_text(encoding="utf-8"))

    def test_diff_semantico_en_docx_modificado(self):
        doc_path = self.trabajo / "acta.docx"
        doc_path.write_bytes(_hacer_docx(["Acuerdo inicial", "Pendiente firma"]))

        foto = documentos.Instantanea(self.trabajo)
        _tocar_distinto(doc_path, _hacer_docx(["Acuerdo inicial", "Firmado y cerrado", "Anexo A"]))
        [doc] = foto.cerrar()

        self.assertEqual(doc["estado"], "modificado")
        self.assertGreater(doc["mas"], 0)
        self.assertGreater(doc["menos"], 0)
        v = documentos.vista(self.trabajo, doc["ruta"], doc["version"], doc["antes"])
        self.assertEqual(v["vista_tipo"], "html_doc")
        self.assertIn("Firmado y cerrado", v["html_render"])
        self.assertTrue(v["diff"]["tiene_diff"])

    def test_archivo_mayor_a_max_copia_queda_sin_version_de_diff(self):
        grande = self.trabajo / "grande.txt"
        grande.write_text("a" * 200, encoding="utf-8")
        with mock.patch.object(documentos, "MAX_COPIA", 64):
            foto = documentos.Instantanea(self.trabajo)
            _tocar_distinto(grande, "b" * 250)
            [doc] = foto.cerrar()
        self.assertEqual(doc["estado"], "modificado")
        self.assertIsNone(doc["version"])
        self.assertIsNone(doc["antes"])
        self.assertIsNone(doc["mas"])

    def test_ruta_segura_y_ruta_version_rechazan_escapes_y_ocultos(self):
        (self.trabajo / "ok.txt").write_text("ok", encoding="utf-8")
        (self.trabajo / ".secreto").write_text("no", encoding="utf-8")
        (self.trabajo / ".versiones" / "abcdef012345").mkdir(parents=True)
        (self.trabajo / ".versiones" / "abcdef012345" / "ok.txt").write_text("prev", encoding="utf-8")
        fuera = self.tmp / "fuera.txt"
        fuera.write_text("fuera", encoding="utf-8")
        with self.subTest(comprobacion="enlace simbolico"):
            try:
                (self.trabajo / "sym.txt").symlink_to(fuera, target_is_directory=fuera.is_dir())
            except OSError as exc:
                if getattr(exc, "winerror", None) != 1314:
                    raise
                self.skipTest("Windows no permite crear symlinks sin privilegio o Developer Mode")

        self.assertIsNotNone(documentos.ruta_segura(self.trabajo, "ok.txt"))
        for mala in ("", "../fuera.txt", "../../etc/passwd", "/etc/passwd", ".secreto",
                     ".versiones/abcdef012345/ok.txt", "sym.txt", "ok.txt\x00.png", "no-existe.txt"):
            self.assertIsNone(documentos.ruta_segura(self.trabajo, mala), mala)

        self.assertIsNotNone(documentos.ruta_version(self.trabajo, "abcdef012345", "ok.txt"))
        for tok, rel in (("../x", "ok.txt"), ("ZZZZ", "ok.txt"), ("", "ok.txt"),
                         ("abcdef012345", "../ok.txt"), ("abcdef012345", "../../fuera.txt"),
                         ("abcdef012345", "ok.txt\x00")):
            self.assertIsNone(documentos.ruta_version(self.trabajo, tok, rel), (tok, rel))

    def test_concurrencia_creador_cierra_primero_no_contamina_otro_chat(self):
        foto_a = documentos.Instantanea(self.trabajo)
        foto_b = documentos.Instantanea(self.trabajo)
        foto_b.registrar_herramienta("Bash", texto="ffmpeg -i Demo_Parley.mkv Demo_Parley.mp4", escritura=True, shell=True)
        (self.trabajo / "Demo_Parley.mp4").write_bytes(b"mp4")

        docs_b = foto_b.cerrar(texto_final="Listo Demo_Parley.mp4")
        docs_a = foto_a.cerrar(texto_final="Hola")
        self.assertEqual([d["ruta"] for d in docs_b], ["Demo_Parley.mp4"])
        self.assertEqual(docs_a, [])
        self.assertNotIn(self.trabajo.resolve(), documentos._ACTIVAS)

    def test_concurrencia_espectador_cierra_primero_no_roba_archivo_de_otro_chat(self):
        foto_a = documentos.Instantanea(self.trabajo)
        foto_b = documentos.Instantanea(self.trabajo)
        foto_b.registrar_herramienta("Bash", texto="ffmpeg -i Demo_Parley.mkv Demo_Parley.mp4", escritura=True, shell=True)
        (self.trabajo / "Demo_Parley.mp4").write_bytes(b"mp4")

        docs_a = foto_a.cerrar(texto_final="Respondido en chat")
        docs_b = foto_b.cerrar(texto_final="Convertido Demo_Parley.mp4")
        self.assertEqual(docs_a, [])
        self.assertEqual([d["ruta"] for d in docs_b], ["Demo_Parley.mp4"])

    def test_turno_solo_lectura_ignora_cambios_externos(self):
        foto = documentos.Instantanea(self.trabajo)
        foto.registrar_herramienta("read_file", escritura=False)
        (self.trabajo / "externo.txt").write_text("ajeno\n", encoding="utf-8")

        self.assertEqual(foto.cerrar(), [])

    def test_turno_solo_edicion_directa_ignora_otro_archivo_concurrente(self):
        (self.trabajo / "spec.md").write_text("v1\n", encoding="utf-8")
        foto_a = documentos.Instantanea(self.trabajo)
        foto_b = documentos.Instantanea(self.trabajo)

        foto_a.registrar_herramienta("edit_file", ruta="spec.md", escritura=True)
        _tocar_distinto(self.trabajo / "spec.md", "v2\n")
        foto_b.registrar_herramienta("Bash", texto="ffmpeg -i in.mkv video.mp4", escritura=True, shell=True)
        (self.trabajo / "video.mp4").write_bytes(b"mp4")

        docs_a = foto_a.cerrar()
        docs_b = foto_b.cerrar()
        self.assertEqual([d["ruta"] for d in docs_a], ["spec.md"])
        self.assertEqual([d["ruta"] for d in docs_b], ["video.mp4"])


class TestDocumentosIntegracionServidor(Base):
    def setUp(self):
        super().setUp()
        self._claude_orig = servidor.CLAUDE
        self._agy_orig = servidor.AGY
        self._codex_orig = servidor.CODEX
        shutil.rmtree(servidor.TRABAJO, ignore_errors=True)
        servidor.TRABAJO.mkdir(parents=True, exist_ok=True)
        servidor.ADJUNTOS = servidor.TRABAJO / "adjuntos"

    def tearDown(self):
        servidor.CLAUDE = self._claude_orig
        servidor.AGY = self._agy_orig
        servidor.CODEX = self._codex_orig

    def _ndjson(self, cuerpo):
        return [json.loads(l) for l in cuerpo.decode("utf-8").splitlines() if l.strip()]

    def test_panel_documentos_js_se_sirve(self):
        estado, datos, r = self.pedir("GET", "/panel-documentos.js")
        self.assertEqual(estado, 200)
        self.assertTrue(r.getheader("Content-Type").startswith("text/javascript"))
        self.assertIn(b"ponerDocumentosEn", datos)

    def test_snapshot_de_turno_persiste_en_mensaje_y_reanudar(self):
        (servidor.TRABAJO / "existente.py").write_text("x = 1\n", encoding="utf-8")
        servidor.CLAUDE = programa_falso_py(
            "claude-docs",
            "import sys, time, json\nfrom pathlib import Path\n"
            "sys.stdin.read()\ntime.sleep(0.05)\n"
            "Path('existente.py').write_text('x = 1\\ny = 2\\n', encoding='utf-8')\n"
            "Path('plan.md').write_text('# Plan\\nHola\\n', encoding='utf-8')\n"
            "print(json.dumps({'type': 'result', 'result': 'Listo, creé plan.md y edité existente.py.'}))\n",
        )
        h = self.propias()
        conv = self.nueva(h, "crea plan.md y edita existente.py")
        estado, cuerpo, _ = self.responder(h, conv, "claude")
        self.assertEqual(estado, 200)

        eventos = self._ndjson(cuerpo)
        fin = eventos[-1]
        self.assertEqual(fin["t"], "fin")
        por_ruta = {d["ruta"]: d for d in fin["documentos"]}
        self.assertEqual(set(por_ruta), {"existente.py", "plan.md"})
        self.assertEqual(por_ruta["plan.md"]["estado"], "creado")
        self.assertEqual(por_ruta["existente.py"]["estado"], "modificado")
        self.assertEqual((por_ruta["existente.py"]["mas"], por_ruta["existente.py"]["menos"]), (1, 0))

        # Limpiar caché en memoria y comprobar que sobrevive en disco y /reanudar
        servidor.conversaciones.clear()
        estado, c_rean, _ = self.pedir("POST", "/reanudar", {"id": conv}, h)
        self.assertEqual(estado, 200)
        msg_ia = json.loads(c_rean)["historial"][-1]
        self.assertEqual({d["ruta"] for d in msg_ia["documentos"]}, {"existente.py", "plan.md"})

        # Consultar /documento con version y antes devueltos en el mensaje
        doc_mod = por_ruta["existente.py"]
        qs = urlencode({"ruta": doc_mod["ruta"], "version": doc_mod["version"], "antes": doc_mod["antes"]})
        estado, c_doc, _ = self.pedir("GET", "/documento?" + qs, cabeceras=h)
        self.assertEqual(estado, 200, c_doc)
        v = json.loads(c_doc)
        self.assertEqual(v["vista_tipo"], "codigo")
        self.assertIn("y = 2", v["texto"])
        self.assertTrue(v["diff"]["tiene_diff"])
        self.assertIn("+y = 2", v["diff"]["lineas"])

    def test_turno_que_edita_adjunto_restaura_original_y_guarda_en_archivos_modificados(self):
        h = self.propias()
        h_up = self.propias(**{"Content-Type": "application/octet-stream"})
        st, c_up, _ = self.pedir("POST", "/subir?nombre=contrato.txt", crudo=b"Clausula 1\nClausula 2\n", cabeceras=h_up)
        self.assertEqual(st, 200, c_up)
        nombre_adj = json.loads(c_up)["nombre"]

        servidor.CLAUDE = programa_falso_py(
            "claude-edit-adj",
            "import sys, time, json\nfrom pathlib import Path\n"
            "sys.stdin.read()\ntime.sleep(0.05)\n"
            f"Path({('adjuntos/' + nombre_adj)!r}).write_text('Clausula 1\\nClausula 2 revisada\\n', encoding='utf-8')\n"
            "print(json.dumps({'type': 'result', 'result': 'Adjunto revisado.'}))\n",
        )
        conv = self.nueva(h, "revisa el contrato")
        self.assertEqual(self.pedir("POST", "/ronda", {"ias": ["claude"], "conv": conv}, h)[0], 200)
        st_ev, c_ev, _ = self.pedir("GET", f"/ronda/eventos?conv={conv}&desde=0", cabeceras=h)
        self.assertEqual(st_ev, 200)
        fines = [e for e in self._ndjson(c_ev) if e["t"] == "fin"]
        self.assertEqual(len(fines), 1)
        [doc] = fines[0]["documentos"]

        self.assertEqual(doc["ruta"], "archivos modificados/contrato.txt")
        self.assertEqual(doc["adjunto_original"], f"adjuntos/{nombre_adj}")
        self.assertEqual((servidor.ADJUNTOS / nombre_adj).read_text(encoding="utf-8"), "Clausula 1\nClausula 2\n")
        self.assertEqual(
            (servidor.TRABAJO / "archivos modificados" / "contrato.txt").read_text(encoding="utf-8"),
            "Clausula 1\nClausula 2 revisada\n",
        )

        # Vista previa y diff vía HTTP
        qs = urlencode({"ruta": doc["ruta"], "version": doc["version"], "antes": doc["antes"]})
        st_d, c_d, _ = self.pedir("GET", "/documento?" + qs, cabeceras=h)
        self.assertEqual(st_d, 200, c_d)
        v = json.loads(c_d)
        self.assertTrue(v["diff"]["tiene_diff"])
        self.assertIn("-Clausula 2", v["diff"]["lineas"])
        self.assertIn("+Clausula 2 revisada", v["diff"]["lineas"])

    def test_openrouter_free_no_genera_documentos(self):
        h = self.propias()
        conv = self.nueva(h, "hola")

        def falso_ds(config, enviar, mensajes, marcha=None, proyecto=None):
            (servidor.TRABAJO / "aparecido.txt").write_text("no deberia contarse\n", encoding="utf-8")
            return "respuesta solo texto", None, "modelo-free"

        servidor.guardar_config({"consentimiento_terceros": True})   # M-2: sin consentimiento respondería 428
        with mock.patch.object(servidor, "responder_deepseek", side_effect=falso_ds):
            st, cuerpo, _ = self.responder(h, conv, "deepseek")
        self.assertEqual(st, 200)
        fin = self._ndjson(cuerpo)[-1]
        self.assertEqual(fin["documentos"], [])
        self.assertNotIn("documentos", servidor.leer_conversacion(conv)["mensajes"][-1])

    def test_endpoints_documento_seguridad_y_cabeceras(self):
        h = self.propias()
        (servidor.TRABAJO / "pagina.html").write_text("<h1>Hola</h1><script>alert(1)</script>", encoding="utf-8")
        (servidor.TRABAJO / "vector.svg").write_text("<svg><script>alert(1)</script></svg>", encoding="utf-8")
        (servidor.TRABAJO / "informe.pdf").write_bytes(b"%PDF-1.4\n%%EOF\n")
        (servidor.TRABAJO / "img.png").write_bytes(PNG)
        (servidor.TRABAJO / "datos.bin").write_bytes(b"\x00\x01\x02\x03")
        (servidor.TRABAJO / "adjuntos").mkdir(exist_ok=True)
        (servidor.TRABAJO / "adjuntos" / "1700000000_reporte.csv").write_bytes(b"a,b\n1,2\n")

        # /documento exige clave, origen y host válidos
        self.assertEqual(self.pedir("GET", "/documento?ruta=pagina.html")[0], 403)
        self.assertEqual(self.pedir("GET", "/documento?ruta=pagina.html", cabeceras=self.propias(Origin="http://127.0.0.1:9999"))[0], 403)
        self.assertEqual(self.pedir("GET", "/documento?ruta=pagina.html", cabeceras={"Host": f"malo.example:{self.puerto}"})[0], 403)

        # /documento JSON para CSV en adjuntos (vista previa de adjuntos del usuario)
        st, c, _ = self.pedir("GET", "/documento?ruta=" + quote("adjuntos/1700000000_reporte.csv"), cabeceras=h)
        self.assertEqual(st, 200)
        d = json.loads(c)
        self.assertEqual(d["vista_tipo"], "html_doc")
        self.assertIn("<table>", d["html_render"])

        # /documento/crudo y /documento/descargar rechazan cross-site y same-site
        for ruta in ("/documento/crudo?ruta=pagina.html", "/documento/descargar?ruta=pagina.html"):
            for sitio in ("cross-site", "same-site"):
                self.assertEqual(self.pedir("GET", ruta, cabeceras={"Sec-Fetch-Site": sitio})[0], 403, (ruta, sitio))

        # HTML y SVG se sirven con CSP sandbox estricta
        for nombre, ctype in (("pagina.html", "text/html"), ("vector.svg", "image/svg+xml")):
            st, _, r = self.pedir("GET", f"/documento/crudo?ruta={nombre}", cabeceras={"Sec-Fetch-Site": "same-origin"})
            self.assertEqual(st, 200, nombre)
            self.assertTrue(r.getheader("Content-Type").startswith(ctype), nombre)
            csp = r.getheader("Content-Security-Policy") or ""
            self.assertIn("sandbox", csp, nombre)
            self.assertIn("default-src 'none'", csp, nombre)
            self.assertIn("frame-ancestors 'self'", csp, nombre)
            self.assertEqual(r.getheader("X-Content-Type-Options"), "nosniff")

        # PDF se sirve como application/pdf con frame-ancestors 'self' (sin sandbox que rompa el visor)
        st, body, r = self.pedir("GET", "/documento/crudo?ruta=informe.pdf", cabeceras={"Sec-Fetch-Site": "same-origin"})
        self.assertEqual((st, body), (200, b"%PDF-1.4\n%%EOF\n"))
        self.assertEqual(r.getheader("Content-Type"), "application/pdf")
        self.assertEqual(r.getheader("Content-Security-Policy"), "frame-ancestors 'self'")

        # PNG se sirve como image/png
        st, body, r = self.pedir("GET", "/documento/crudo?ruta=img.png", cabeceras={"Sec-Fetch-Site": "same-origin"})
        self.assertEqual((st, body), (200, PNG))
        self.assertEqual(r.getheader("Content-Type"), "image/png")

        # Binario desconocido en /documento/crudo cae a descarga attachment
        st, body, r = self.pedir("GET", "/documento/crudo?ruta=datos.bin", cabeceras={"Sec-Fetch-Site": "same-origin"})
        self.assertEqual((st, body), (200, b"\x00\x01\x02\x03"))
        self.assertEqual(r.getheader("Content-Type"), "application/octet-stream")
        self.assertTrue((r.getheader("Content-Disposition") or "").startswith("attachment"))

        # /documento/descargar quita el prefijo numérico en Content-Disposition
        st, body, r = self.pedir("GET", "/documento/descargar?ruta=" + quote("adjuntos/1700000000_reporte.csv"),
                                 cabeceras={"Sec-Fetch-Site": "same-origin"})
        self.assertEqual((st, body), (200, b"a,b\n1,2\n"))
        self.assertIn("filename*=UTF-8''reporte.csv", r.getheader("Content-Disposition") or "")

    def test_endpoints_rechazan_traversal_ocultos_y_symlinks(self):
        h = self.propias()
        (servidor.TRABAJO / ".env").write_text("SECRET=1", encoding="utf-8")
        (servidor.TRABAJO / ".versiones" / "aabbcc").mkdir(parents=True)
        (servidor.TRABAJO / ".versiones" / "aabbcc" / "old.txt").write_text("viejo", encoding="utf-8")
        fuera = TMP / "secreto-fuera.txt"
        fuera.write_text("no leer", encoding="utf-8")
        with self.subTest(comprobacion="enlace simbolico"):
            try:
                (servidor.TRABAJO / "link-malo.txt").symlink_to(fuera, target_is_directory=fuera.is_dir())
            except OSError as exc:
                if getattr(exc, "winerror", None) != 1314:
                    raise
                self.skipTest("Windows no permite crear symlinks sin privilegio o Developer Mode")

        malas = [
            "../config.json",
            "../../etc/passwd",
            "/etc/passwd",
            "sub/../../servidor.py",
            ".env",
            ".versiones/aabbcc/old.txt",
            "link-malo.txt",
            "",
        ]
        for mala in malas:
            q = urlencode({"ruta": mala})
            self.assertEqual(self.pedir("GET", "/documento?" + q, cabeceras=h)[0], 404, ("/documento", mala))
            self.assertEqual(self.pedir("GET", "/documento/crudo?" + q, cabeceras={"Sec-Fetch-Site": "same-origin"})[0], 404, ("/documento/crudo", mala))
            self.assertEqual(self.pedir("GET", "/documento/descargar?" + q, cabeceras={"Sec-Fetch-Site": "same-origin"})[0], 404, ("/documento/descargar", mala))

    def test_endpoint_arbol_lista_limita_y_protege(self):
        h = self.propias()
        (servidor.TRABAJO / "readme.md").write_bytes(b"# Hola\n")
        (servidor.TRABAJO / "src").mkdir()
        (servidor.TRABAJO / "src" / "app.py").write_text("print(1)\n", encoding="utf-8")
        (servidor.TRABAJO / "src" / "sub").mkdir()
        (servidor.TRABAJO / "src" / "sub" / "n3.txt").write_text("nivel 3", encoding="utf-8")
        (servidor.TRABAJO / "src" / "sub" / "hondo").mkdir()
        (servidor.TRABAJO / "src" / "sub" / "hondo" / "n4.txt").write_text("nivel 4", encoding="utf-8")
        (servidor.TRABAJO / "vacia").mkdir()
        # Ignorados: ocultos, DIRS_IGNORADOS y symlinks
        (servidor.TRABAJO / ".env").write_text("SECRET=1", encoding="utf-8")
        (servidor.TRABAJO / ".git").mkdir()
        (servidor.TRABAJO / ".git" / "config").write_text("x", encoding="utf-8")
        (servidor.TRABAJO / "node_modules").mkdir()
        (servidor.TRABAJO / "node_modules" / "pkg.js").write_text("x", encoding="utf-8")
        fuera = TMP / "carpeta-fuera"
        fuera.mkdir(exist_ok=True)
        (fuera / "secreto.txt").write_text("no", encoding="utf-8")
        with self.subTest(comprobacion="enlace simbolico"):
            try:
                (servidor.TRABAJO / "link-dir").symlink_to(fuera, target_is_directory=fuera.is_dir())
            except OSError as exc:
                if getattr(exc, "winerror", None) != 1314:
                    raise
                self.skipTest("Windows no permite crear symlinks sin privilegio o Developer Mode")

        # Exige clave, origen y host válidos
        self.assertEqual(self.pedir("GET", "/documentos/arbol")[0], 403)
        self.assertEqual(self.pedir("GET", "/documentos/arbol", cabeceras=self.propias(Origin="http://127.0.0.1:9999"))[0], 403)

        # Árbol por defecto (profundidad=3): carpetas primero, archivos con tamaño, hondo marcado truncado
        st, cuerpo, _ = self.pedir("GET", "/documentos/arbol", cabeceras=h)
        self.assertEqual(st, 200, cuerpo)
        datos = json.loads(cuerpo)
        self.assertEqual(datos["raiz"], "")
        self.assertTrue(datos["truncado"])
        nombres = [n["nombre"] for n in datos["nodos"]]
        self.assertEqual(nombres, ["src", "vacia", "readme.md"])

        src = datos["nodos"][0]
        self.assertEqual((src["tipo"], src["tamano"], src["truncado"]), ("carpeta", None, False))
        vacia = datos["nodos"][1]
        self.assertEqual((vacia["tipo"], vacia["hijos"], vacia["truncado"]), ("carpeta", [], False))
        readme = datos["nodos"][2]
        self.assertEqual((readme["tipo"], readme["tamano"]), ("archivo", len("# Hola\n")))

        sub = next(n for n in src["hijos"] if n["nombre"] == "sub")
        hondo = next(n for n in sub["hijos"] if n["nombre"] == "hondo")
        self.assertTrue(hondo["truncado"])
        self.assertEqual(hondo["hijos"], [])

        # Expansión perezosa de una subcarpeta profunda
        st_sub, c_sub, _ = self.pedir("GET", "/documentos/arbol?ruta=" + quote("src/sub/hondo"), cabeceras=h)
        self.assertEqual(st_sub, 200)
        d_sub = json.loads(c_sub)
        self.assertEqual(d_sub["raiz"], "src/sub/hondo")
        self.assertFalse(d_sub["truncado"])
        self.assertEqual(d_sub["nodos"], [{"nombre": "n4.txt", "ruta": "src/sub/hondo/n4.txt", "tipo": "archivo", "tamano": 7}])

        # Límite de max_nodos
        st_lim, c_lim, _ = self.pedir("GET", "/documentos/arbol?max_nodos=2", cabeceras=h)
        self.assertEqual(st_lim, 200)
        d_lim = json.loads(c_lim)
        self.assertEqual(d_lim["total_nodos"], 2)
        self.assertTrue(d_lim["truncado"])

        # Parámetros inválidos -> 400
        self.assertEqual(self.pedir("GET", "/documentos/arbol?profundidad=abc", cabeceras=h)[0], 400)

        # Rutas peligrosas o inexistentes -> 404
        for mala in ("../", "/etc", ".git", "node_modules", "link-dir", "readme.md", "no-existe"):
            st_m, _, _ = self.pedir("GET", "/documentos/arbol?" + urlencode({"ruta": mala}), cabeceras=h)
            self.assertEqual(st_m, 404, mala)

    def test_turnos_concurrentes_en_servidor_no_mezclan_documentos(self):
        h = self.propias()
        servidor.guardar_config({**servidor.leer_config(), "recursos": "sin_limites"})
        marca = TMP / "codex-listo-concurrente"
        marca.unlink(missing_ok=True)

        servidor.CODEX = programa_falso_py(
            "codex-concurrente",
            "import sys, time, json\nfrom pathlib import Path\n"
            "sys.stdin.read()\n"
            "time.sleep(0.05)\n"
            "Path('Demo_Parley.mp4').write_bytes(b'mp4')\n"
            f"Path({str(marca)!r}).write_text('ok', encoding='utf-8')\n"
            "print(json.dumps({'type': 'item.completed', 'item': {'id': 'c1', 'type': 'command_execution', 'command': 'ffmpeg -i Demo_Parley.mkv Demo_Parley.mp4'}}), flush=True)\n"
            "print(json.dumps({'type': 'item.completed', 'item': {'id': 'm1', 'type': 'agent_message', 'text': 'Convertido Demo_Parley.mp4'}}), flush=True)\n",
        )
        servidor.AGY = programa_falso_py(
            "agy-concurrente",
            "import sys, time, json\nfrom pathlib import Path\n"
            "sys.stdin.readline()\n"
            "print(json.dumps({'event': 'step_update', 'step_update': {'step_type': 'tool', 'step_index': 0, 'tool_name': 'read_file', 'tool_info': {'parameters': {'Path': 'notas.txt'}}}}), flush=True)\n"
            f"t0 = time.monotonic()\nwhile not Path({str(marca)!r}).exists() and time.monotonic() - t0 < 5:\n    time.sleep(0.02)\n"
            "time.sleep(0.05)\n"
            "print(json.dumps({'event': 'step_update', 'step_update': {'step_type': 'agent_response', 'text_delta': 'Respuesta Gemini'}}), flush=True)\n"
            "print(json.dumps({'event': 'result', 'result': {'status': 'SUCCESS'}}), flush=True)\n",
        )

        conv_gemini = self.nueva(h, "chat gemini")
        conv_codex = self.nueva(h, "chat codex")
        self.assertEqual(self.pedir("POST", "/ronda", {"ias": ["gemini"], "conv": conv_gemini}, h)[0], 200)
        self.assertEqual(self.pedir("POST", "/ronda", {"ias": ["codex"], "conv": conv_codex}, h)[0], 200)

        st_g, ev_g, _ = self.pedir("GET", f"/ronda/eventos?conv={conv_gemini}&desde=0", cabeceras=h)
        st_c, ev_c, _ = self.pedir("GET", f"/ronda/eventos?conv={conv_codex}&desde=0", cabeceras=h)
        self.assertEqual(st_g, 200)
        self.assertEqual(st_c, 200)

        fin_g = [e for e in self._ndjson(ev_g) if e["t"] == "fin"][0]
        fin_c = [e for e in self._ndjson(ev_c) if e["t"] == "fin"][0]
        self.assertEqual(fin_g["documentos"], [])
        self.assertEqual([d["ruta"] for d in fin_c["documentos"]], ["Demo_Parley.mp4"])


if __name__ == "__main__":
    unittest.main()
