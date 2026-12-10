"""Espacios Git: una conversación trabaja en su propia rama, en un worktree aparte del repo del usuario.
Las IAs editan ahí sin tocar la copia de trabajo del usuario. Commit, push y PR solo los hace Parley cuando el
usuario lo aprueba desde la interfaz; las IAs no pueden (el .git del repo les queda en solo lectura).

Idea inspirada en DevAgents (Apache-2.0, ver NOTICE); código escrito desde cero.

Seguridad: el worktree es escribible por la IA, así que su archivo `.git` no es de fiar (podría apuntar a un
gitdir con una config que ejecute código). Parley siempre llama a Git con `--git-dir` y `--work-tree`
explícitos, sin hooks ni fsmonitor, y antes de cada operación comprueba que la config del repo no defina nada
que lance programas (ver mejor_de_n._repo_seguro).
"""
import hashlib
import json
import os
import re
import secrets
import shutil
import tempfile
import time
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit

import mejor_de_n
from mejor_de_n import ErrorEspacio

LIMITE_DIFF = 200 * 1024
MAX_MENSAJE = 5000
MAX_COMMITS = 50
MAX_CAMBIOS = 2000      # lo que se enseña en la interfaz; el commit incluye todo igualmente
# push solo por https o ssh: con file:// o ext:: el push ejecutaría hooks o comandos del repo destino
_GIT_PUSH = ["-c", "protocol.allow=never", "-c", "protocol.https.allow=always", "-c", "protocol.ssh.allow=always"]
_EXTRA_RAPIDO = ["-c", "submodule.recurse=false", "-c", "status.submoduleSummary=false",
                 "-c", "core.quotePath=false", "-c", "commit.verbose=false"]


def carpeta_por_defecto() -> Path:
    custom = os.environ.get("CHAT_IAS_ESPACIOS")
    if custom:
        return Path(custom).expanduser()
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or str(Path.home())
        return Path(base) / "Parley" / "espacios"
    xdg = (os.environ.get("XDG_DATA_HOME") or "").strip()
    return (Path(xdg).expanduser() if xdg else Path.home() / ".local" / "share") / "parley" / "espacios"


def _slug(texto: str, maximo=32) -> str:
    t = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode().lower()
    t = re.sub(r"[^a-z0-9]+", "-", t).strip("-")
    return (t[:maximo].rstrip("-")) or "tarea"


def _gitdir_de_worktree(destino: Path, repo: Path) -> Path:
    """Lee el `.git` recién creado por `git worktree add` (aún no lo ha tocado ninguna IA)."""
    contenido = (destino / ".git").read_text(encoding="utf-8").strip()
    if not contenido.startswith("gitdir:"):
        raise ErrorEspacio("git worktree no dejó un .git válido.")
    gitdir = Path(contenido[len("gitdir:"):].strip())
    if not gitdir.is_absolute():
        gitdir = (destino / gitdir)
    gitdir = gitdir.resolve()
    comun = (repo / ".git").resolve()
    if comun not in gitdir.parents:
        raise ErrorEspacio("El worktree quedó fuera del repo.")
    return gitdir


def _git(rec, args, timeout=60, extra=(), entorno=None, entrada=None):
    """Git sobre el worktree del espacio, sin fiarse de su `.git`."""
    repo = Path(rec["repo"])
    if not mejor_de_n._repo_seguro(repo) or (Path(rec["gitdir"]) / "config.worktree").exists():
        raise ErrorEspacio("La configuración del repo define programas que Git ejecutaría (filtros, hooks, "
                           "editores…). Por seguridad Parley no lo toca: revisa .git/config.")
    return _git_crudo(["--git-dir", rec["gitdir"], "--work-tree", rec["ruta"], *extra, *_EXTRA_RAPIDO, *args],
                      rec["ruta"], timeout=timeout, entorno=entorno, entrada=entrada)


def _git_crudo(args, cwd, timeout=60, entorno=None, entrada=None):
    import subprocess
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["GIT_TERMINAL_PROMPT"] = "0"
    env.update(entorno or {})
    entrada_kw = {"input": entrada} if entrada is not None else {"stdin": subprocess.DEVNULL}
    return subprocess.run(["git", *mejor_de_n._GIT_SEGURO, *args], cwd=str(cwd), capture_output=True,
                          timeout=timeout, env=env, **entrada_kw)


def _texto(salida: bytes) -> str:
    return salida.decode("utf-8", "replace")


_RE_CREDENCIALES = re.compile(r"://[^/@\s]+@")


def _sin_credenciales(texto: str) -> str:
    return _RE_CREDENCIALES.sub("://", texto)


def _error_git(r, que) -> ErrorEspacio:
    detalle = _sin_credenciales(_texto(r.stderr)).strip().splitlines()
    return ErrorEspacio(f"{que}: " + (" ".join(detalle[-3:])[:400] if detalle else "Git no dio detalle."))


def crear(proyecto, conv_id, titulo="", raiz_permitida=None, carpeta=None):
    """Crea la rama `parley/<tarea>-<id>` desde HEAD y su worktree. Devuelve el registro (dict serializable)."""
    proyecto = Path(proyecto).resolve()
    if not proyecto.is_dir():
        raise ErrorEspacio("La carpeta del proyecto no existe.")
    if not shutil.which("git"):
        raise ErrorEspacio("No encuentro Git instalado.")
    repo = mejor_de_n._raiz_git(proyecto)
    if repo is None:
        raise ErrorEspacio("Esa carpeta no está dentro de un repo Git. Usa «git init» o elige otra.")
    if raiz_permitida is not None:
        raiz = Path(raiz_permitida).resolve()
        if repo != raiz and raiz not in repo.parents:
            raise ErrorEspacio("El repo empieza fuera de la carpeta de trabajo: elige un repo propio del proyecto.")
    if not (repo / ".git").is_dir():
        raise ErrorEspacio("Ese repo ya es un worktree o un submódulo: elige el repo principal.")
    if not mejor_de_n._repo_seguro(repo):
        raise ErrorEspacio("La configuración del repo define programas que Git ejecutaría (filtros, hooks, "
                           "editores…). Por seguridad Parley no crea espacios en él.")
    r = _git_crudo(["rev-parse", "--verify", "--quiet", "HEAD^{commit}"], repo)
    if r.returncode != 0:
        raise ErrorEspacio("El repo no tiene ningún commit todavía: haz el primero antes de crear un espacio.")
    base = _texto(r.stdout).strip()
    sufijo = secrets.token_hex(3)
    rama = f"parley/{_slug(titulo)}-{sufijo}"
    if _git_crudo(["check-ref-format", "--branch", rama], repo).returncode != 0:
        rama = f"parley/tarea-{sufijo}"
    carpeta = Path(carpeta or carpeta_por_defecto())
    carpeta.mkdir(parents=True, exist_ok=True, mode=0o700)
    destino = carpeta / f"{_slug(repo.name, 24)}-{sufijo}"
    r = _git_crudo(["worktree", "add", "-b", rama, str(destino), base], repo, timeout=300)
    if r.returncode != 0:
        mejor_de_n._borrar(destino)
        raise _error_git(r, "git worktree falló")
    try:
        gitdir = _gitdir_de_worktree(destino, repo)
    except (OSError, ErrorEspacio):
        _git_crudo(["worktree", "remove", "--force", str(destino)], repo)
        _git_crudo(["branch", "-D", rama], repo)
        mejor_de_n._borrar(destino)
        raise
    _git_crudo(["worktree", "lock", "--reason", "Parley: espacio de una conversación", str(destino)], repo)
    sucio = bool(_texto(_git_crudo(["status", "--porcelain", "--untracked-files=no", "--ignore-submodules=all"],
                                   repo).stdout).strip())
    rel = proyecto.relative_to(repo).as_posix()
    return {"conv": str(conv_id), "repo": str(repo), "proyecto": "" if rel == "." else rel, "rama": rama,
            "base": base, "ruta": str(destino), "gitdir": str(gitdir), "creado": int(time.time()),
            "sucio_al_crear": sucio, "pr_url": None, "publicado": None}


def carpeta_ia(rec) -> Path:
    """Donde trabaja la IA: la subcarpeta del proyecto dentro del worktree (o su raíz)."""
    raiz = Path(rec["ruta"])
    return raiz / rec["proyecto"] if rec.get("proyecto") else raiz


def existe(rec) -> bool:
    return Path(rec["ruta"]).is_dir() and Path(rec["gitdir"]).is_dir()


_ESTADOS = {"?": "nuevo", "A": "nuevo", "D": "borrado"}


def cambios(rec):
    """Cambios sin commit del espacio respecto a su último commit: [{ruta, estado}]."""
    r = _git(rec, ["status", "--porcelain=v1", "-z", "--untracked-files=all", "--ignore-submodules=all",
                   "--no-renames"])
    if r.returncode != 0:
        raise _error_git(r, "git status falló")
    lista = []
    for item in _texto(r.stdout).split("\0"):
        if len(item) < 4:
            continue
        xy, ruta = item[:2], item[3:]
        letra = next((c for c in xy if c in _ESTADOS), None)
        c = {"ruta": ruta, "estado": _ESTADOS.get(letra, "modificado")}
        if ruta.endswith("/"):
            c["tipo"] = "repo"          # carpeta con su propio .git: Git la guardaría como submódulo sin contenido
        elif os.path.islink(os.path.join(rec["ruta"], ruta)):
            c["tipo"] = "enlace"
        lista.append(c)
    return sorted(lista, key=lambda c: c["ruta"])


def huella(rec, lista) -> str:
    """Resumen de los cambios tal como están en el disco. El commit solo se hace si no ha cambiado desde
    que el usuario los revisó (una IA en segundo plano podría seguir escribiendo)."""
    h = hashlib.sha256()
    raiz = rec["ruta"]
    for c in lista:
        try:
            st = os.lstat(os.path.join(raiz, c["ruta"]))
            firma = f"{st.st_mode}:{st.st_size}:{st.st_mtime_ns}"
        except OSError:
            firma = "-"
        h.update(f"{c['ruta']}\0{c['estado']}\0{firma}\n".encode("utf-8", "surrogateescape"))
    return h.hexdigest()[:32]


def commits(rec):
    """Commits de la rama del espacio que no están en la base: [{sha, titulo}] del más nuevo al más viejo."""
    r = _git(rec, ["log", f"--max-count={MAX_COMMITS}", "--format=%H%x1f%s%x1e", f"{rec['base']}..HEAD"])
    if r.returncode != 0:
        raise _error_git(r, "git log falló")
    salida = []
    for bloque in _texto(r.stdout).split("\x1e"):
        bloque = bloque.strip()
        if "\x1f" in bloque:
            sha, titulo = bloque.split("\x1f", 1)
            salida.append({"sha": sha, "titulo": titulo})
    return salida


def _lado(datos):
    if datos is None:
        return "", 0
    if len(datos) > LIMITE_DIFF or b"\0" in datos:
        return None, len(datos)
    try:
        return datos.decode("utf-8"), len(datos)
    except UnicodeDecodeError:
        return None, len(datos)


def diff(rec, ruta):
    """{antes, despues} de un archivo con cambios sin commit, o {binario, tamano_antes, tamano_despues}."""
    mejor_de_n._partes(ruta)
    if ruta not in {c["ruta"] for c in cambios(rec)}:
        raise ErrorEspacio("Ese archivo no tiene cambios en el espacio.")
    antes, ta = None, 0
    r = _git(rec, ["cat-file", "-s", f"HEAD:{ruta}"])
    if r.returncode == 0:
        ta = int(_texto(r.stdout).strip() or 0)
        if ta <= LIMITE_DIFF:
            r = _git(rec, ["cat-file", "blob", f"HEAD:{ruta}"])
            antes = r.stdout if r.returncode == 0 else None
    completa = os.path.join(rec["ruta"], ruta)
    if os.path.islink(completa):
        destino = os.readlink(completa)
        return {"antes": _lado(antes)[0] or "", "despues": destino,
                "aviso": f"Es un enlace simbólico a «{destino}». Git guarda el enlace, no el archivo al que apunta."}
    leido = mejor_de_n._leer_seguro(Path(rec["ruta"]), ruta)
    if ta > LIMITE_DIFF:
        return {"binario": True, "tamano_antes": ta, "tamano_despues": len(leido[0]) if leido else 0}
    (a, ta), (d, td) = _lado(antes), _lado(leido[0] if leido else None)
    if a is None or d is None:
        return {"binario": True, "tamano_antes": ta, "tamano_despues": td}
    return {"antes": a, "despues": d}


def commit(rec, mensaje, huella_revisada=None):
    """Confirma todos los cambios del espacio con el mensaje del usuario. Devuelve el sha.
    Con `huella_revisada`, solo si los cambios siguen siendo los que el usuario revisó."""
    mensaje = (mensaje or "").strip()
    if not mensaje:
        raise ErrorEspacio("Escribe un mensaje para el commit.")
    if len(mensaje) > MAX_MENSAJE or "\0" in mensaje:
        raise ErrorEspacio("El mensaje del commit es demasiado largo.")
    lista = cambios(rec)
    if not lista:
        raise ErrorEspacio("No hay cambios que confirmar.")
    anidados = [c["ruta"] for c in lista if c.get("tipo") == "repo"]
    if anidados:
        raise ErrorEspacio("Hay carpetas con su propio repo Git dentro del espacio (" + ", ".join(anidados[:3])
                           + "). Git las guardaría sin su contenido: bórralas o muévelas antes del commit.")
    if huella_revisada is not None and huella_revisada != huella(rec, lista):
        raise ErrorEspacio("Los archivos cambiaron desde que los revisaste. Vuelve a mirarlos antes del commit.")
    r = _git(rec, ["add", "-A", "--", "."], timeout=120)
    if r.returncode != 0:
        raise _error_git(r, "git add falló")
    r = _git(rec, ["commit", "--no-verify", "-q", "-F", "-"], timeout=120, entrada=mensaje.encode("utf-8"))
    if r.returncode != 0:
        _git(rec, ["reset", "-q"])
        raise _error_git(r, "git commit falló")
    return _texto(_git(rec, ["rev-parse", "HEAD"]).stdout).strip()


def _url_publica(url: str) -> str:
    """URL del remoto sin usuario ni contraseña (para enseñarla)."""
    if "://" in url:
        p = urlsplit(url)
        host = p.hostname or ""
        if p.port:
            host += f":{p.port}"
        return f"{p.scheme}://{host}{p.path}"
    return url


def remoto(rec):
    """{"nombre", "url"} del remoto al que se subiría (origin, o el único que haya), o None."""
    r = _git(rec, ["remote"])
    nombres = [n.strip() for n in _texto(r.stdout).splitlines() if n.strip()]
    nombre = "origin" if "origin" in nombres else (nombres[0] if len(nombres) == 1 else None)
    if not nombre or not re.fullmatch(r"\w[\w.-]*", nombre):
        return None
    r = _git(rec, ["remote", "get-url", "--push", nombre])
    url = _texto(r.stdout).strip()
    return {"nombre": nombre, "url": _url_publica(url)} if r.returncode == 0 and url else None


_RE_SCP = re.compile(r"^(?:[\w.-]+@)?([\w.-]+):(?!//)(.+)$")


def _repo_github(url: str):
    """owner/nombre si el remoto es de github.com (https o ssh); None si no."""
    if "://" in url:
        p = urlsplit(url)
        host, ruta = (p.hostname or "").lower(), p.path
    else:
        m = _RE_SCP.match(url)
        if not m:
            return None
        host, ruta = m.group(1).lower(), m.group(2)
    if host not in ("github.com", "ssh.github.com"):
        return None
    partes = [x for x in ruta.strip("/").removesuffix(".git").split("/") if x]
    if len(partes) != 2 or not all(re.fullmatch(r"[\w.-]+", x) for x in partes):
        return None
    return "/".join(partes)


def _protocolo_permitido(url: str) -> bool:
    if "://" in url:
        return urlsplit(url).scheme.lower() in ("https", "ssh")
    m = _RE_SCP.match(url)
    # «ext::cmd», «fd::…» y similares son transportes remotos de Git, no host:ruta.
    return bool(m) and "::" not in url and not url.startswith(("/", ".", "-"))


def publicar(rec, titulo, cuerpo=""):
    """Sube la rama al remoto y, si es de GitHub y está `gh`, abre el PR. Devuelve {"url", "aviso"}."""
    titulo = (titulo or "").strip()
    if not titulo or len(titulo) > 300 or "\0" in titulo:
        raise ErrorEspacio("Escribe un título para el PR (máximo 300 caracteres).")
    cuerpo = (cuerpo or "").strip()
    if len(cuerpo) > 20000 or "\0" in cuerpo:
        raise ErrorEspacio("La descripción del PR es demasiado larga.")
    if not commits(rec):
        raise ErrorEspacio("La rama no tiene commits nuevos: haz un commit antes de subirla.")
    rem = remoto(rec)
    if not rem:
        raise ErrorEspacio("El repo no tiene un remoto «origin» al que subir la rama.")
    r = _git(rec, ["remote", "get-url", "--push", rem["nombre"]])
    url_real = _texto(r.stdout).strip()
    if not _protocolo_permitido(url_real):
        raise ErrorEspacio("Solo se sube por https o ssh; ese remoto usa otro protocolo.")
    r = _git(rec, ["push", "--porcelain", "-u", rem["nombre"], f"HEAD:refs/heads/{rec['rama']}"], timeout=180,
             extra=_GIT_PUSH)
    if r.returncode != 0:
        raise _error_git(r, "git push falló")
    gh_repo = _repo_github(url_real)
    if not gh_repo:
        return {"url": None, "aviso": f"Rama subida a {rem['url']}. Abre el PR desde tu servicio de Git."}
    compara = f"https://github.com/{gh_repo}/compare/{rec['rama']}?expand=1"
    gh = shutil.which("gh")
    if not gh:
        return {"url": compara, "aviso": "Rama subida. No encuentro «gh»: abre el PR desde este enlace."}
    import subprocess
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    # gh lanza git por dentro: que use el gitdir real, nunca el .git del worktree
    env.update({"GH_PROMPT_DISABLED": "1", "GIT_TERMINAL_PROMPT": "0", "NO_COLOR": "1",
                "GIT_DIR": rec["gitdir"], "GIT_WORK_TREE": rec["ruta"],
                "GIT_CONFIG_COUNT": "2", "GIT_CONFIG_KEY_0": "core.hooksPath", "GIT_CONFIG_VALUE_0": os.devnull,
                "GIT_CONFIG_KEY_1": "core.fsmonitor", "GIT_CONFIG_VALUE_1": "false"})
    try:
        r = subprocess.run([gh, "pr", "create", "--repo", gh_repo, "--head", rec["rama"], "--title", titulo,
                            "--body", cuerpo or titulo], cwd=tempfile.gettempdir(), capture_output=True,
                           timeout=120, stdin=subprocess.DEVNULL, env=env)
    except (OSError, subprocess.SubprocessError):
        return {"url": compara, "aviso": "Rama subida, pero «gh» no respondió: abre el PR desde este enlace."}
    salida = _texto(r.stdout).strip().splitlines()
    url = next((x.strip() for x in reversed(salida) if x.strip().startswith("https://")), None)
    if r.returncode != 0 or not url:
        return {"url": compara, "aviso": "Rama subida, pero «gh» no pudo abrir el PR ("
                + (_sin_credenciales(_texto(r.stderr)).strip().splitlines() or ["sin detalle"])[-1][:200] + "). Ábrelo desde este enlace."}
    return {"url": url, "aviso": None}


def cerrar(rec, borrar_rama=False):
    """Quita el worktree. La rama se conserva salvo que se pida borrarla."""
    repo = Path(rec["repo"])
    ruta = Path(rec["ruta"])
    if repo.is_dir():
        _git_crudo(["worktree", "unlock", str(ruta)], repo)
        _git_crudo(["worktree", "remove", "--force", "--force", str(ruta)], repo, timeout=120)
    if _ruta_propia(rec):
        mejor_de_n._borrar(ruta)
    if repo.is_dir():
        _git_crudo(["worktree", "prune"], repo)
        if borrar_rama:
            r = _git_crudo(["branch", "-D", rec["rama"]], repo)
            if r.returncode != 0 and _git_crudo(["rev-parse", "--verify", "--quiet",
                                                 f"refs/heads/{rec['rama']}"], repo).returncode == 0:
                raise _error_git(r, "No pude borrar la rama")


class Registro:
    """Espacios por conversación, guardados en un JSON (sobreviven a reinicios de Parley)."""

    def __init__(self, archivo: Path):
        self.archivo = Path(archivo)
        self.datos = {}
        try:
            datos = json.loads(self.archivo.read_text(encoding="utf-8"))
            if isinstance(datos, dict):
                self.datos = {k: v for k, v in datos.items() if isinstance(v, dict) and _registro_valido(v)}
        except (OSError, ValueError):
            pass

    def guardar(self):
        self.archivo.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.archivo.with_name(self.archivo.name + f".{os.getpid()}.tmp")
        fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(self.datos, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.archivo)


_CAMPOS = ("conv", "repo", "rama", "base", "ruta", "gitdir")


def _registro_valido(rec) -> bool:
    if not (all(isinstance(rec.get(c), str) and rec.get(c) for c in _CAMPOS)
            and isinstance(rec.get("proyecto", ""), str)):
        return False
    if not rec["rama"].startswith("parley/") or ".." in rec["rama"]:
        return False
    worktrees = Path(rec["repo"]) / ".git" / "worktrees"
    return Path(rec["gitdir"]).parent == worktrees


def _ruta_propia(rec) -> bool:
    """Solo se borra a mano una carpeta que Git registró como este worktree o que está en la carpeta de espacios."""
    ruta = Path(rec["ruta"])
    try:
        apunta = (Path(rec["gitdir"]) / "gitdir").read_text(encoding="utf-8").strip()
        if Path(apunta).resolve() == (ruta / ".git").resolve():
            return True
    except OSError:
        pass
    base = carpeta_por_defecto().resolve()
    try:
        return base in ruta.resolve().parents
    except OSError:
        return False
