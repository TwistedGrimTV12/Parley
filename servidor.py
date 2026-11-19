"""
SupremacyChat: chat grupal local con Claude Code y Antigravity (Gemini).
Solo usa la biblioteca estándar de Python: no hay que instalar nada con pip.

Novedades:
- Respuestas en vivo (el texto aparece mientras se escribe).
- Si una IA empieza su mensaje con ❓, la otra espera a que tú contestes.
- Modelo configurable por IA (se guarda en config.json).
- Etiquetas de skills y herramientas que usa Claude.
- Subir imágenes (se guardan en adjuntos/ y las dos IAs pueden abrirlas).
- Los estilos están en estilos.css (si no existe, usa estilos-basico.css).
- Las dos IAs pueden crear y editar archivos dentro de esta carpeta.
"""

import base64
import difflib
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

PUERTO = 8765
CARPETA = Path(__file__).resolve().parent
ADJUNTOS = CARPETA / "adjuntos"
ARCHIVO_CONFIG = CARPETA / "config.json"
TIEMPO_MAXIMO = 600          # segundos que esperamos a cada IA
MAX_HISTORIAL = 15000        # caracteres de historial que se envían (Windows limita la longitud de los comandos)

CONFIG_INICIAL = {
    "claude_modelo": "",         # vacío = el modelo por defecto de tu cuenta
    "claude_esfuerzo": "",       # low / medium / high / xhigh / max  (vacío = el de tu cuenta)
    "gemini_modelo": "",
    "claude_puede_editar": True, # True = Claude crea/edita archivos sin preguntarte
    "gemini_puede_editar": True, # True = Gemini crea/edita archivos sin preguntarte
    "acceso_pc": True,           # True = las dos IAs ven toda tu carpeta de usuario (C:\Users\...)
    "sin_permisos": False,       # True = ejecutan cualquier comando en tu PC sin preguntar (úsalo con cuidado)
}

HOME = Path.home()
CARPETAS_SKILLS = [p for p in (HOME / ".claude" / "skills", HOME / ".claude" / "plugins") if p.exists()]


def leer_cabecera(archivo):
    """Lee name y description del frontmatter de un SKILL.md (también descripciones en varias líneas)."""
    datos = {}
    try:
        texto = archivo.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return datos
    if not texto.startswith("---"):
        return datos
    lineas = texto.split("---", 2)[1].splitlines()
    clave = None
    for linea in lineas:
        m = re.match(r"^(\w[\w-]*):\s*(.*)$", linea)
        if m:
            clave, valor = m.group(1), m.group(2).strip()
            datos[clave] = "" if valor in (">", "|", ">-", "|-") else valor.strip("\"'")
        elif clave and linea.startswith((" ", "\t")):
            datos[clave] = (datos[clave] + " " + linea.strip()).strip()
    return datos


def leer_skills():
    """Skills de Claude con su descripción (para el menú / y para Gemini)."""
    skills = {}
    for carpeta in CARPETAS_SKILLS:
        for archivo in carpeta.rglob("SKILL.md"):
            cab = leer_cabecera(archivo)
            nombre = cab.get("name") or archivo.parent.name
            descripcion = cab.get("description", "")
            if len(descripcion) > 600:
                descripcion = descripcion[:597].rsplit(" ", 1)[0] + "…"
            origen = "plugin" if "plugins" in archivo.parts else "personal"
            skills.setdefault(nombre, {"nombre": nombre, "descripcion": descripcion, "ruta": str(archivo),
                                       "origen": origen})
    return sorted(skills.values(), key=lambda s: s["nombre"].lower())


INFO_SKILLS = leer_skills()
SKILLS = [s["nombre"] for s in INFO_SKILLS]


def buscar_skill(nombre):
    """Encuentra la skill que el usuario escribió con /nombre (tolera prefijos y erratas)."""
    nombre = nombre.lower().split(":")[-1]
    for s in INFO_SKILLS:
        if s["nombre"].lower().split(":")[-1] == nombre:
            return s
    parecidas = difflib.get_close_matches(nombre, [s["nombre"].lower() for s in INFO_SKILLS], n=1, cutoff=0.8)
    return next((s for s in INFO_SKILLS if s["nombre"].lower() == parecidas[0]), None) if parecidas else None

RE_SLASH = re.compile(r"(?:^|\s)/([\w:.\-]+)")


def skills_en(texto):
    """Todas las /skills escritas en cualquier parte del mensaje (sin repetir)."""
    vistas = []
    for nombre in RE_SLASH.findall(texto or ""):
        s = buscar_skill(nombre)
        if s and s not in vistas:
            vistas.append(s)
    return vistas


historial = []               # {"autor", "texto", "chips": [...], "imagenes": [...], "modelo"}
candado = threading.Lock()


# ---------- utilidades ----------

def buscar(nombre, ruta_windows):
    encontrado = shutil.which(nombre)
    if encontrado:
        return encontrado
    posible = Path(os.path.expandvars(ruta_windows))
    return str(posible) if posible.exists() else None


CLAUDE = buscar("claude", r"%USERPROFILE%\.local\bin\claude.exe")
AGY = buscar("agy", r"%LOCALAPPDATA%\Programs\agy\agy.exe")


def leer_config():
    config = dict(CONFIG_INICIAL)
    try:
        config.update(json.loads(ARCHIVO_CONFIG.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        pass
    return config


def guardar_config(nueva):
    config = leer_config()
    for clave in CONFIG_INICIAL:
        if clave in nueva:
            config[clave] = nueva[clave]
    ARCHIVO_CONFIG.write_text(json.dumps(config, indent=2, ensure_ascii=False), encoding="utf-8")
    return config


def armar_prompt(quien, config):
    otro = "Gemini" if quien == "Claude" else "Claude"
    acceso = (f"También tienes acceso a toda la carpeta del usuario ({HOME}): úsala cuando te lo pida.\n"
              if config.get("acceso_pc") else "")
    if quien == "Gemini" and SKILLS:
        skills = (
            f"Puedes usar las skills de Claude. Son instrucciones en archivos SKILL.md dentro de "
            f"{' y '.join(str(c) for c in CARPETAS_SKILLS)} (búscalas por el nombre de su carpeta). "
            f"Disponibles: {', '.join(SKILLS)}.\n"
            f"Si una encaja con la tarea, lee su SKILL.md y sigue sus pasos. Cuando uses una, escribe sola en una línea "
            f"\"🧩 Skill: <nombre>\" para que el usuario lo vea.\n"
        )
    else:
        skills = ""
    # Si el último mensaje del usuario menciona /skills (en cualquier parte), se lo decimos a la IA.
    ultimo = next((m for m in reversed(historial) if m["autor"] == "Tú"), None)
    for elegida in skills_en(ultimo["texto"] if ultimo else ""):
        skills += (f"En su último mensaje el usuario invocó la skill \"{elegida['nombre']}\" con /. "
                   f"Úsala para responder: lee primero sus instrucciones en {elegida['ruta']} y síguelas.\n")
    lineas = []
    for m in historial:
        linea = f"[{m['autor']}]: {m['texto']}"
        if m.get("imagenes"):
            rutas = ", ".join(str(ADJUNTOS / n) for n in m["imagenes"])
            linea += f"\n(Imágenes adjuntas, ábrelas con tu herramienta de lectura de archivos: {rutas})"
        lineas.append(linea)
    texto = "\n\n".join(lineas)
    if len(texto) > MAX_HISTORIAL:
        texto = "...(mensajes anteriores recortados)...\n\n" + texto[-MAX_HISTORIAL:]
    return (
        f"Estás en SupremacyChat, un chat grupal con el usuario (\"Tú\") y otra IA llamada {otro}. Tú eres {quien}.\n"
        f"Trabajan juntos en la carpeta {CARPETA}: puedes leer, crear y editar archivos ahí.\n"
        f"{acceso}{skills}"
        f"Reglas:\n"
        f"- Responde en español, de forma natural, como en un chat.\n"
        f"- Si {otro} ya respondió, no repitas lo mismo: complementa, corrige o di si estás de acuerdo.\n"
        f"- Si repartes trabajo con {otro}, di claramente qué archivo hace cada uno.\n"
        f"- Si necesitas que el usuario decida o responda algo antes de seguir, empieza tu mensaje con ❓ "
        f"y haz la pregunta. Así {otro} esperará su respuesta.\n"
        f"- Escribe solo tu mensaje, sin poner tu nombre delante.\n\n"
        f"--- Conversación ---\n{texto}\n--- Fin ---\n\n"
        f"Tu respuesta como {quien}:"
    )


# ---------- ejecutar cada IA en vivo ----------

def correr(comando, entrada, enviar, interpretar_linea, avisos=None):
    """Lanza el proceso y va pasando cada línea de salida a interpretar_linea.
    Si se pasa la lista avisos, se le agrega lo que el programa escribió en stderr aunque terminara bien."""
    with tempfile.TemporaryFile(mode="w+", encoding="utf-8", errors="replace") as errores:
        try:
            proc = subprocess.Popen(
                comando, stdin=subprocess.PIPE if entrada is not None else subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=errores, text=True, encoding="utf-8",
                errors="replace", cwd=CARPETA, bufsize=1,
            )
        except OSError as e:
            return f"No pude abrir el programa: {e}"
        vigilante = threading.Timer(TIEMPO_MAXIMO, proc.kill)
        vigilante.start()
        try:
            if entrada is not None:
                proc.stdin.write(entrada)
                proc.stdin.close()
            for linea in proc.stdout:
                interpretar_linea(linea)
            proc.wait()
        finally:
            vigilante.cancel()
        if avisos is not None:
            errores.seek(0)
            avisos.append(errores.read().strip()[-600:])
        if proc.returncode != 0:
            errores.seek(0)
            detalle = errores.read().strip()[-600:]
            return detalle or f"terminó con código {proc.returncode} (¿se pasó del tiempo límite?)"
    return None


def responder_claude(config, enviar):
    comando = [CLAUDE, "-p", "--output-format", "stream-json", "--verbose", "--include-partial-messages"]
    if config.get("claude_modelo"):
        comando += ["--model", config["claude_modelo"]]
    if config.get("claude_esfuerzo"):
        comando += ["--effort", config["claude_esfuerzo"]]
    if config.get("sin_permisos"):
        comando += ["--dangerously-skip-permissions"]
    elif config.get("claude_puede_editar"):
        comando += ["--permission-mode", "acceptEdits"]
    if config.get("acceso_pc"):
        comando += ["--add-dir", str(HOME)]

    estado = {"texto": "", "vio_delta": False, "tras_herramienta": False, "final": None}

    def agregar(t):
        if estado["tras_herramienta"] and estado["texto"]:
            t = "\n\n" + t.lstrip("\n")
        estado["tras_herramienta"] = False
        estado["texto"] += t
        enviar({"t": "texto", "v": t})

    def interpretar(linea):
        try:
            ev = json.loads(linea)
        except ValueError:
            return
        tipo = ev.get("type")
        if tipo == "system" and ev.get("subtype") == "init" and ev.get("model"):
            # Modelo que Claude Code dice que está usando de verdad (no el que pedimos).
            estado["modelo_real"] = ev["model"]
            enviar({"t": "modelo", "v": ev["model"], "real": True})
        elif tipo == "stream_event":
            e = ev.get("event", {})
            d = e.get("delta", {})
            if e.get("type") == "content_block_delta" and d.get("type") == "text_delta":
                estado["vio_delta"] = True
                agregar(d.get("text", ""))
        elif tipo == "assistant":
            for bloque in ev.get("message", {}).get("content", []):
                if bloque.get("type") == "text" and not estado["vio_delta"]:
                    agregar(bloque.get("text", ""))
                elif bloque.get("type") == "tool_use":
                    nombre = bloque.get("name", "?")
                    entrada = bloque.get("input", {}) or {}
                    if nombre == "Skill":
                        enviar({"t": "chip", "tipo": "skill", "v": str(entrada.get("skill", "skill"))})
                    else:
                        detalle = entrada.get("file_path") or entrada.get("command") or entrada.get("pattern") or ""
                        etiqueta = f"{nombre}: {Path(str(detalle)).name}" if detalle else nombre
                        enviar({"t": "chip", "tipo": "herramienta", "v": etiqueta[:60]})
                    estado["tras_herramienta"] = True
            estado["vio_delta"] = False
        elif tipo == "result":
            estado["final"] = ev.get("result")
            if ev.get("is_error"):
                estado["error"] = ev.get("result") or "error desconocido"

    error = correr(comando, armar_prompt("Claude", config), enviar, interpretar)
    if not estado["texto"] and estado["final"]:
        agregar(estado["final"])
    return estado["texto"].strip(), error or estado.get("error"), estado.get("modelo_real")


def responder_gemini(config, enviar):
    comando = [AGY]
    if config.get("gemini_modelo"):
        comando += ["--model", config["gemini_modelo"]]
    if config.get("sin_permisos"):
        comando += ["--dangerously-skip-permissions"]
    elif not config.get("gemini_puede_editar"):
        comando += ["--mode", "plan"]   # solo lectura
    # Ojo: NO usar "--mode accept-edits". En modo -p agy niega en silencio cualquier comando
    # ("headless mode cannot prompt") y Gemini termina sin responder. El modo por defecto ya
    # deja crear/editar archivos y ejecutar comandos.
    if config.get("acceso_pc"):
        comando += ["--add-dir", str(HOME)]
    # stream-json: el texto llega en vivo y vemos cada herramienta. En modo texto agy solo imprime
    # al final (o nada si su último paso fue una herramienta), y el chat parecía muerto.
    comando += ["--output-format", "stream-json"]
    comando += ["-p", armar_prompt("Gemini", config)]   # agy necesita el mensaje como argumento, al final
    estado = {"texto": "", "linea": "", "a_medias": False, "tras_herramienta": False,
              "final": None, "error": None, "pasos": set()}
    MARCA = "🧩 Skill:"

    def emitir(t):
        if estado["tras_herramienta"] and estado["texto"]:
            t = "\n\n" + t.lstrip("\n")
        estado["tras_herramienta"] = False
        estado["texto"] += t
        enviar({"t": "texto", "v": t})

    def procesar_linea(linea):
        limpia = linea.strip()
        if limpia.startswith(MARCA):                # Gemini avisa que usa una skill → etiqueta
            enviar({"t": "chip", "tipo": "skill", "v": limpia[len(MARCA):].strip()[:60]})
        else:
            emitir(linea)

    def agregar(delta):
        """Pasa el texto en vivo, pero retiene el inicio de línea por si es la marca de skill."""
        estado["linea"] += delta
        while "\n" in estado["linea"]:
            linea, estado["linea"] = estado["linea"].split("\n", 1)
            if estado["a_medias"]:
                emitir(linea + "\n")
            else:
                procesar_linea(linea + "\n")
            estado["a_medias"] = False
        resto = estado["linea"]
        if resto and (estado["a_medias"] or not (MARCA.startswith(resto.lstrip()) or resto.lstrip().startswith(MARCA))):
            emitir(resto)
            estado["linea"], estado["a_medias"] = "", True

    def interpretar(linea):
        try:
            ev = json.loads(linea)
        except ValueError:
            return
        if ev.get("event") == "step_update":
            paso = ev.get("step_update", {})
            if paso.get("step_type") == "agent_response" and paso.get("text_delta"):
                agregar(paso["text_delta"])
            elif paso.get("step_type") == "tool" and paso.get("step_index") not in estado["pasos"]:
                estado["pasos"].add(paso.get("step_index"))
                nombre = paso.get("tool_name") or "herramienta"
                params = (paso.get("tool_info") or {}).get("parameters") or {}
                detalle = next((str(v) for v in params.values() if isinstance(v, str) and v.strip()), "")
                if detalle and ("\\" in detalle or "/" in detalle) and " " not in detalle and "\n" not in detalle:
                    detalle = Path(detalle).name or detalle
                if "SKILL.md" in str(params):
                    enviar({"t": "chip", "tipo": "skill", "v": Path(str(params).split("SKILL.md")[0].rstrip("\\/")).name[:60]})
                etiqueta = f"{nombre}: {detalle}" if detalle else nombre
                enviar({"t": "chip", "tipo": "herramienta", "v": etiqueta[:60]})
                estado["tras_herramienta"] = True
        elif ev.get("event") == "result":
            r = ev.get("result", {})
            estado["final"] = r.get("response")
            if r.get("status") not in (None, "SUCCESS"):
                estado["error"] = r.get("error") or f"agy terminó con estado {r.get('status')}"

    avisos = []
    error = correr(comando, None, enviar, interpretar, avisos)
    if estado["linea"]:                             # lo que quedó sin salto de línea al final
        (emitir if estado["a_medias"] else procesar_linea)(estado["linea"])
    if not estado["texto"].strip() and estado["final"]:
        emitir(estado["final"])
    error = estado["error"] or error
    if not estado["texto"].strip() and not error:
        error = ("Gemini terminó sin escribir respuesta. "
                 + (f"Aviso de agy: {avisos[0]}" if avisos and avisos[0] else "Pídele que continúe o que resuma lo que hizo."))
    # agy no informa el modelo en su salida; si respondió bien, es el que pedimos (agy rechaza IDs que no existen).
    return estado["texto"].strip(), error, None


# ---------- servidor web ----------

ESFUERZOS = {"low": "bajo", "medium": "medio", "high": "alto", "xhigh": "muy alto", "max": "máximo"}

TIPOS = {".css": "text/css", ".js": "text/javascript", ".png": "image/png", ".jpg": "image/jpeg",
         ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp", ".html": "text/html"}


EXT_IMAGEN = (".png", ".jpg", ".jpeg", ".gif", ".webp")
RE_RUTA_IMAGEN = re.compile(r"(?:file:///)?([A-Za-z]:[\\/][^\s()<>\"'`\]\[]+?\.(?:png|jpe?g|gif|webp))", re.I)


def imagenes_de(texto):
    """Busca rutas a imágenes locales en la respuesta de una IA (p. ej. las que genera Gemini),
    las copia a 'adjuntos' y devuelve sus nombres para mostrarlas en el chat."""
    nombres = []
    for m in RE_RUTA_IMAGEN.finditer(texto or ""):
        origen = Path(unquote(m.group(1)))
        try:
            if not origen.is_file() or origen.suffix.lower() not in EXT_IMAGEN:
                continue
            ADJUNTOS.mkdir(exist_ok=True)
            nombre = re.sub(r"[^\w.\-]", "_", origen.name)
            if (ADJUNTOS / nombre).resolve() != origen.resolve():
                shutil.copyfile(origen, ADJUNTOS / nombre)
        except OSError:
            continue
        if nombre not in nombres:
            nombres.append(nombre)
    return nombres


CACHE_MODELOS = 60           # segundos que se reutiliza la lista antes de volver a preguntar
_modelos = {"claude": (0, []), "gemini": (0, [])}   # ia -> (hora, [{"id", "nombre", "desc"}])
RESPALDO_CLAUDE = [{"id": a, "nombre": a.capitalize(), "desc": "alias"} for a in ("opus", "sonnet", "haiku")]


def _pedir_modelos_claude():
    """Pregunta a Claude Code qué modelos tiene tu cuenta, con el mismo 'initialize' que usa el Agent SDK.
    No gasta tokens: no se envía ningún mensaje al modelo."""
    try:
        proc = subprocess.Popen(
            [CLAUDE, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
            encoding="utf-8", errors="replace", cwd=CARPETA)
    except OSError:
        return []
    vigilante = threading.Timer(45, proc.kill)
    vigilante.start()
    modelos = []
    try:
        proc.stdin.write(json.dumps({"type": "control_request", "request_id": "modelos",
                                     "request": {"subtype": "initialize"}}) + "\n")
        proc.stdin.flush()
        for linea in proc.stdout:
            try:
                ev = json.loads(linea)
            except ValueError:
                continue
            if ev.get("type") == "control_response":
                datos = (ev.get("response") or {}).get("response") or {}
                for m in datos.get("models") or []:
                    if isinstance(m, dict) and m.get("value"):
                        modelos.append({"id": m["value"], "nombre": m.get("displayName") or m["value"],
                                        "desc": m.get("description", ""),
                                        "real": m.get("resolvedModel") or "",
                                        "niveles": m.get("supportedEffortLevels") or []})
                    elif isinstance(m, str):
                        modelos.append({"id": m, "nombre": m, "desc": ""})
                break
    except OSError:
        pass
    finally:
        vigilante.cancel()
        proc.kill()
    return modelos


def _pedir_modelos_gemini():
    """Modelos que ofrece `agy models` en este momento."""
    try:
        r = subprocess.run([AGY, "models"], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=60, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return []
    modelos = []
    for linea in r.stdout.splitlines():
        partes = linea.strip(" -*•\t").split(None, 1)
        if not partes:
            continue
        m = partes[0].strip("`,:")
        # Solo identificadores tipo "gemini-3-pro"; se descartan títulos y frases.
        if len(m) < 60 and re.match(r"^[\w.\-/:]+$", m) and re.search(r"[\d-]", m) and m not in [x["id"] for x in modelos]:
            modelos.append({"id": m, "nombre": m, "desc": partes[1].strip(" -:()") if len(partes) > 1 else ""})
    return modelos[:40]


def modelos(ia, refrescar=False):
    """Lista de modelos de una IA, consultada al cliente real (con caché corta)."""
    hora, lista = _modelos[ia]
    if lista and not refrescar and time.time() - hora < CACHE_MODELOS:
        return lista
    if ia == "claude":
        lista = (_pedir_modelos_claude() if CLAUDE else []) or RESPALDO_CLAUDE
    else:
        lista = _pedir_modelos_gemini() if AGY else []
    _modelos[ia] = (time.time(), lista)
    return lista


def todos_los_modelos(refrescar=False):
    """Pide los modelos a las dos IAs a la vez (cada consulta tarda unos segundos)."""
    res = {}
    hilos = [threading.Thread(target=lambda ia=ia: res.__setitem__(ia, modelos(ia, refrescar))) for ia in ("claude", "gemini")]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    return res


class Manejador(BaseHTTPRequestHandler):
    def _json(self, datos, codigo=200):
        cuerpo = json.dumps(datos, ensure_ascii=False).encode("utf-8")
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def _archivo(self, ruta):
        if not ruta.is_file():
            return self.send_error(404)
        cuerpo = ruta.read_bytes()
        self.send_response(200)
        tipo = TIPOS.get(ruta.suffix.lower(), "application/octet-stream")
        self.send_header("Content-Type", tipo + ("; charset=utf-8" if tipo.startswith("text") else ""))
        self.send_header("Content-Length", str(len(cuerpo)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(cuerpo)

    def _leer(self):
        largo = int(self.headers.get("Content-Length", 0))
        return json.loads(self.rfile.read(largo) or b"{}")

    def do_GET(self):
        ruta = unquote(self.path.split("?")[0])
        if ruta in ("/", "/index.html"):
            self._archivo(CARPETA / "index.html")
        elif ruta == "/estilos.css":
            propio = CARPETA / "estilos.css"
            self._archivo(propio if propio.exists() else CARPETA / "estilos-basico.css")
        elif ruta.startswith("/adjuntos/"):
            nombre = Path(ruta).name            # evita salir de la carpeta adjuntos
            self._archivo(ADJUNTOS / nombre)
        elif ruta == "/estado":
            self._json({"claude": bool(CLAUDE), "gemini": bool(AGY), "historial": historial, "config": leer_config()})
        elif ruta == "/skills":
            self._json({"skills": [{k: s[k] for k in ("nombre", "descripcion", "origen")} for s in INFO_SKILLS]})
        elif ruta == "/modelos":
            self._json(todos_los_modelos(refrescar="refrescar=1" in self.path))
        else:
            self.send_error(404)

    def do_POST(self):
        ruta = self.path.split("?")[0]
        if ruta == "/mensaje":
            datos = self._leer()
            texto = str(datos.get("texto", "")).strip()
            imagenes = [Path(n).name for n in datos.get("imagenes", []) if (ADJUNTOS / Path(n).name).exists()]
            if texto or imagenes:
                with candado:
                    historial.append({"autor": "Tú", "texto": texto, "imagenes": imagenes, "chips": []})
            self._json({"ok": True})
        elif ruta == "/subir":
            datos = self._leer()
            ADJUNTOS.mkdir(exist_ok=True)
            nombre = re.sub(r"[^\w.\-]", "_", Path(str(datos.get("nombre", "imagen.png"))).name)
            nombre = f"{int(time.time() * 1000)}_{nombre}"
            contenido = str(datos.get("datos", ""))
            contenido = contenido.split(",", 1)[-1]          # quita el "data:image/png;base64,"
            (ADJUNTOS / nombre).write_bytes(base64.b64decode(contenido))
            self._json({"nombre": nombre})
        elif ruta == "/config":
            self._json(guardar_config(self._leer()))
        elif ruta == "/reiniciar":
            with candado:
                historial.clear()
            self._json({"ok": True})
        elif ruta == "/responder":
            self._responder(self._leer())
        else:
            self.send_error(404)

    def _responder(self, datos):
        """Responde en vivo: una línea JSON por cada trozo de texto o herramienta."""
        quien = "Claude" if datos.get("ia") == "claude" else "Gemini"
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        chips = []

        def enviar(evento):
            if evento.get("t") == "chip":
                chips.append({"tipo": evento["tipo"], "v": evento["v"]})
            try:
                self.wfile.write((json.dumps(evento, ensure_ascii=False) + "\n").encode("utf-8"))
                self.wfile.flush()
            except OSError:
                pass  # el navegador se cerró; seguimos para guardar el historial

        with candado:
            config = leer_config()
            pedido = config.get(f"{quien.lower()}_modelo") or "por defecto"
            esfuerzo = ESFUERZOS.get(config.get("claude_esfuerzo", "")) if quien == "Claude" else ""
            extra = f" · esfuerzo {esfuerzo}" if esfuerzo else ""
            enviar({"t": "inicio", "modelo": pedido + extra})
            real = None
            if quien == "Claude" and not CLAUDE:
                texto, error = "", "No encuentro Claude Code. Revisa que `claude --version` funcione en CMD."
            elif quien == "Gemini" and not AGY:
                texto, error = "", "No encuentro Antigravity CLI (agy). Revisa que `agy --version` funcione en CMD."
            else:
                funcion = responder_claude if quien == "Claude" else responder_gemini
                texto, error, real = funcion(config, enviar)
            if error and not texto:
                texto = f"⚠️ {quien} devolvió un error:\n{error}"
            # "✓" = el modelo lo confirmó la propia IA; sin ✓ es solo el que pediste.
            modelo = (f"✓ {real}" if real else pedido) + extra
            imagenes = imagenes_de(texto)
            historial.append({"autor": quien, "texto": texto, "chips": chips, "modelo": modelo,
                              "modelo_real": bool(real), "imagenes": imagenes})
        enviar({"t": "fin", "texto": texto, "modelo": modelo, "real": bool(real), "imagenes": imagenes,
                "error": bool(error and texto.startswith("⚠️"))})

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    print("SupremacyChat")
    print(f"  Claude Code: {'OK - ' + CLAUDE if CLAUDE else 'NO ENCONTRADO'}")
    print(f"  Antigravity (agy): {'OK - ' + AGY if AGY else 'NO ENCONTRADO'}")
    print(f"  Estilos: {'estilos.css' if (CARPETA / 'estilos.css').exists() else 'estilos-basico.css'}")
    print(f"\nAbre en tu navegador: http://localhost:{PUERTO}")
    print("Para apagarlo, cierra esta ventana o pulsa Ctrl + C.\n")
    ThreadingHTTPServer(("127.0.0.1", PUERTO), Manejador).serve_forever()
