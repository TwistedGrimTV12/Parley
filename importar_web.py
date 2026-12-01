#!/usr/bin/env python3
"""Importa tus chats y proyectos de claude.ai (la web) al historial de Parley.

Parte de la exportación oficial: claude.ai → Ajustes → Privacidad → Exportar datos. Llega por correo un ZIP con
conversations.json y projects.json. Se lee el ZIP directamente (no se descomprime a disco).

- Cada chat pasa a ser una conversación de Parley (solo el texto tuyo y de Claude; de los adjuntos queda
  el nombre). Si la exportación dice a qué proyecto pertenece, queda etiquetada con ese proyecto.
- De cada proyecto se guardan sus instrucciones y documentos en <carpeta de trabajo>/proyectos-claude/<nombre>/,
  para que las IAs puedan leerlos si sigues uno de esos chats aquí.
- Es seguro repetirlo con una exportación nueva: los chats ya importados se saltan.

Uso:
  python3 importar_web.py ~/Descargas/data-2026-11-20.zip
  python3 importar_web.py ~/Descargas/conversations-000.zip ~/Descargas/projects-000.zip   # exportación por partes
  python3 importar_web.py EXPORTACION --simular     # muestra qué haría, sin escribir nada
También se puede importar desde el chat: 🕘 Historial → «Importar de claude.ai».
"""
import argparse
import hashlib
import json
import os
import re
import sys
import zipfile
import zlib
from datetime import datetime
from pathlib import Path

MARCA = "importada_de"
HUELLA = "importada_huella"   # huella de los mensajes al importar: si no cambió, no la seguiste aquí
PREFIJO = "claude.ai:"
MAX_JSON = 256 * 1024 * 1024        # 256 MB descomprimidos por archivo JSON
MAX_TOTAL_JSON = 512 * 1024 * 1024  # 512 MB acumulados por importación (protección contra bombas ZIP)
MAX_DOC = 20 * 1024 * 1024
_BLOQUE_LECTURA = 64 * 1024


class ErrorExportacion(Exception):
    pass


def _escribir_privado(ruta, texto):
    """Escribe en <ruta>.tmp con 0600 (POSIX) y lo renombra sobre ruta."""
    tmp = ruta.with_suffix(".tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        if os.name != "nt":
            os.fchmod(f.fileno(), 0o600)   # el .tmp pudo existir antes con otro modo
        f.write(texto)
    tmp.replace(ruta)


def _carpeta_privada(carpeta):
    """Crea la carpeta con 0700 en POSIX."""
    carpeta.mkdir(parents=True, exist_ok=True, mode=0o700)
    if os.name != "nt":
        try:
            os.chmod(carpeta, 0o700)
        except OSError:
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


def _decodificar(nombre, datos):
    """Elementos de un archivo: un .json con una lista o un objeto, o un .jsonl con uno por línea."""
    texto = datos.decode("utf-8")
    if nombre.endswith(".jsonl"):
        return [json.loads(l) for l in texto.splitlines() if l.strip()]
    d = json.loads(texto)
    return d if isinstance(d, list) else [d]


def _es_de(ruta, tipo):
    """Formato antiguo: un solo <tipo>.json con la lista. Formato nuevo (manifiesto con varios ZIP):
    <tipo>/<uuid>.json, un archivo por elemento."""
    partes = Path(ruta).parts
    return partes[-1] == f"{tipo}.json" or (tipo in partes[:-1] and partes[-1].endswith((".json", ".jsonl")))


def _leer_zip_acotado(z, info, max_entrada, restante_total):
    """Lee una entrada de ZIP en streaming acotando los bytes reales descomprimidos (ignora cabeceras falsas)."""
    limite = min(max_entrada, restante_total)
    if limite < 0 or info.file_size > limite:
        raise ErrorExportacion(f"{info.filename} es demasiado grande.")
    buf = bytearray()
    with z.open(info) as f:
        while True:
            falta = limite - len(buf) + 1
            trozo = f.read(min(_BLOQUE_LECTURA, falta))
            if not trozo:
                break
            buf.extend(trozo)
            if len(buf) > limite:
                raise ErrorExportacion(f"{info.filename} supera el límite de tamaño al descomprimir.")
    return bytes(buf)


def _leer_archivo_acotado(ruta, max_entrada, restante_total):
    limite = min(max_entrada, restante_total)
    if limite < 0 or ruta.stat().st_size > limite:
        raise ErrorExportacion(f"{ruta.name} es demasiado grande.")
    with ruta.open("rb") as f:
        datos = f.read(limite + 1)
    if len(datos) > limite:
        raise ErrorExportacion(f"{ruta.name} es demasiado grande.")
    return datos


def leer_elementos(origenes, tipo):
    """Junta los elementos de <tipo> ("conversations" o "projects") de uno o varios ZIP, carpetas o JSON.
    Devuelve None si ninguno trae ese tipo."""
    elementos, visto, restante = [], False, MAX_TOTAL_JSON
    for origen in map(Path, origenes):
        if origen.is_dir():
            for f in sorted(origen.rglob("*.json*")):
                if _es_de(f.relative_to(origen), tipo):
                    datos = _leer_archivo_acotado(f, MAX_JSON, restante)
                    restante -= len(datos)
                    visto = True
                    elementos += _decodificar(f.name, datos)
            continue
        try:
            with zipfile.ZipFile(origen) as z:
                for i in z.infolist():
                    if i.is_dir() or not _es_de(i.filename, tipo):
                        continue
                    datos = _leer_zip_acotado(z, i, MAX_JSON, restante)
                    restante -= len(datos)
                    visto = True
                    elementos += _decodificar(i.filename, datos)
        except (zipfile.BadZipFile, zlib.error):
            if origen.name == f"{tipo}.json":     # pasaron directamente conversations.json
                datos = _leer_archivo_acotado(origen, MAX_JSON, restante)
                restante -= len(datos)
                visto = True
                elementos += _decodificar(origen.name, datos)
            elif origen.suffix.lower() == ".zip" or origen.name not in ("conversations.json", "projects.json"):
                raise ErrorExportacion(f"«{origen.name}» no es un ZIP de exportación de claude.ai.")
    return [e for e in elementos if isinstance(e, dict)] if visto else None


def texto_mensaje(m):
    """Texto de un mensaje de claude.ai: los bloques de texto (sin pensamiento ni herramientas)."""
    bloques = m.get("content")
    if isinstance(bloques, list):
        partes = [b.get("text", "") for b in bloques if isinstance(b, dict) and b.get("type") == "text"]
        texto = "\n\n".join(p for p in partes if p.strip())
        if texto.strip():
            return texto.strip()
    return str(m.get("text") or "").strip()


RE_RUTA_PROYECTO = re.compile(r"/projects/([\w-]+)")


def proyecto_por_memoria(conv, proyectos):
    """La exportación no dice a qué proyecto pertenece cada chat. Pista: claude.ai le inyecta al chat una
    «instantánea» de tus memorias, y dentro de un proyecto solo ve las de ese proyecto (/projects/<uuid>/…),
    mientras que un chat suelto ve las de todos. Si la instantánea nombra exactamente un proyecto, es ese.
    Con cero o varios no se adivina (queda sin proyecto y se puede mover con 📁)."""
    for m in conv.get("chat_messages") or []:
        for b in (m.get("content") or []) if isinstance(m, dict) else []:
            if isinstance(b, dict) and b.get("type") == "injected_prompt_block" and \
                    "<memory_listing>" in str(b.get("prompt") or ""):
                listado = str(b["prompt"]).split("<memory_listing>", 1)[1].split("</memory_listing>", 1)[0]
                vistos = set(RE_RUTA_PROYECTO.findall(listado))
                return proyectos.get(vistos.pop()) if len(vistos) == 1 else None
    return None


def proyecto_de(conv, proyectos):
    """Nombre del proyecto de un chat: si la exportación lo dice (el campo cambió entre versiones),
    o deducido de sus memorias."""
    p = conv.get("project")
    if isinstance(p, dict) and p.get("name"):
        return str(p["name"])
    uuid = conv.get("project_uuid") or (p.get("uuid") if isinstance(p, dict) else None)
    if uuid:
        return proyectos.get(uuid)
    return proyecto_por_memoria(conv, proyectos)


def rama_actual(mensajes):
    """Si editaste un mensaje en claude.ai, el chat tiene varias ramas y la exportación las trae todas
    mezcladas. Se sigue la rama del último mensaje hacia atrás por parent_message_uuid."""
    mensajes = [m for m in mensajes if isinstance(m, dict)]
    por_id = {m.get("uuid"): m for m in mensajes if m.get("uuid")}
    if not por_id or not any(m.get("parent_message_uuid") in por_id for m in mensajes):
        return mensajes                                  # formato sin ramas: tal cual
    ultimo = max(mensajes, key=lambda m: (str(m.get("created_at") or ""), mensajes.index(m)))
    rama, visto = [], set()
    while ultimo is not None and ultimo.get("uuid") not in visto:
        visto.add(ultimo.get("uuid"))
        rama.append(ultimo)
        ultimo = por_id.get(ultimo.get("parent_message_uuid"))
    return rama[::-1]


def convertir(conv, proyectos):
    """Chat de claude.ai -> conversación de Parley (o None si no tiene ida y vuelta)."""
    mensajes = []
    for m in rama_actual(conv.get("chat_messages") or []):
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
             MARCA: PREFIJO + str(conv.get("uuid")), HUELLA: huella(mensajes)}
    if nombre:   # el nombre que le diste (o puso) claude.ai se conserva aunque sigas el chat aquí
        datos["titulo_fijo"] = datos["titulo"]
    proyecto = proyecto_de(conv, proyectos)
    if proyecto:
        datos["proyecto"] = proyecto[:80]
    return datos


def huella(mensajes):
    return hashlib.sha256(json.dumps([(m.get("autor"), m.get("texto")) for m in mensajes],
                                     ensure_ascii=False).encode("utf-8")).hexdigest()


def refrescar(local, datos):
    """Una ya importada, frente a la versión nueva de la exportación. Devuelve la conversación actualizada,
    o None si no hay nada que cambiar.
    - Si no la seguiste aquí (su huella no cambió), se toma la de claude.ai: mensajes nuevos de la web, ramas
      bien seguidas, título y proyecto. El proyecto que le pusiste con 📁 se respeta.
    - Si la seguiste aquí, sus mensajes no se tocan; solo se le pone el proyecto si no tenía."""
    nueva = dict(local)
    if datos and local.get(HUELLA) and local[HUELLA] == huella(local.get("mensajes") or []):
        nueva.update({k: datos[k] for k in ("mensajes", "titulo", "actualizada", HUELLA)})
        nueva.pop("titulo_fijo", None)
        if datos.get("titulo_fijo"):
            nueva["titulo_fijo"] = datos["titulo_fijo"]
    if datos and datos.get("proyecto") and not local.get("proyecto"):
        nueva["proyecto"] = datos["proyecto"]
    return nueva if nueva != local else None


def guardar_proyecto(p, carpeta):
    """Instrucciones y documentos de un proyecto, para que las IAs puedan leerlos. Devuelve si escribió algo."""
    instrucciones = str(p.get("prompt_template") or "").strip()
    descripcion = str(p.get("description") or "").strip()
    docs = [d for d in p.get("docs") or [] if isinstance(d, dict) and str(d.get("content") or "").strip()]
    if not (instrucciones or descripcion or docs):
        return False
    _carpeta_privada(carpeta)
    partes = [f"# {p.get('name') or 'Proyecto'}"]
    if descripcion:
        partes.append(descripcion)
    if instrucciones:
        partes.append("## Instrucciones del proyecto\n\n" + instrucciones)
    _escribir_privado(carpeta / "INSTRUCCIONES.md", "\n\n".join(partes) + "\n")
    usados = set()
    for i, d in enumerate(docs):
        nombre = limpio(d.get("filename"), f"documento-{i + 1}.txt")
        while nombre.lower() in usados:
            nombre = f"{i + 1}-{nombre}"
        usados.add(nombre.lower())
        _carpeta_privada(carpeta / "documentos")
        _escribir_privado(carpeta / "documentos" / nombre, str(d["content"])[:MAX_DOC])
    return True


def importar(origenes, destino, trabajo, simular=False, avisar=print):
    """Importa una exportación (un ZIP, o los varios ZIP del formato con manifiesto). Devuelve un resumen."""
    if isinstance(origenes, (str, Path)):
        origenes = [origenes]
    conversaciones = leer_elementos(origenes, "conversations")
    lista_proyectos = leer_elementos(origenes, "projects")
    if conversaciones is None and lista_proyectos is None:
        raise ErrorExportacion("No encontré conversaciones ni proyectos (¿son los ZIP de la exportación de claude.ai?).")
    conversaciones, lista_proyectos = conversaciones or [], lista_proyectos or []
    proyectos = {p.get("uuid"): str(p.get("name") or "Proyecto") for p in lista_proyectos}

    destino, trabajo = Path(destino), Path(trabajo)
    ya = {}   # marca -> (archivo, datos) de las ya importadas
    for existente in destino.glob("*.json") if destino.is_dir() else []:
        try:
            d = json.loads(existente.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(d, dict) and d.get(MARCA):
            ya[d[MARCA]] = (existente, d)

    r = {"importadas": 0, "ya_estaban": 0, "actualizadas": 0, "vacias": 0, "con_proyecto": 0, "proyectos_guardados": 0,
         "proyectos": len(lista_proyectos), "sin_conversaciones": not conversaciones,
         "carpeta_proyectos": str(trabajo / "proyectos-claude")}
    for conv in conversaciones:
        if not isinstance(conv, dict):
            continue
        datos = convertir(conv, proyectos)
        marca = PREFIJO + str(conv.get("uuid"))
        if marca in ya:
            r["ya_estaban"] += 1
            archivo, local = ya[marca]
            nueva = refrescar(local, datos)
            if nueva:
                r["actualizadas"] += 1
                avisar(f"{'[simulado] ' if simular else ''}actualizada  "
                       f"{'[' + nueva['proyecto'] + '] ' if nueva.get('proyecto') else ''}{nueva.get('titulo')}")
                if not simular:
                    _escribir_privado(archivo, json.dumps(nueva, ensure_ascii=False))
            continue
        if not datos:
            r["vacias"] += 1
            continue
        r["importadas"] += 1
        r["con_proyecto"] += "proyecto" in datos
        avisar(f"{'[simulado] ' if simular else ''}{len(datos['mensajes']):4d} mensajes  "
               f"{'[' + datos['proyecto'] + '] ' if 'proyecto' in datos else ''}{datos['titulo']}")
        if simular:
            continue
        _carpeta_privada(destino)
        id_ = int((datos["creada"] or datos["actualizada"] or 1) * 1000)
        while (destino / f"{id_}.json").exists():
            id_ += 1
        datos = {"id": str(id_), **datos}
        _escribir_privado(destino / f"{id_}.json", json.dumps(datos, ensure_ascii=False))
    for p in lista_proyectos:
        carpeta = trabajo / "proyectos-claude" / limpio(p.get("name"), "proyecto")
        if not simular and guardar_proyecto(p, carpeta):
            r["proyectos_guardados"] += 1
    return r


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("exportacion", type=Path, nargs="+",
                    help="ZIP de la exportación (o los varios ZIP: conversations-000.zip projects-000.zip …)")
    ap.add_argument("--simular", action="store_true")
    a = ap.parse_args()
    carpeta = Path(__file__).resolve().parent
    destino = Path(os.environ.get("CHAT_IAS_CONVERSACIONES") or carpeta / "conversaciones")
    trabajo = Path(os.environ.get("CHAT_IAS_TRABAJO") or Path.home() / "proyectos" / "chat-ias-trabajo")
    try:
        r = importar(a.exportacion, destino, trabajo, a.simular)
    except (ErrorExportacion, OSError, ValueError) as e:
        sys.exit(f"No pude importar: {e}")
    print(f"\nImportadas: {r['importadas']} (con proyecto: {r['con_proyecto']}) · ya estaban: {r['ya_estaban']} "
          f"(actualizadas: {r['actualizadas']}) · "
          f"sin conversación útil: {r['vacias']} · proyectos con instrucciones o documentos: {r['proyectos_guardados']}")
    if r["sin_conversaciones"]:
        print("Ojo: no venían conversaciones; falta conversations-000.zip.")
    if r["proyectos_guardados"]:
        print(f"Instrucciones y documentos de los proyectos en {r['carpeta_proyectos']}")
    print("Si Parley está abierto, abre 🕘 Historial para verlos.")


if __name__ == "__main__":
    main()
