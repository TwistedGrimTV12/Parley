#!/usr/bin/env python3
"""Importa tus chats y proyectos de claude.ai (la web) al historial de SupremacyChat.

Parte de la exportación oficial: claude.ai → Ajustes → Privacidad → Exportar datos. Llega por correo un ZIP con
conversations.json y projects.json. Se lee el ZIP directamente (no se descomprime a disco).

- Cada chat pasa a ser una conversación de SupremacyChat (solo el texto tuyo y de Claude; de los adjuntos queda
  el nombre). Si la exportación dice a qué proyecto pertenece, queda etiquetada con ese proyecto.
- De cada proyecto se guardan sus instrucciones y documentos en <carpeta de trabajo>/proyectos-claude/<nombre>/,
  para que las IAs puedan leerlos si sigues uno de esos chats aquí.
- Es seguro repetirlo con una exportación nueva: los chats ya importados se saltan.

Uso:
  python3 importar_web.py ~/Descargas/data-2026-11-20.zip
  python3 importar_web.py EXPORTACION --simular     # muestra qué haría, sin escribir nada
También se puede importar desde el chat: 🕘 Historial → «Importar de claude.ai».
"""
import argparse
import json
import os
import re
import sys
import zipfile
from datetime import datetime
from pathlib import Path

MARCA = "importada_de"
PREFIJO = "claude.ai:"
MAX_JSON = 1024 * 1024 * 1024   # 1 GB descomprimido: más que eso no es una exportación normal (o es una bomba ZIP)
MAX_DOC = 20 * 1024 * 1024


class ErrorExportacion(Exception):
    pass


def ts(valor):
    try:
        return datetime.fromisoformat(str(valor).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def limpio(nombre, defecto):
    """Nombre seguro para un archivo o carpeta (sin rutas, sin empezar por punto)."""
    n = re.sub(r"[^\w.\- ]", "_", Path(str(nombre or "")).name).strip(" .")[:80]
    return n or defecto


def leer_json(origen, nombre):
    """Lee <nombre> de un ZIP o de una carpeta ya descomprimida. Devuelve None si no está."""
    origen = Path(origen)
    if origen.is_dir():
        candidatos = sorted(origen.rglob(nombre))
        if not candidatos:
            return None
        if candidatos[0].stat().st_size > MAX_JSON:
            raise ErrorExportacion(f"{nombre} es demasiado grande.")
        return json.loads(candidatos[0].read_text(encoding="utf-8"))
    try:
        with zipfile.ZipFile(origen) as z:
            miembros = [i for i in z.infolist() if Path(i.filename).name == nombre]
            if not miembros:
                return None
            if miembros[0].file_size > MAX_JSON:
                raise ErrorExportacion(f"{nombre} es demasiado grande.")
            return json.loads(z.read(miembros[0]).decode("utf-8"))
    except zipfile.BadZipFile:
        if origen.name == nombre:     # pasaron directamente conversations.json
            return json.loads(origen.read_text(encoding="utf-8"))
        raise ErrorExportacion("No es un ZIP de exportación de claude.ai.")


def texto_mensaje(m):
    """Texto de un mensaje de claude.ai: los bloques de texto (sin pensamiento ni herramientas)."""
    bloques = m.get("content")
    if isinstance(bloques, list):
        partes = [b.get("text", "") for b in bloques if isinstance(b, dict) and b.get("type") == "text"]
        texto = "\n\n".join(p for p in partes if p.strip())
        if texto.strip():
            return texto.strip()
    return str(m.get("text") or "").strip()


def proyecto_de(conv, proyectos):
    """Nombre del proyecto de un chat, si la exportación lo dice (el campo cambió entre versiones)."""
    p = conv.get("project")
    if isinstance(p, dict) and p.get("name"):
        return str(p["name"])
    uuid = conv.get("project_uuid") or (p.get("uuid") if isinstance(p, dict) else None)
    return proyectos.get(uuid) if uuid else None


def convertir(conv, proyectos):
    """Chat de claude.ai -> conversación de SupremacyChat (o None si no tiene ida y vuelta)."""
    mensajes = []
    for m in conv.get("chat_messages") or []:
        if not isinstance(m, dict):
            continue
        texto = texto_mensaje(m)
        nombres = [a.get("file_name") for a in (m.get("attachments") or []) + (m.get("files") or [])
                   if isinstance(a, dict) and a.get("file_name")]
        if nombres:
            texto += ("\n\n" if texto else "") + "📎 Adjunto en claude.ai: " + ", ".join(dict.fromkeys(nombres))
        if not texto:
            continue
        if m.get("sender") == "human":
            mensajes.append({"autor": "Tú", "texto": texto, "chips": [], "imagenes": []})
        elif m.get("sender") == "assistant":
            if mensajes and mensajes[-1]["autor"] == "Claude":
                mensajes[-1]["texto"] += "\n\n" + texto
            else:
                mensajes.append({"autor": "Claude", "texto": texto, "chips": [], "modelo": "claude.ai",
                                 "modelo_real": False, "imagenes": []})
    if not any(m["autor"] == "Tú" for m in mensajes) or not any(m["autor"] == "Claude" for m in mensajes):
        return None
    creada = ts(conv.get("created_at")) or 0
    nombre = " ".join(str(conv.get("name") or "").split())
    titulo = nombre
    if not titulo:
        titulo = " ".join(next(m["texto"] for m in mensajes if m["autor"] == "Tú").split())
    datos = {"titulo": titulo if len(titulo) <= 70 else titulo[:69] + "…", "creada": creada,
             "actualizada": ts(conv.get("updated_at")) or creada, "mensajes": mensajes,
             MARCA: PREFIJO + str(conv.get("uuid"))}
    if nombre:   # el nombre que le diste (o puso) claude.ai se conserva aunque sigas el chat aquí
        datos["titulo_fijo"] = datos["titulo"]
    proyecto = proyecto_de(conv, proyectos)
    if proyecto:
        datos["proyecto"] = proyecto[:80]
    return datos


def guardar_proyecto(p, carpeta):
    """Instrucciones y documentos de un proyecto, para que las IAs puedan leerlos. Devuelve si escribió algo."""
    instrucciones = str(p.get("prompt_template") or "").strip()
    descripcion = str(p.get("description") or "").strip()
    docs = [d for d in p.get("docs") or [] if isinstance(d, dict) and str(d.get("content") or "").strip()]
    if not (instrucciones or descripcion or docs):
        return False
    carpeta.mkdir(parents=True, exist_ok=True)
    partes = [f"# {p.get('name') or 'Proyecto'}"]
    if descripcion:
        partes.append(descripcion)
    if instrucciones:
        partes.append("## Instrucciones del proyecto\n\n" + instrucciones)
    (carpeta / "INSTRUCCIONES.md").write_text("\n\n".join(partes) + "\n", encoding="utf-8")
    usados = set()
    for i, d in enumerate(docs):
        nombre = limpio(d.get("filename"), f"documento-{i + 1}.txt")
        while nombre.lower() in usados:
            nombre = f"{i + 1}-{nombre}"
        usados.add(nombre.lower())
        (carpeta / "documentos").mkdir(exist_ok=True)
        (carpeta / "documentos" / nombre).write_text(str(d["content"])[:MAX_DOC], encoding="utf-8")
    return True


def importar(origen, destino, trabajo, simular=False, avisar=print):
    """Importa una exportación. Devuelve un resumen con lo hecho."""
    conversaciones = leer_json(origen, "conversations.json")
    if not isinstance(conversaciones, list):
        raise ErrorExportacion("No encontré conversations.json en la exportación (¿es el ZIP de claude.ai?).")
    lista_proyectos = leer_json(origen, "projects.json") or []
    lista_proyectos = [p for p in lista_proyectos if isinstance(p, dict)] if isinstance(lista_proyectos, list) else []
    proyectos = {p.get("uuid"): str(p.get("name") or "Proyecto") for p in lista_proyectos}

    destino, trabajo = Path(destino), Path(trabajo)
    ya = set()
    for existente in destino.glob("*.json") if destino.is_dir() else []:
        try:
            ya.add(json.loads(existente.read_text(encoding="utf-8")).get(MARCA))
        except (OSError, ValueError, AttributeError):
            pass

    r = {"importadas": 0, "ya_estaban": 0, "vacias": 0, "con_proyecto": 0, "proyectos_guardados": 0,
         "carpeta_proyectos": str(trabajo / "proyectos-claude")}
    for conv in conversaciones:
        if not isinstance(conv, dict):
            continue
        if PREFIJO + str(conv.get("uuid")) in ya:
            r["ya_estaban"] += 1
            continue
        datos = convertir(conv, proyectos)
        if not datos:
            r["vacias"] += 1
            continue
        r["importadas"] += 1
        r["con_proyecto"] += "proyecto" in datos
        avisar(f"{'[simulado] ' if simular else ''}{len(datos['mensajes']):4d} mensajes  "
               f"{'[' + datos['proyecto'] + '] ' if 'proyecto' in datos else ''}{datos['titulo']}")
        if simular:
            continue
        destino.mkdir(parents=True, exist_ok=True)
        id_ = int((datos["creada"] or datos["actualizada"] or 1) * 1000)
        while (destino / f"{id_}.json").exists():
            id_ += 1
        datos = {"id": str(id_), **datos}
        tmp = destino / f"{id_}.tmp"
        tmp.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
        tmp.replace(destino / f"{id_}.json")
    for p in lista_proyectos:
        carpeta = trabajo / "proyectos-claude" / limpio(p.get("name"), "proyecto")
        if not simular and guardar_proyecto(p, carpeta):
            r["proyectos_guardados"] += 1
    return r


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("exportacion", type=Path, help="ZIP de la exportación (o la carpeta ya descomprimida)")
    ap.add_argument("--simular", action="store_true")
    a = ap.parse_args()
    carpeta = Path(__file__).resolve().parent
    destino = Path(os.environ.get("CHAT_IAS_CONVERSACIONES") or carpeta / "conversaciones")
    trabajo = Path(os.environ.get("CHAT_IAS_TRABAJO") or Path.home() / "proyectos" / "chat-ias-trabajo")
    try:
        r = importar(a.exportacion, destino, trabajo, a.simular)
    except (ErrorExportacion, OSError, ValueError) as e:
        sys.exit(f"No pude importar: {e}")
    print(f"\nImportadas: {r['importadas']} (con proyecto: {r['con_proyecto']}) · ya estaban: {r['ya_estaban']} · "
          f"sin conversación útil: {r['vacias']} · proyectos con instrucciones o documentos: {r['proyectos_guardados']}")
    if r["proyectos_guardados"]:
        print(f"Instrucciones y documentos de los proyectos en {r['carpeta_proyectos']}")
    print("Si SupremacyChat está abierto, abre 🕘 Historial para verlos.")


if __name__ == "__main__":
    main()
