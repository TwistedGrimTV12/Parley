#!/usr/bin/env python3
"""Importa conversaciones de Claude Code (terminal) al historial de Parley.

Lee ~/.claude/projects/<carpeta>/*.jsonl y escribe conversaciones/<id>.json, el mismo formato que usa
servidor.py. Solo copia el texto de lo que tú escribiste y lo que Claude respondió (sin herramientas,
sin resultados de comandos, sin avisos del sistema). Es seguro repetirlo: las ya importadas se saltan.

Uso:
  python3 importar-claude.py                 # todas las sesiones de ~/.claude/projects/-home-<tú>
  python3 importar-claude.py --proyecto RUTA # otra carpeta de sesiones
  python3 importar-claude.py --sesion ID     # solo una sesión (id o prefijo)
  python3 importar-claude.py --simular       # muestra qué haría, sin escribir nada
"""
import argparse
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

CARPETA = Path(__file__).resolve().parent
DESTINO = CARPETA / "conversaciones"
HOME = Path.home()
PROYECTO_POR_DEFECTO = HOME / ".claude" / "projects" / ("-" + str(HOME).strip("/").replace("/", "-"))
# Mensajes "de sistema" que Claude Code guarda como si fueran del usuario.
RE_RUIDO = re.compile(r"^\s*<(local-command|command-name|command-message|system-reminder|task-notification|"
                      r"user-prompt-submit-hook|bash-input|bash-stdout|bash-stderr)", re.I)
MARCA = "importada_de"
RESUMEN = "This session is being continued from a previous conversation"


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


def texto_de(contenido):
    """Une los bloques de texto de un mensaje; ignora herramientas, pensamiento e imágenes."""
    if isinstance(contenido, str):
        return contenido
    partes = [b.get("text", "") for b in contenido if isinstance(b, dict) and b.get("type") == "text"]
    return "\n\n".join(p for p in partes if p.strip())


def ts(valor):
    try:
        return datetime.fromisoformat(valor.replace("Z", "+00:00")).timestamp()
    except (AttributeError, ValueError):
        return None


def leer_sesion(archivo):
    """Devuelve (mensajes, primer_instante, ultimo_instante) de una sesión."""
    mensajes, primero, ultimo = [], None, None
    with open(archivo, encoding="utf-8") as f:
        for linea in f:
            try:
                d = json.loads(linea)
            except ValueError:
                continue
            if d.get("type") not in ("user", "assistant") or d.get("isSidechain") or d.get("isMeta"):
                continue
            msg = d.get("message") or {}
            texto = texto_de(msg.get("content", "")).strip()
            if not texto:
                continue
            t = ts(d.get("timestamp"))
            if d["type"] == "user":
                # Los resúmenes de compactación los escribe Claude Code, no tú, y traen órdenes como
                # «continúa sin preguntar»: dentro del chat confunden a las IAs con otra conversación.
                if RE_RUIDO.match(texto) or d.get("isCompactSummary") or texto.startswith(RESUMEN):
                    continue
                mensajes.append({"autor": "Tú", "texto": texto, "chips": [], "imagenes": []})
            else:
                if texto.startswith("No response requested") or texto == "(no content)":
                    continue
                modelo = msg.get("model") or ""
                if mensajes and mensajes[-1]["autor"] == "Claude":
                    # Un turno de Claude llega en varias entradas (entre llamadas a herramientas): se juntan.
                    mensajes[-1]["texto"] += "\n\n" + texto
                else:
                    mensajes.append({"autor": "Claude", "texto": texto, "chips": [], "modelo": modelo,
                                     "modelo_real": bool(modelo), "imagenes": []})
            if t:
                primero = primero or t
                ultimo = t
    return mensajes, primero, ultimo


def titulo_de(mensajes):
    primero = next((m for m in mensajes if m["autor"] == "Tú"), None)
    if not primero:
        return "(vacía)"
    linea = " ".join(primero["texto"].split())
    return linea if len(linea) <= 70 else linea[:69] + "…"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--proyecto", type=Path, default=PROYECTO_POR_DEFECTO)
    ap.add_argument("--sesion", help="id (o prefijo) de una sola sesión")
    ap.add_argument("--simular", action="store_true")
    a = ap.parse_args()

    if not a.proyecto.is_dir():
        sys.exit(f"No existe {a.proyecto}")
    archivos = sorted(a.proyecto.glob("*.jsonl"))
    if a.sesion:
        archivos = [f for f in archivos if f.stem.startswith(a.sesion)]
    ya = set()
    for existente in DESTINO.glob("*.json") if DESTINO.is_dir() else []:
        try:
            d = json.loads(existente.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                ya.add(d.get(MARCA))
        except (OSError, ValueError):
            pass

    nuevas = saltadas = vacias = 0
    for archivo in archivos:
        if archivo.stem in ya:
            saltadas += 1
            continue
        mensajes, ini, fin = leer_sesion(archivo)
        # Sin al menos una pregunta tuya y una respuesta de Claude no hay conversación que mostrar.
        if not any(m["autor"] == "Tú" for m in mensajes) or not any(m["autor"] == "Claude" for m in mensajes):
            vacias += 1
            continue
        ini = ini or archivo.stat().st_mtime
        fin = fin or ini
        id_ = str(int(ini * 1000))
        while (DESTINO / f"{id_}.json").exists():   # dos sesiones en el mismo milisegundo
            id_ = str(int(id_) + 1)
        print(f"{'[simulado] ' if a.simular else ''}{archivo.stem[:8]}  {len(mensajes):4d} mensajes  {titulo_de(mensajes)}")
        if not a.simular:
            _carpeta_privada(DESTINO)
            datos = {"id": id_, "titulo": titulo_de(mensajes), "creada": ini, "actualizada": fin,
                     "mensajes": mensajes, MARCA: archivo.stem}
            _escribir_privado(DESTINO / f"{id_}.json", json.dumps(datos, ensure_ascii=False))
        nuevas += 1
    print(f"\nImportadas: {nuevas} · ya estaban: {saltadas} · sin conversación útil: {vacias}")


if __name__ == "__main__":
    main()
