"""Utilidad para generar CLIs falsas portables (Linux + Windows) en Python puro."""

from __future__ import annotations

import functools
import importlib
import io
import os
import stat
import sys
import textwrap
import time
import zipfile
from pathlib import Path

_PREAMBULO = (
    "# -*- coding: utf-8 -*-\n"
    "import sys as _sys\n"
    "for _nombre, _buf in (('stdin', False), ('stdout', True), ('stderr', True)):\n"
    "    _s = getattr(_sys, _nombre, None)\n"
    "    if hasattr(_s, 'reconfigure'):\n"
    "        try:\n"
    "            _kw = {'encoding': 'utf-8', 'errors': 'replace'}\n"
    "            if _buf:\n"
    "                _kw['line_buffering'] = True\n"
    "            _s.reconfigure(**_kw)\n"
    "        except Exception:\n"
    "            pass\n"
)


def _normalizar_codigo(codigo: str) -> str:
    texto = textwrap.dedent(codigo).lstrip("\n")
    if texto and not texto.endswith("\n"):
        texto += "\n"
    return texto


@functools.lru_cache(maxsize=1)
def _launcher_windows() -> bytes:
    """Obtiene el stub nativo t32/t64.exe incluido en pip/distlib."""
    errores = []
    for modulo in ("pip._vendor.distlib.scripts", "distlib.scripts"):
        try:
            mod = importlib.import_module(modulo)
            return mod.ScriptMaker(None, None)._get_launcher("t")
        except Exception as exc:  # pragma: no cover - depende de la instalación
            errores.append(f"{modulo}: {exc}")
    raise RuntimeError(
        "No se pudo obtener el launcher .exe de distlib para Windows ("
        + "; ".join(errores)
        + ")"
    )


def _construir_exe_windows(
    codigo: str,
    *,
    launcher: bytes | None = None,
    executable: str | None = None,
) -> bytes:
    """Empaqueta el script Python como ejecutable nativo estilo distlib (stub + shebang + zip)."""
    exe = executable or sys.executable
    if " " in exe and not exe.startswith('"'):
        exe = f'"{exe}"'
    shebang = f"#!{exe}\n".encode("utf-8")
    fuente = (_PREAMBULO + _normalizar_codigo(codigo)).encode("utf-8")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_STORED) as zf:
        zf.writestr("__main__.py", fuente)
    stub = launcher if launcher is not None else _launcher_windows()
    return stub + shebang + buf.getvalue()


def _escribir_atomico_o_reemplazar(ruta: Path, contenido: bytes) -> None:
    try:
        if ruta.is_file() and ruta.read_bytes() == contenido:
            return
    except OSError:
        pass
    try:
        ruta.write_bytes(contenido)
    except PermissionError:
        viejo = ruta.with_name(f"{ruta.name}.deleteme.{os.getpid()}.{time.time_ns()}")
        ruta.rename(viejo)
        ruta.write_bytes(contenido)
        try:
            viejo.unlink()
        except OSError:
            pass


def crear_cli_falsa(carpeta: Path | str, nombre: str, codigo: str) -> str:
    """Crea una CLI falsa ejecutable directamente sin cmd.exe ni /bin/sh.

    En Windows genera un .exe nativo estilo distlib que invoca sys.executable sobre un
    __main__.py en UTF-8; en POSIX genera un script Python ejecutable.
    """
    destino = Path(carpeta)
    destino.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        stem = Path(nombre).stem if nombre.lower().endswith(".exe") else nombre
        ruta = destino / f"{stem}.exe"
        _escribir_atomico_o_reemplazar(ruta, _construir_exe_windows(codigo))
        return str(ruta)

    ruta = destino / nombre
    exe = sys.executable
    shebang = f"#!{exe}\n" if exe and " " not in exe and len(exe) <= 120 else "#!/usr/bin/env python3\n"
    contenido = (shebang + _PREAMBULO + _normalizar_codigo(codigo)).encode("utf-8")
    _escribir_atomico_o_reemplazar(ruta, contenido)
    ruta.chmod(ruta.stat().st_mode | stat.S_IEXEC)
    return str(ruta)
