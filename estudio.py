"""Modo Estudiante, tanda 1: fuentes de una carpeta, temario validado y lecciones con citas reales.

La IA propone el temario como JSON, pero nunca escribe el texto citado: solo indica archivo y rango de
líneas, y el servidor copia esas líneas del archivo. Así una cita no se puede inventar."""
import json
import os
import re
import secrets
import time
from pathlib import Path

import extractores
import mejor_de_n

MAX_FUENTES = 60                     # archivos que se leen de una carpeta
MAX_BYTES_FUENTE = 2 * 1024 * 1024   # un archivo más grande se omite
MAX_CARACTERES_FUENTE = 200_000      # texto que se conserva por archivo
MAX_CARACTERES_TOTAL = 150_000       # tope del índice que se le manda a la IA, repartido entre los archivos
MAX_LINEAS_ARCHIVO = 400             # líneas visibles por archivo como máximo
MAX_CARACTERES_LINEA = 200
MAX_CANDIDATOS = 5000                # archivos que se cuentan al recorrer la carpeta
RE_ID_RUTA = re.compile(r"^[0-9a-f]{12}$")
MAX_RUTAS = 200
MAX_LECCIONES = 12
MAX_CITAS_LECCION = 4
MAX_LINEAS_CITA = 40
MAX_TEXTO_TEMARIO = 32_000
EXT_ESTUDIO = {".md", ".markdown", ".txt", ".rst", ".py", ".js", ".ts", ".json", ".html", ".css", ".csv",
               ".docx", ".xlsx", ".pptx", ".c", ".h", ".cpp", ".java", ".go", ".rs", ".sql", ".sh", ".yml", ".yaml"}


def _repartidos(candidatos, n):
    """`n` elementos repartidos por toda la lista (no solo los primeros), conservando el orden."""
    if len(candidatos) <= n:
        return list(candidatos)
    return [candidatos[i * len(candidatos) // n] for i in range(n)]


def leer_fuentes(raiz, carpeta="", info=None):
    """Lee los archivos de estudio de `carpeta` (relativa a `raiz`) sin seguir enlaces ni salir de la raíz.
    Devuelve {ruta_relativa: texto}. Si hay más de MAX_FUENTES archivos, elige MAX_FUENTES repartidos por
    toda la carpeta (no los primeros por orden alfabético). Si se pasa `info`, se rellena con
    `encontrados` (archivos de estudio que hay) y `leidos` (los que se leyeron)."""
    raiz = os.path.realpath(raiz)
    base = os.path.realpath(os.path.join(raiz, carpeta)) if carpeta else raiz
    if base != raiz and not base.startswith(raiz + os.sep):
        raise ValueError("La carpeta queda fuera del espacio de trabajo.")
    if not os.path.isdir(base):
        raise ValueError("La carpeta no existe.")
    candidatos = []
    for dirpath, dirnames, nombres in os.walk(base, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and d not in mejor_de_n.IGNORAR
                             and not os.path.islink(os.path.join(dirpath, d)))
        for nombre in sorted(nombres):
            if nombre.startswith(".") or os.path.splitext(nombre)[1].lower() not in EXT_ESTUDIO:
                continue
            candidatos.append(os.path.relpath(os.path.join(dirpath, nombre), raiz).replace(os.sep, "/"))
        if len(candidatos) >= MAX_CANDIDATOS:
            candidatos = candidatos[:MAX_CANDIDATOS]
            break
    fuentes = {}
    for rel in _repartidos(candidatos, MAX_FUENTES):
        leido = mejor_de_n._leer_seguro(Path(raiz), rel, limite=MAX_BYTES_FUENTE)
        if not leido:
            continue
        texto = extractores.extraer_contenido(os.path.basename(rel), leido[0]).get("texto")
        if texto and texto.strip():
            fuentes[rel] = texto[:MAX_CARACTERES_FUENTE]
    if info is not None:
        info.update({"encontrados": len(candidatos), "leidos": len(fuentes)})
    return fuentes


def lineas_visibles(fuentes, presupuesto=MAX_CARACTERES_TOTAL):
    """{archivo: nº de líneas que ve la IA}. Reparto parejo: cada archivo tiene derecho a una parte igual del
    presupuesto; lo que un archivo corto no usa se reparte entre los más largos. Todo archivo muestra al menos
    una línea, así que la IA ve un índice de toda la carpeta."""
    costes = {}
    for rel, texto in fuentes.items():
        lineas = texto.splitlines()[:MAX_LINEAS_ARCHIVO]
        costes[rel] = [len(str(n)) + 3 + len(l[:MAX_CARACTERES_LINEA]) for n, l in enumerate(lineas, 1)]
    visibles, restante = {}, presupuesto
    pendientes = sorted(costes, key=lambda r: sum(costes[r]))
    for i, rel in enumerate(pendientes):
        parte = restante // (len(pendientes) - i)
        usado, n = 0, 0
        for c in costes[rel]:
            if usado + c > parte and n >= 1:
                break
            usado += c
            n += 1
        visibles[rel] = n
        restante -= usado
    return {rel: visibles[rel] for rel in fuentes}


def indice_para_ia(fuentes):
    """Texto que se le da a la IA: cada archivo con sus líneas numeradas (las que ella podrá citar)."""
    visibles = lineas_visibles(fuentes)
    partes = []
    for rel, texto in fuentes.items():
        todas = texto.splitlines()
        n = visibles[rel]
        cuerpo = "\n".join(f"{i}: {l[:MAX_CARACTERES_LINEA]}" for i, l in enumerate(todas[:n], 1))
        aviso = f"líneas 1-{n} de {len(todas)}" if n < len(todas) else f"{len(todas)} líneas"
        partes.append(f"=== {rel} ({aviso}) ===\n{cuerpo}")
    return "\n\n".join(partes)


def cobertura(fuentes, info):
    """Qué parte de la carpeta vio la IA, para guardarlo en la ruta y mostrarlo."""
    visibles = lineas_visibles(fuentes)
    recortados = sum(1 for rel, t in fuentes.items() if visibles[rel] < len(t.splitlines()))
    return {"archivos_encontrados": max(info.get("encontrados", 0), len(fuentes)), "archivos_leidos": len(fuentes),
            "archivos_recortados": recortados}


def pedir_temario(fuentes, info=None):
    """Instrucciones para la IA que arma el temario. La respuesta se valida con `leer_temario`."""
    return (
        "Eres un tutor. Con los archivos de abajo arma una ruta de estudio de 3 a "
        f"{MAX_LECCIONES} lecciones, de lo básico a lo avanzado. Responde SOLO un array JSON, sin texto "
        "alrededor. Cada elemento: {\"titulo\": str, \"resumen\": str (qué se aprende, máx. 600 caracteres), "
        f"\"citas\": [{{\"archivo\": ruta tal como aparece, \"desde\": nº de línea, \"hasta\": nº de línea}}]}} "
        f"con 1 a {MAX_CITAS_LECCION} citas de máximo {MAX_LINEAS_CITA} líneas cada una. No copies texto: "
        "solo indica archivo y líneas. Solo puedes citar las líneas que ves; algunos archivos aparecen recortados "
        "y la carpeta puede tener más archivos de los mostrados.\n\n" + indice_para_ia(fuentes)
    )


def leer_temario(texto, fuentes):
    """Valida el JSON de la IA y devuelve las lecciones con el fragmento copiado de cada archivo.
    Lanza ValueError con un mensaje legible si algo no cuadra."""
    if len(texto) > MAX_TEXTO_TEMARIO:
        raise ValueError("El temario es demasiado largo.")
    limpio = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", texto.strip())
    try:
        datos = json.loads(limpio)
    except (ValueError, RecursionError):
        raise ValueError("La IA debe responder con un array JSON de lecciones.") from None
    if not isinstance(datos, list) or not 1 <= len(datos) <= MAX_LECCIONES:
        raise ValueError(f"El temario necesita de 1 a {MAX_LECCIONES} lecciones.")
    lecciones = []
    for n, item in enumerate(datos, 1):
        if not isinstance(item, dict):
            raise ValueError(f"La lección {n} no tiene el formato esperado.")
        titulo, resumen, citas = item.get("titulo"), item.get("resumen"), item.get("citas")
        if not isinstance(titulo, str) or not 1 <= len(titulo.strip()) <= 120:
            raise ValueError(f"La lección {n} necesita un título de 1 a 120 caracteres.")
        if not isinstance(resumen, str) or not 1 <= len(resumen.strip()) <= 600:
            raise ValueError(f"La lección {n} necesita un resumen de 1 a 600 caracteres.")
        if not isinstance(citas, list) or not 1 <= len(citas) <= MAX_CITAS_LECCION:
            raise ValueError(f"La lección {n} necesita de 1 a {MAX_CITAS_LECCION} citas.")
        fragmentos = []
        for cita in citas:
            archivo = cita.get("archivo") if isinstance(cita, dict) else None
            desde, hasta = (cita.get("desde"), cita.get("hasta")) if isinstance(cita, dict) else (None, None)
            if archivo not in fuentes:
                raise ValueError(f"La lección {n} cita un archivo que no está en la carpeta.")
            if type(desde) is not int or type(hasta) is not int or not 1 <= desde <= hasta:
                raise ValueError(f"La lección {n} cita unas líneas no válidas en {archivo}.")
            if hasta - desde + 1 > MAX_LINEAS_CITA:
                raise ValueError(f"La lección {n} cita más de {MAX_LINEAS_CITA} líneas de {archivo}.")
            lineas = fuentes[archivo].splitlines()
            if hasta > len(lineas):
                raise ValueError(f"La lección {n} cita la línea {hasta}, pero {archivo} tiene {len(lineas)}.")
            fragmento = "\n".join(lineas[desde - 1:hasta])
            if not fragmento.strip():
                raise ValueError(f"La lección {n} cita líneas vacías de {archivo}.")
            fragmentos.append({"archivo": archivo, "desde": desde, "hasta": hasta, "texto": fragmento})
        lecciones.append({"n": n, "titulo": titulo.strip(), "resumen": resumen.strip(), "citas": fragmentos})
    return lecciones


# ---- Rutas guardadas ---------------------------------------------------------------------------------
def guardar_ruta(carpeta_datos, carpeta, ia, lecciones, cobertura=None):
    """Guarda una ruta de estudio ya validada en `carpeta_datos` y devuelve su ficha."""
    carpeta_datos = Path(carpeta_datos)
    carpeta_datos.mkdir(parents=True, exist_ok=True, mode=0o700)
    ruta = {"id": secrets.token_hex(6), "carpeta": carpeta, "ia": ia, "creada": time.time(), "lecciones": lecciones}
    if cobertura:
        ruta["cobertura"] = cobertura
    destino = carpeta_datos / f"{ruta['id']}.json"
    tmp = carpeta_datos / f".{ruta['id']}.tmp"
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(ruta, f, ensure_ascii=False)
    os.replace(tmp, destino)
    return ruta


def leer_ruta(carpeta_datos, id_):
    """La ruta guardada con ese id, o None si no existe o está dañada."""
    if not isinstance(id_, str) or not RE_ID_RUTA.match(id_):
        return None
    try:
        datos = json.loads((Path(carpeta_datos) / f"{id_}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return datos if isinstance(datos, dict) and isinstance(datos.get("lecciones"), list) else None


def listar_rutas(carpeta_datos):
    """Fichas resumidas (sin los fragmentos), la más reciente primero."""
    fichas = []
    try:
        nombres = [n for n in os.listdir(carpeta_datos) if n.endswith(".json")]
    except OSError:
        return []
    for nombre in nombres[:MAX_RUTAS * 5]:
        datos = leer_ruta(carpeta_datos, nombre[:-5])
        if datos:
            fichas.append({"id": datos["id"], "carpeta": str(datos.get("carpeta") or ""), "ia": datos.get("ia"),
                           "creada": datos.get("creada") or 0, "lecciones": len(datos["lecciones"]),
                           "cobertura": datos.get("cobertura")})
    return sorted(fichas, key=lambda f: f["creada"], reverse=True)[:MAX_RUTAS]
