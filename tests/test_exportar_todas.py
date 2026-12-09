"""Pruebas para exportar todas las conversaciones en Markdown o JSON."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_servidor import Base, servidor  # noqa: E402


class ExportarTodas(Base):
    def test_exportar_todas_markdown_y_defecto(self):
        h = self.propias()
        a = self.nueva(h, "Primer mensaje")
        b = self.nueva(h, "Segundo mensaje")
        self.pedir("POST", "/renombrar-conversacion", {"id": a, "titulo": "Plan: v2/final"}, h)
        self.pedir("POST", "/renombrar-conversacion", {"id": b, "titulo": "Notas rápidas"}, h)
        servidor.conversaciones[a]["mensajes"][0]["archivos"] = ["adjunto.txt"]

        for payload in ({"formato": "md"}, {}):
            with self.subTest(payload=payload):
                estado, cuerpo, _ = self.pedir("POST", "/exportar-todas", payload, h)
                self.assertEqual(estado, 200)
                d = json.loads(cuerpo)
                self.assertRegex(d["nombre"], r"^parley-conversaciones-\d{8}\.md$")
                self.assertEqual(d["total"], 2)
                self.assertIn("# Plan: v2/final", d["contenido"])
                self.assertIn("Primer mensaje", d["contenido"])
                self.assertIn("Segundo mensaje", d["contenido"])
                self.assertIn("Adjuntos: `adjunto.txt`", d["contenido"])
                self.assertIn("\n\n---\n\n", d["contenido"])

    def test_exportar_todas_json(self):
        h = self.propias()
        a = self.nueva(h, "Hola uno")
        b = self.nueva(h, "Hola dos")
        estado, cuerpo, _ = self.pedir("POST", "/exportar-todas", {"formato": "json"}, h)
        self.assertEqual(estado, 200)
        d = json.loads(cuerpo)
        self.assertRegex(d["nombre"], r"^parley-conversaciones-\d{8}\.json$")
        self.assertEqual(d["total"], 2)
        lista = json.loads(d["contenido"])
        self.assertEqual(len(lista), 2)
        self.assertEqual({item["id"] for item in lista}, {a, b})
        textos = {m["texto"] for item in lista for m in item["mensajes"]}
        self.assertEqual(textos, {"Hola uno", "Hola dos"})

    def test_omite_vacias_y_404_sin_mensajes(self):
        h = self.propias()
        self.assertEqual(self.pedir("POST", "/exportar-todas", {"formato": "md"}, h)[0], 404)

        a = self.nueva(h, "Conversación real")
        carpeta = servidor.carpeta_conversaciones()
        carpeta.mkdir(parents=True, exist_ok=True)
        (carpeta / "1700000000999.json").write_text(json.dumps({
            "id": "1700000000999",
            "titulo": "Vacía",
            "creada": 1700000000,
            "actualizada": 1700000000,
            "mensajes": [],
        }), encoding="utf-8")

        estado, cuerpo, _ = self.pedir("POST", "/exportar-todas", {"formato": "md"}, h)
        self.assertEqual(estado, 200)
        d = json.loads(cuerpo)
        self.assertEqual(d["total"], 1)
        self.assertIn("Conversación real", d["contenido"])
        self.assertNotIn("Vacía", d["contenido"])
        self.assertIn(a, servidor.conversaciones)

    def test_validacion_y_token(self):
        h = self.propias()
        self.nueva(h, "Algo")
        for fmt in ("exe", "pdf"):
            with self.subTest(formato=fmt):
                self.assertEqual(self.pedir("POST", "/exportar-todas", {"formato": fmt}, h)[0], 400)
        self.assertEqual(self.pedir("POST", "/exportar-todas", {"formato": "md"}, {})[0], 403)
