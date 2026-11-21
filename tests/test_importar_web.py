"""Importar chats y proyectos de claude.ai desde su exportación oficial."""

import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import importar_web  # noqa: E402

PROYECTOS = [
    {"uuid": "p-tienda", "name": "Tienda online", "description": "Mi e-commerce",
     "prompt_template": "Responde siempre con ejemplos en Django.",
     "docs": [{"uuid": "d1", "filename": "requisitos.md", "content": "# Requisitos\nPagos con Yape."},
              {"uuid": "d2", "filename": "../../../etc/trampa", "content": "no debe salir de la carpeta"}]},
    {"uuid": "p-vacio", "name": "Vacío", "description": "", "prompt_template": "", "docs": []},
]


def mensaje(sender, texto, **extra):
    return {"uuid": texto[:8], "sender": sender, "text": texto,
            "content": [{"type": "thinking", "thinking": "pensando en secreto"}, {"type": "text", "text": texto}],
            "created_at": "2026-10-01T10:00:00Z", **extra}


CONVERSACIONES = [
    {"uuid": "c-login", "name": "Login de la tienda", "created_at": "2026-10-01T10:00:00Z",
     "updated_at": "2026-10-02T10:00:00Z", "project_uuid": "p-tienda",
     "chat_messages": [mensaje("human", "¿Cómo hago el login?",
                               attachments=[{"file_name": "boceto.txt", "extracted_content": "..."}]),
                       mensaje("assistant", "Usa django.contrib.auth."),
                       mensaje("assistant", "Y añade CSRF.")]},
    {"uuid": "c-suelta", "name": "", "created_at": "2026-09-01T10:00:00.123456+00:00",
     "updated_at": "2026-09-01T11:00:00Z",
     "chat_messages": [mensaje("human", "Receta de ceviche"), mensaje("assistant", "Pescado, limón, ají.")]},
    {"uuid": "c-vacia", "name": "Sin respuesta", "created_at": "2026-09-05T10:00:00Z",
     "chat_messages": [mensaje("human", "hola")]},
]


class Importar(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="chat-ias-web-"))
        self.zip = self.tmp / "data-2026-11-20.zip"
        with zipfile.ZipFile(self.zip, "w") as z:
            z.writestr("data-2026-11-20/conversations.json", json.dumps(CONVERSACIONES))
            z.writestr("data-2026-11-20/projects.json", json.dumps(PROYECTOS))
            z.writestr("data-2026-11-20/users.json", "[]")
        self.destino, self.trabajo = self.tmp / "conversaciones", self.tmp / "trabajo"

    def importar(self, **kw):
        return importar_web.importar(self.zip, self.destino, self.trabajo, avisar=lambda *_: None, **kw)

    def guardadas(self):
        return {d["titulo"]: d for d in (json.loads(f.read_text()) for f in self.destino.glob("*.json"))}

    def test_importa_chats_con_su_proyecto_y_salta_los_vacios(self):
        r = self.importar()
        self.assertEqual((r["importadas"], r["con_proyecto"], r["vacias"]), (2, 1, 1))
        g = self.guardadas()
        login = g["Login de la tienda"]
        self.assertEqual(login["proyecto"], "Tienda online")
        self.assertEqual([m["autor"] for m in login["mensajes"]], ["Tú", "Claude"], "las respuestas seguidas se juntan")
        self.assertIn("Y añade CSRF.", login["mensajes"][1]["texto"])
        self.assertIn("📎 Adjunto en claude.ai: boceto.txt", login["mensajes"][0]["texto"])
        self.assertNotIn("pensando en secreto", json.dumps(g))
        suelta = g["Receta de ceviche"]     # sin nombre: título = primer mensaje
        self.assertNotIn("proyecto", suelta)
        self.assertNotIn("titulo_fijo", suelta, "sin nombre en claude.ai, el título sigue al primer mensaje")
        self.assertEqual(login["titulo_fijo"], "Login de la tienda")
        self.assertEqual(suelta["importada_de"], "claude.ai:c-suelta")
        self.assertTrue(importar_web.MARCA in login and str(int(login["creada"] * 1000)) == login["id"])

    def test_repetirlo_no_duplica(self):
        self.importar()
        r = self.importar()
        self.assertEqual((r["importadas"], r["ya_estaban"]), (0, 2))
        self.assertEqual(len(list(self.destino.glob("*.json"))), 2)

    def test_guarda_instrucciones_y_documentos_sin_salirse_de_la_carpeta(self):
        r = self.importar()
        self.assertEqual(r["proyectos_guardados"], 1, "el proyecto vacío no crea carpeta")
        carpeta = self.trabajo / "proyectos-claude" / "Tienda online"
        self.assertIn("Responde siempre con ejemplos en Django.", (carpeta / "INSTRUCCIONES.md").read_text())
        self.assertIn("Pagos con Yape", (carpeta / "documentos" / "requisitos.md").read_text())
        todos = [p for p in self.tmp.rglob("*") if p.is_file()]
        self.assertTrue(all(p.resolve().is_relative_to(self.tmp.resolve()) for p in todos))
        self.assertEqual((carpeta / "documentos" / "trampa").read_text(), "no debe salir de la carpeta")
        self.assertFalse((self.trabajo / "proyectos-claude" / "Vacío").exists())

    def test_simular_no_escribe_nada(self):
        r = self.importar(simular=True)
        self.assertEqual(r["importadas"], 2)
        self.assertFalse(self.destino.exists() or self.trabajo.exists())

    def test_tambien_vale_la_carpeta_descomprimida_y_el_proyecto_como_objeto(self):
        carpeta = self.tmp / "descomprimida"
        carpeta.mkdir()
        conv = dict(CONVERSACIONES[1], project={"uuid": "x", "name": "Cocina"})
        (carpeta / "conversations.json").write_text(json.dumps([conv]))
        importar_web.importar(carpeta, self.destino, self.trabajo, avisar=lambda *_: None)
        self.assertEqual(self.guardadas()["Receta de ceviche"]["proyecto"], "Cocina")

    def partes(self):
        """Exportación nueva (manifiesto): un ZIP por categoría, un JSON por elemento."""
        conv, proj = self.tmp / "conversations-000.zip", self.tmp / "projects-000.zip"
        with zipfile.ZipFile(conv, "w") as z:
            for c in CONVERSACIONES:
                z.writestr(f"conversations/{c['uuid']}.json", json.dumps(c))
        with zipfile.ZipFile(proj, "w") as z:
            for p in PROYECTOS:
                z.writestr(f"projects/{p['uuid']}.json", json.dumps(p))
        return conv, proj

    def test_exportacion_por_partes_con_un_json_por_elemento(self):
        conv, proj = self.partes()
        r = importar_web.importar([conv, proj], self.destino, self.trabajo, avisar=lambda *_: None)
        self.assertEqual((r["importadas"], r["con_proyecto"], r["proyectos_guardados"]), (2, 1, 1))
        self.assertEqual(self.guardadas()["Login de la tienda"]["proyecto"], "Tienda online")

    def test_solo_proyectos_y_luego_las_conversaciones(self):
        conv, proj = self.partes()
        r = importar_web.importar([proj], self.destino, self.trabajo, avisar=lambda *_: None)
        self.assertEqual((r["importadas"], r["proyectos"], r["sin_conversaciones"], r["proyectos_guardados"]), (0, 2, True, 1))
        r = importar_web.importar([conv, proj], self.destino, self.trabajo, avisar=lambda *_: None)
        self.assertEqual((r["importadas"], r["sin_conversaciones"]), (2, False))

    def test_un_zip_que_no_es_de_claude_da_un_error_claro(self):
        otro = self.tmp / "otro.zip"
        with zipfile.ZipFile(otro, "w") as z:
            z.writestr("hola.txt", "nada")
        with self.assertRaises(importar_web.ErrorExportacion):
            importar_web.importar(otro, self.destino, self.trabajo, avisar=lambda *_: None)
        roto = self.tmp / "roto.zip"
        roto.write_bytes(b"esto no es un zip")
        with self.assertRaises(importar_web.ErrorExportacion):
            importar_web.importar(roto, self.destino, self.trabajo, avisar=lambda *_: None)


if __name__ == "__main__":
    unittest.main()
