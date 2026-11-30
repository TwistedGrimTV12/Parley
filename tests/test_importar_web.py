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
        self.escribir_zip()
        self.destino, self.trabajo = self.tmp / "conversaciones", self.tmp / "trabajo"

    def escribir_zip(self):
        with zipfile.ZipFile(self.zip, "w") as z:
            z.writestr("data-2026-11-20/conversations.json", json.dumps(CONVERSACIONES))
            z.writestr("data-2026-11-20/projects.json", json.dumps(PROYECTOS))
            z.writestr("data-2026-11-20/users.json", "[]")

    def importar(self, **kw):
        return importar_web.importar(self.zip, self.destino, self.trabajo, avisar=lambda *_: None, **kw)

    def guardadas(self):
        return {d["titulo"]: d for d in (json.loads(f.read_text(encoding="utf-8")) for f in self.destino.glob("*.json"))}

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
        self.assertIn("Responde siempre con ejemplos en Django.", (carpeta / "INSTRUCCIONES.md").read_text(encoding="utf-8"))
        self.assertIn("Pagos con Yape", (carpeta / "documentos" / "requisitos.md").read_text(encoding="utf-8"))
        todos = [p for p in self.tmp.rglob("*") if p.is_file()]
        self.assertTrue(all(p.resolve().is_relative_to(self.tmp.resolve()) for p in todos))
        self.assertEqual((carpeta / "documentos" / "trampa").read_text(encoding="utf-8"), "no debe salir de la carpeta")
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

    def test_el_proyecto_se_deduce_de_las_memorias_que_ve_el_chat(self):
        def con_memoria(uuid, *rutas):
            listado = "\n".join(rutas)
            bloque = {"type": "injected_prompt_block",
                      "prompt": f"<system-reminder><user_memory_snapshot><memory_listing>\n{listado}\n</memory_listing>"}
            return {"uuid": uuid, "name": uuid, "created_at": "2026-11-01T10:00:00Z", "chat_messages": [
                {"sender": "human", "text": "hola", "content": [bloque, {"type": "text", "text": "hola"}]},
                {"sender": "assistant", "text": "hola!"}]}
        convs = [con_memoria("en-tienda", "/profile.md", "/projects/p-tienda/a.md", "/projects/p-tienda/b.md"),
                 con_memoria("suelto", "/profile.md", "/projects/p-tienda/a.md", "/projects/p-vacio/c.md"),
                 con_memoria("sin-pistas", "/profile.md", "/areas/x.md")]
        carpeta = self.tmp / "memorias"
        carpeta.mkdir()
        (carpeta / "conversations.json").write_text(json.dumps(convs))
        (carpeta / "projects.json").write_text(json.dumps(PROYECTOS))
        importar_web.importar(carpeta, self.destino, self.trabajo, avisar=lambda *_: None)
        g = self.guardadas()
        self.assertEqual(g["en-tienda"].get("proyecto"), "Tienda online")
        self.assertNotIn("proyecto", g["suelto"], "ve varios proyectos: es un chat suelto")
        self.assertNotIn("proyecto", g["sin-pistas"])

    def test_si_editaste_un_mensaje_solo_queda_la_rama_actual(self):
        raiz = "00000000-0000-4000-8000-000000000000"
        m = lambda u, padre, sender, texto, hora: {"uuid": u, "parent_message_uuid": padre, "sender": sender,
                                                    "text": texto, "created_at": f"2026-11-01T10:{hora}:00Z"}
        conv = {"uuid": "ramas", "name": "Ramas", "created_at": "2026-11-01T10:00:00Z", "chat_messages": [
            m("a", raiz, "human", "pregunta vieja", "00"), m("b", "a", "assistant", "respuesta vieja", "01"),
            m("c", raiz, "human", "pregunta editada", "05"), m("d", "c", "assistant", "respuesta nueva", "06"),
            m("e", "d", "human", "sigo", "07"), m("f", "e", "assistant", "fin", "08")]}
        carpeta = self.tmp / "ramas"
        carpeta.mkdir()
        (carpeta / "conversations.json").write_text(json.dumps([conv]))
        importar_web.importar(carpeta, self.destino, self.trabajo, avisar=lambda *_: None)
        self.assertEqual([x["texto"] for x in self.guardadas()["Ramas"]["mensajes"]],
                         ["pregunta editada", "respuesta nueva", "sigo", "fin"])

    def test_reimportar_refresca_las_no_seguidas_y_respeta_las_seguidas(self):
        self.importar()
        archivos = {json.loads(f.read_text(encoding="utf-8"))["titulo"]: f for f in self.destino.glob("*.json")}
        # «Login» la sigues aquí; «Receta» la mueves a un proyecto con 📁 pero no la sigues
        login = json.loads(archivos["Login de la tienda"].read_text(encoding="utf-8"))
        login["mensajes"].append({"autor": "Tú", "texto": "seguí aquí", "chips": []})
        login.pop("proyecto")
        archivos["Login de la tienda"].write_text(json.dumps(login))
        receta = json.loads(archivos["Receta de ceviche"].read_text(encoding="utf-8"))
        receta["proyecto"] = "Cocina"
        archivos["Receta de ceviche"].write_text(json.dumps(receta))
        # en claude.ai seguiste las dos
        for c in CONVERSACIONES[:2]:
            c["chat_messages"] = c["chat_messages"] + [mensaje("human", "nuevo en la web"), mensaje("assistant", "vale")]
        try:
            self.escribir_zip()     # la exportación nueva trae los mensajes nuevos
            r = self.importar()
        finally:
            for c in CONVERSACIONES[:2]:
                c["chat_messages"] = c["chat_messages"][:-2]
        self.assertEqual((r["importadas"], r["actualizadas"]), (0, 2))
        g = self.guardadas()
        self.assertEqual(g["Login de la tienda"]["mensajes"][-1]["texto"], "seguí aquí", "lo tuyo no se pisa")
        self.assertEqual(g["Login de la tienda"]["proyecto"], "Tienda online", "pero recibe su proyecto")
        self.assertEqual(g["Receta de ceviche"]["mensajes"][-1]["texto"], "vale", "trae lo nuevo de la web")
        self.assertEqual(g["Receta de ceviche"]["proyecto"], "Cocina", "y respeta tu 📁")
        self.assertEqual(self.importar()["actualizadas"], 0, "una tercera vez no cambia nada")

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

    def test_proteccion_zip_bomb_cabecera_falsa_y_acumulado(self):
        import struct

        bomba = self.tmp / "bomba.zip"
        payload = json.dumps([{"uuid": f"x{i}", "pad": f"linea-{i:05d}-{'A' * 30}"} for i in range(2500)]).encode("utf-8")
        with zipfile.ZipFile(bomba, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("conversations.json", payload)
        # Falsificar file_size en cabecera local (offset +22) y directorio central (offset +24) a 10 bytes
        crudo = bytearray(bomba.read_bytes())
        lfh = crudo.index(b"PK\x03\x04")
        cdh = crudo.index(b"PK\x01\x02")
        crudo[lfh + 22:lfh + 26] = struct.pack("<I", 10)
        crudo[cdh + 24:cdh + 28] = struct.pack("<I", 10)
        bomba.write_bytes(bytes(crudo))

        orig_max, orig_total = importar_web.MAX_JSON, importar_web.MAX_TOTAL_JSON
        try:
            importar_web.MAX_JSON = 512
            importar_web.MAX_TOTAL_JSON = 1024
            with zipfile.ZipFile(bomba) as z:
                self.assertEqual(z.infolist()[0].file_size, 10)
            with self.assertRaises(importar_web.ErrorExportacion):
                importar_web.leer_elementos([bomba], "conversations")

            # Límite acumulado entre varias entradas pequeñas que por separado caben en MAX_JSON
            multi = self.tmp / "multi.zip"
            with zipfile.ZipFile(multi, "w", zipfile.ZIP_DEFLATED) as z:
                for idx in range(4):
                    z.writestr(f"conversations/c{idx}.json", json.dumps({"uuid": f"c{idx}", "pad": "B" * 350}))
            with self.assertRaisesRegex(importar_web.ErrorExportacion, "demasiado grande|límite"):
                importar_web.leer_elementos([multi], "conversations")
        finally:
            importar_web.MAX_JSON = orig_max
            importar_web.MAX_TOTAL_JSON = orig_total


if __name__ == "__main__":
    unittest.main()
