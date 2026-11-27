import html
import io
import sys
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import extractores  # noqa: E402


def _crear_zip(archivos: dict[str, str | bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for nombre, contenido in archivos.items():
            zf.writestr(nombre, contenido.encode("utf-8") if isinstance(contenido, str) else contenido)
    return buf.getvalue()


def _hacer_docx(body_xml: str, styles_xml: str | None = None) -> bytes:
    archivos = {
        "word/document.xml": (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            f"<w:body>{body_xml}</w:body></w:document>"
        )
    }
    if styles_xml is not None:
        archivos["word/styles.xml"] = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            f"{styles_xml}</w:styles>"
        )
    return _crear_zip(archivos)


def _hacer_xlsx(hojas: dict[str, str], shared_strings: list[str] | None = None, con_workbook: bool = True) -> bytes:
    archivos: dict[str, str] = {}
    if shared_strings is not None:
        sis = "".join(f"<si><t>{html.escape(s)}</t></si>" for s in shared_strings)
        archivos["xl/sharedStrings.xml"] = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            f'<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">{sis}</sst>'
        )
    sheets_xml = []
    rels_xml = []
    for idx, (nombre, rows_xml) in enumerate(hojas.items(), 1):
        ruta = f"worksheets/sheet{idx}.xml"
        archivos[f"xl/{ruta}"] = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            f"<sheetData>{rows_xml}</sheetData></worksheet>"
        )
        sheets_xml.append(f'<sheet name="{html.escape(nombre, quote=True)}" sheetId="{idx}" r:id="rId{idx}"/>')
        rels_xml.append(f'<Relationship Id="rId{idx}" Target="{ruta}"/>')
    if con_workbook:
        archivos["xl/workbook.xml"] = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            f"<sheets>{''.join(sheets_xml)}</sheets></workbook>"
        )
        archivos["xl/_rels/workbook.xml.rels"] = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f"{''.join(rels_xml)}</Relationships>"
        )
    return _crear_zip(archivos)


def _hacer_pptx(slides: dict[str, list[str]], orden: list[str] | None = None) -> bytes:
    archivos: dict[str, str] = {}
    for nombre, parrafos in slides.items():
        ps = "".join(f"<a:p><a:r><a:t>{html.escape(p)}</a:t></a:r></a:p>" for p in parrafos)
        archivos[f"ppt/slides/{nombre}"] = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
            'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
            f"<p:cSld><p:spTree><p:sp><p:txBody>{ps}</p:txBody></p:sp></p:spTree></p:cSld></p:sld>"
        )
    if orden is not None:
        sld_ids = []
        rels = []
        for idx, nombre in enumerate(orden, 1):
            sld_ids.append(f'<p:sldId id="{255 + idx}" r:id="rId{idx}"/>')
            rels.append(f'<Relationship Id="rId{idx}" Target="slides/{nombre}"/>')
        archivos["ppt/presentation.xml"] = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<p:presentation xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            f"<p:sldIdLst>{''.join(sld_ids)}</p:sldIdLst></p:presentation>"
        )
        archivos["ppt/_rels/presentation.xml.rels"] = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f"{''.join(rels)}</Relationships>"
        )
    return _crear_zip(archivos)


class TestDocx(unittest.TestCase):
    def test_headings_formato_listas_tablas_y_escape_xss(self):
        styles = (
            '<w:style w:styleId="T1"><w:name w:val="Título 1"/></w:style>'
            '<w:style w:styleId="Sub"><w:name w:val="Subtitle"/></w:style>'
        )
        body = (
            '<w:p><w:pPr><w:pStyle w:val="T1"/></w:pPr><w:r><w:t>Informe &lt;2026&gt;</w:t></w:r></w:p>'
            '<w:p><w:pPr><w:pStyle w:val="Sub"/></w:pPr><w:r><w:t>Resumen</w:t></w:r></w:p>'
            '<w:p>'
            '  <w:r><w:rPr><w:b/><w:i/><w:u w:val="single"/></w:rPr><w:t>Importante</w:t></w:r>'
            '  <w:r><w:rPr><w:b w:val="0"/><w:i w:val="false"/><w:u w:val="none"/></w:rPr><w:t> normal</w:t></w:r>'
            '  <w:del><w:r><w:delText>borrado</w:delText></w:r></w:del>'
            '  <w:ins><w:r><w:t> &lt;script&gt;alert(1)&lt;/script&gt;</w:t></w:r></w:ins>'
            '</w:p>'
            '<w:p><w:pPr><w:numPr><w:numId w:val="1"/></w:numPr></w:pPr><w:r><w:t>Uno</w:t></w:r></w:p>'
            '<w:p><w:pPr><w:numPr><w:numId w:val="1"/></w:numPr></w:pPr><w:r><w:t>Dos</w:t></w:r></w:p>'
            '<w:tbl>'
            '  <w:tr><w:tc><w:p><w:r><w:t>Col A</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>Col B</w:t></w:r></w:p></w:tc></w:tr>'
            '  <w:tr><w:tc><w:p><w:r><w:t>10</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>20</w:t></w:r></w:p></w:tc></w:tr>'
            '</w:tbl>'
        )
        txt, h = extractores.extraer_docx(_hacer_docx(body, styles))

        self.assertIn("# Informe <2026>", txt)
        self.assertIn("## Resumen", txt)
        self.assertIn("- Uno", txt)
        self.assertIn("- Dos", txt)
        self.assertIn("Col A | Col B", txt)
        self.assertIn("10 | 20", txt)
        self.assertNotIn("borrado", txt)

        self.assertIn("<h1>Informe &lt;2026&gt;</h1>", h)
        self.assertIn("<h2>Resumen</h2>", h)
        self.assertIn("<strong><em><u>Importante</u></em></strong> normal", h)
        self.assertNotIn("<script>", h)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", h)
        self.assertIn("<ul><li>Uno</li><li>Dos</li></ul>", h)
        self.assertIn("<thead><tr><th>Col A</th><th>Col B</th></tr></thead>", h)
        self.assertIn("<tbody><tr><td>10</td><td>20</td></tr></tbody>", h)

    def test_docx_vacio_y_corrupto(self):
        txt, h = extractores.extraer_docx(_hacer_docx(""))
        self.assertEqual(txt, "")
        self.assertIn("Sin texto visible", h)

        info = extractores.extraer_contenido("malo.docx", b"no es un zip")
        self.assertEqual(info["vista_tipo"], "binario")
        self.assertFalse(info["previsualizable"])


class TestXlsx(unittest.TestCase):
    def test_shared_strings_inline_bool_y_columnas_dispersas(self):
        rows = (
            '<row r="1">'
            '  <c r="A1" t="s"><v>0</v></c>'
            '  <c r="B1" t="inlineStr"><is><t>Monto</t></is></c>'
            '  <c r="D1" t="s"><v>1</v></c>'
            '</row>'
            '<row r="2">'
            '  <c r="A2" t="inlineStr"><is><t>&lt;b&gt;Item&lt;/b&gt;</t></is></c>'
            '  <c r="B2"><v>42.5</v></c>'
            '  <c r="D2" t="b"><v>1</v></c>'
            '</row>'
        )
        crudo = _hacer_xlsx({"Ventas <Q1>": rows}, shared_strings=["Producto", "Activo"])
        txt, h = extractores.extraer_xlsx(crudo)

        self.assertIn("=== Ventas <Q1> ===", txt)
        # Columna C debe conservarse vacía entre B y D
        self.assertIn("Producto\tMonto\t\tActivo", txt)
        self.assertIn("<b>Item</b>\t42.5\t\tTRUE", txt)
        self.assertIn("<h4>Ventas &lt;Q1&gt;</h4>", h)
        self.assertIn("<th>Producto</th><th>Monto</th><th></th><th>Activo</th>", h)
        self.assertIn("<td>&lt;b&gt;Item&lt;/b&gt;</td><td>42.5</td><td></td><td>TRUE</td>", h)

    def test_xlsx_sin_workbook_usa_orden_numerico(self):
        hojas = {f"h{i}": f'<row r="1"><c r="A1" t="inlineStr"><is><t>H{i}</t></is></c></row>' for i in range(1, 12)}
        crudo = _hacer_xlsx(hojas, con_workbook=False)
        txt, _ = extractores.extraer_xlsx(crudo)
        # sheet2 debe aparecer antes que sheet10 y se respetan como máximo MAX_XLSX_HOJAS (10)
        self.assertLess(txt.index("=== sheet2 ==="), txt.index("=== sheet10 ==="))
        self.assertNotIn("=== sheet11 ===", txt)


class TestPptx(unittest.TestCase):
    def test_pptx_respeta_orden_de_presentacion_y_escapa_html(self):
        slides = {
            "slide1.xml": ["Primera", "<b>detalle</b>"],
            "slide2.xml": ["Segunda"],
            "slide10.xml": ["Décima"],
        }
        # En presentation.xml la slide2 va antes que slide1
        crudo = _hacer_pptx(slides, orden=["slide2.xml", "slide1.xml", "slide10.xml"])
        txt, h = extractores.extraer_pptx(crudo)

        self.assertLess(txt.index("Segunda"), txt.index("Primera"))
        self.assertLess(txt.index("Primera"), txt.index("Décima"))
        self.assertIn("&lt;b&gt;detalle&lt;/b&gt;", h)
        self.assertNotIn("<b>detalle</b>", h)

    def test_pptx_fallback_orden_numerico(self):
        slides = {"slide1.xml": ["Uno"], "slide2.xml": ["Dos"], "slide10.xml": ["Diez"]}
        crudo = _hacer_pptx(slides, orden=None)
        txt, _ = extractores.extraer_pptx(crudo)
        self.assertLess(txt.index("Dos"), txt.index("Diez"))


class TestCsvYContenido(unittest.TestCase):
    def test_csv_punto_y_coma_y_tsv(self):
        h_csv = extractores.extraer_csv("nombre;nota\nAna;<10>\n")
        self.assertIn("<th>nombre</th><th>nota</th>", h_csv)
        self.assertIn("<td>Ana</td><td>&lt;10&gt;</td>", h_csv)

        h_tsv = extractores.extraer_csv("a\tb\n1\t2\n", es_tsv=True)
        self.assertIn("<th>a</th><th>b</th>", h_tsv)
        self.assertIn("<td>1</td><td>2</td>", h_tsv)

        self.assertIn("Tabla vacía", extractores.extraer_csv(""))

    def test_extraer_contenido_por_tipo(self):
        self.assertEqual(extractores.extraer_contenido("doc.pdf", b"%PDF-1.7")["vista_tipo"], "pdf")
        self.assertEqual(extractores.extraer_contenido("foto.webp", b"RIFF")["vista_tipo"], "imagen")
        self.assertEqual(extractores.extraer_contenido("guia.md", b"# Hola")["vista_tipo"], "markdown")
        self.assertEqual(extractores.extraer_contenido("vista.html", b"<p>hi</p>")["vista_tipo"], "html")
        self.assertEqual(extractores.extraer_contenido("icono.svg", b"<svg/>")["vista_tipo"], "svg")

        j = extractores.extraer_contenido("datos.json", b'{"a":1}')
        self.assertEqual(j["vista_tipo"], "codigo")
        self.assertIn('\n  "a": 1\n', j["texto"])

        c = extractores.extraer_contenido("tabla.csv", b"x,y\n1,2\n")
        self.assertEqual(c["vista_tipo"], "html_doc")
        self.assertIn("<table>", c["html_render"])

        binario = extractores.extraer_contenido("app.bin", b"\x00\x01\x02\x03")
        self.assertEqual(binario["vista_tipo"], "binario")
        self.assertFalse(binario["previsualizable"])
        self.assertIsNone(extractores.texto_para_diff("app.bin", b"\x00\x01"))

    def test_proteccion_zip_bomb(self):
        import struct

        grande = "A" * 2048
        crudo = _hacer_docx(f"<w:p><w:r><w:t>{grande}</w:t></w:r></w:p>")
        orig = extractores.MAX_XML_BYTES
        orig_total = extractores.MAX_OFFICE_TOTAL_BYTES
        try:
            extractores.MAX_XML_BYTES = 512
            info = extractores.extraer_contenido("bomba.docx", crudo)
            self.assertEqual(info["vista_tipo"], "binario")
            self.assertFalse(info["previsualizable"])

            # Cabecera file_size falsificada a 10 bytes: debe cortarse igual al leer el flujo real
            cuerpo_grande = "".join(f"<w:p><w:r><w:t>linea-{i:05d}-{'A' * 30}</w:t></w:r></w:p>" for i in range(2500))
            falso = bytearray(_hacer_docx(cuerpo_grande))
            lfh = falso.index(b"PK\x03\x04")
            cdh = falso.index(b"PK\x01\x02")
            falso[lfh + 22:lfh + 26] = struct.pack("<I", 10)
            falso[cdh + 24:cdh + 28] = struct.pack("<I", 10)
            with zipfile.ZipFile(io.BytesIO(falso)) as zf:
                self.assertEqual(zf.getinfo("word/document.xml").file_size, 10)
                with self.assertRaises((ValueError, zipfile.BadZipFile)):
                    extractores._leer_zip_xml(zf, "word/document.xml")
            info_falso = extractores.extraer_contenido("bomba_falsa.docx", bytes(falso))
            self.assertEqual(info_falso["vista_tipo"], "binario")

            # Límite acumulado entre varias diapositivas que por separado caben en MAX_XML_BYTES
            extractores.MAX_XML_BYTES = 1024
            extractores.MAX_OFFICE_TOTAL_BYTES = 900
            slides = {f"slide{i}.xml": ["X" * 300] for i in range(1, 5)}
            info_acum = extractores.extraer_contenido("acum.pptx", _hacer_pptx(slides))
            self.assertEqual(info_acum["vista_tipo"], "binario")
        finally:
            extractores.MAX_XML_BYTES = orig
            extractores.MAX_OFFICE_TOTAL_BYTES = orig_total


class TestDiff(unittest.TestCase):
    def test_diff_basico_y_docx_semantico(self):
        d1 = _hacer_docx("<w:p><w:r><w:t>Versión 1</w:t></w:r></w:p>")
        d2 = _hacer_docx("<w:p><w:r><w:t>Versión 2</w:t></w:r></w:p>")
        t1 = extractores.texto_para_diff("tesis.docx", d1)
        t2 = extractores.texto_para_diff("tesis.docx", d2)
        res = extractores.calcular_diff("tesis.docx", t1, t2)

        self.assertTrue(res["tiene_diff"])
        self.assertEqual(res["mas"], 1)
        self.assertEqual(res["menos"], 1)
        self.assertFalse(res["recortado"])
        self.assertIn("-Versión 1", res["lineas"])
        self.assertIn("+Versión 2", res["lineas"])

    def test_diff_sin_cambios_binario_y_recorte(self):
        sin = extractores.calcular_diff("a.py", "x = 1\n", "x = 1\n")
        self.assertFalse(sin["tiene_diff"])
        self.assertEqual((sin["mas"], sin["menos"]), (0, 0))

        nulo = extractores.calcular_diff("a.bin", None, "algo")
        self.assertFalse(nulo["tiene_diff"])
        self.assertIsNone(nulo["mas"])

        mucho = "\n".join(f"linea {i}" for i in range(100))
        rec = extractores.calcular_diff("grande.txt", "", mucho, max_lineas=10)
        self.assertTrue(rec["recortado"])
        self.assertEqual(rec["mas"], 100)
        self.assertEqual(len(rec["lineas"]), 11)
        self.assertIn("recortado", rec["lineas"][-1])


if __name__ == "__main__":
    unittest.main()
