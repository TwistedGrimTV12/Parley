"""Licencia Pro sin conexión para Parley.

Un archivo ``licencia.json`` firmado con Ed25519 activa las funciones Pro. La app solo lleva la
clave pública y comprueba la firma sin red, sin cuentas y sin telemetría. Es disuasorio, no
inviolable: quien edite el código local puede saltárselo. La seguridad nunca depende de esto.

Ed25519 está escrito aquí con la biblioteca estándar (RFC 8032, apartado 5.1) para no añadir
dependencias: Parley sigue funcionando con Python sin paquetes extra y en el Python embebido del
instalador. Verificar solo usa datos públicos; firmar se hace en el equipo del vendedor.

Uso del vendedor (fuera de la app):
    python3 licencia.py generar-claves                       # una vez; guarda la privada en ~/.config
    python3 licencia.py emitir --correo a@b.c --hasta 2027-11-28 > licencia.json
"""
from __future__ import annotations

import argparse
import base64
import binascii
import hashlib
import json
import os
import sys
from datetime import date
from pathlib import Path

# Clave pública del vendedor (32 bytes en hexadecimal). Vacía = no hay licencias válidas: todo es Gratis.
CLAVE_PUBLICA_HEX = ""

VERSION_FORMATO = 1
EDICIONES = {"pro"}
TAMANO_MAXIMO = 16 * 1024
CAMPOS = {"version", "correo", "edicion", "emitida", "actualizaciones_hasta"}
CLAVE_PRIVADA_POR_DEFECTO = Path.home() / ".config" / "parley-emisor" / "clave_privada.hex"


class LicenciaInvalida(ValueError):
    """La licencia no se puede usar; el mensaje explica por qué, en lenguaje de usuario."""


# --- Ed25519 (RFC 8032) -------------------------------------------------------------------------
_P = 2**255 - 19
_L = 2**252 + 27742317777372353535851937790883648493
_D = -121665 * pow(121666, _P - 2, _P) % _P
_RAIZ_M1 = pow(2, (_P - 1) // 4, _P)


def _sha512_int(*partes: bytes) -> int:
    return int.from_bytes(hashlib.sha512(b"".join(partes)).digest(), "little")


def _sumar(a, b):
    x1, y1, z1, t1 = a
    x2, y2, z2, t2 = b
    A = (y1 - x1) * (y2 - x2) % _P
    B = (y1 + x1) * (y2 + x2) % _P
    C = 2 * t1 * t2 * _D % _P
    D = 2 * z1 * z2 % _P
    E, F, G, H = B - A, D - C, D + C, B + A
    return (E * F % _P, G * H % _P, F * G % _P, E * H % _P)


def _multiplicar(k: int, punto):
    resultado = (0, 1, 1, 0)
    while k:
        if k & 1:
            resultado = _sumar(resultado, punto)
        punto = _sumar(punto, punto)
        k >>= 1
    return resultado


def _iguales(a, b) -> bool:
    x1, y1, z1, _ = a
    x2, y2, z2, _ = b
    return (x1 * z2 - x2 * z1) % _P == 0 and (y1 * z2 - y2 * z1) % _P == 0


def _recuperar_x(y: int, signo: int):
    if y >= _P:
        return None
    x2 = (y * y - 1) * pow(_D * y * y + 1, _P - 2, _P) % _P
    if x2 == 0:
        return None if signo else 0
    x = pow(x2, (_P + 3) // 8, _P)
    if (x * x - x2) % _P:
        x = x * _RAIZ_M1 % _P
    if (x * x - x2) % _P:
        return None
    if (x & 1) != signo:
        x = _P - x
    return x


_GY = 4 * pow(5, _P - 2, _P) % _P
_GX = _recuperar_x(_GY, 0)
_G = (_GX, _GY, 1, _GX * _GY % _P)


def _comprimir(punto) -> bytes:
    x, y, z, _ = punto
    zinv = pow(z, _P - 2, _P)
    x, y = x * zinv % _P, y * zinv % _P
    return int.to_bytes(y | ((x & 1) << 255), 32, "little")


def _descomprimir(datos: bytes):
    if len(datos) != 32:
        return None
    y = int.from_bytes(datos, "little")
    signo = y >> 255
    y &= (1 << 255) - 1
    x = _recuperar_x(y, signo)
    if x is None:
        return None
    return (x, y, 1, x * y % _P)


def _secreto(privada: bytes):
    h = hashlib.sha512(privada).digest()
    a = int.from_bytes(h[:32], "little")
    a &= (1 << 254) - 8
    a |= 1 << 254
    return a, h[32:]


def clave_publica_de(privada: bytes) -> bytes:
    if len(privada) != 32:
        raise ValueError("La clave privada Ed25519 tiene 32 bytes.")
    a, _ = _secreto(privada)
    return _comprimir(_multiplicar(a, _G))


def firmar(privada: bytes, mensaje: bytes) -> bytes:
    """Firma Ed25519. No es de tiempo constante: úsala solo en el equipo del vendedor."""
    a, prefijo = _secreto(privada)
    publica = _comprimir(_multiplicar(a, _G))
    r = _sha512_int(prefijo, mensaje) % _L
    R = _comprimir(_multiplicar(r, _G))
    h = _sha512_int(R, publica, mensaje) % _L
    s = (r + h * a) % _L
    return R + int.to_bytes(s, 32, "little")


def verificar_firma(publica: bytes, mensaje: bytes, firma: bytes) -> bool:
    if len(publica) != 32 or len(firma) != 64:
        return False
    A = _descomprimir(publica)
    R = _descomprimir(firma[:32])
    if A is None or R is None:
        return False
    s = int.from_bytes(firma[32:], "little")
    if s >= _L:  # rechaza firmas maleables
        return False
    h = _sha512_int(firma[:32], publica, mensaje) % _L
    return _iguales(_multiplicar(s, _G), _sumar(R, _multiplicar(h, A)))


# --- Formato de la licencia --------------------------------------------------------------------
def bytes_a_firmar(datos: dict) -> bytes:
    return json.dumps(datos, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _fecha(valor, campo: str) -> date:
    try:
        return date.fromisoformat(valor)
    except (TypeError, ValueError):
        raise LicenciaInvalida(f"La licencia tiene una fecha no válida en «{campo}».") from None


def _clave_publica(clave_publica: bytes | None) -> bytes:
    if clave_publica is not None:
        return clave_publica
    if not CLAVE_PUBLICA_HEX:
        raise LicenciaInvalida("Esta copia de Parley no admite licencias Pro.")
    return bytes.fromhex(CLAVE_PUBLICA_HEX)


def verificar(texto: str | bytes, clave_publica: bytes | None = None) -> dict:
    """Devuelve los datos de una licencia válida o lanza ``LicenciaInvalida``."""
    if isinstance(texto, str):
        texto = texto.encode("utf-8")
    if len(texto) > TAMANO_MAXIMO:
        raise LicenciaInvalida("El archivo de licencia es demasiado grande.")
    try:
        contenido = json.loads(texto)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise LicenciaInvalida("El archivo de licencia no es JSON válido.") from None
    if not isinstance(contenido, dict) or set(contenido) != {"datos", "firma"}:
        raise LicenciaInvalida("El archivo de licencia no tiene el formato esperado.")
    datos, firma_b64 = contenido["datos"], contenido["firma"]
    if not isinstance(datos, dict) or set(datos) != CAMPOS or not isinstance(firma_b64, str):
        raise LicenciaInvalida("El archivo de licencia no tiene el formato esperado.")
    try:
        firma = base64.b64decode(firma_b64, validate=True)
    except (binascii.Error, ValueError):
        raise LicenciaInvalida("La firma de la licencia está dañada.") from None
    if not verificar_firma(_clave_publica(clave_publica), bytes_a_firmar(datos), firma):
        raise LicenciaInvalida("La firma de la licencia no es válida.")
    # Solo se interpreta el contenido después de comprobar la firma.
    if datos["version"] != VERSION_FORMATO:
        raise LicenciaInvalida("Esta licencia es de un formato que esta versión no entiende.")
    if datos["edicion"] not in EDICIONES:
        raise LicenciaInvalida("La licencia es de una edición desconocida.")
    if not isinstance(datos["correo"], str) or "@" not in datos["correo"]:
        raise LicenciaInvalida("La licencia no tiene un correo válido.")
    if _fecha(datos["actualizaciones_hasta"], "actualizaciones_hasta") < _fecha(datos["emitida"], "emitida"):
        raise LicenciaInvalida("Las fechas de la licencia no son coherentes.")
    return dict(datos)


def estado(ruta: str | os.PathLike | None, clave_publica: bytes | None = None,
           fecha_version: date | None = None) -> dict:
    """Estado para la interfaz. Nunca lanza: cualquier problema deja la app en Gratis.

    ``fecha_version`` es la fecha de publicación de la versión en uso. Una licencia cubre las
    versiones publicadas hasta ``actualizaciones_hasta``; las posteriores funcionan como Gratis.
    """
    gratis = {"edicion": "gratis", "correo": None, "actualizaciones_hasta": None, "motivo": None}
    if ruta is None or not Path(ruta).is_file():
        return gratis
    try:
        with open(ruta, "rb") as f:
            texto = f.read(TAMANO_MAXIMO + 1)
        datos = verificar(texto, clave_publica)
    except LicenciaInvalida as error:
        return {**gratis, "motivo": str(error)}
    except OSError:
        return {**gratis, "motivo": "No se pudo leer el archivo de licencia."}
    hasta = date.fromisoformat(datos["actualizaciones_hasta"])
    if fecha_version is not None and fecha_version > hasta:
        return {**gratis, "correo": datos["correo"], "actualizaciones_hasta": hasta.isoformat(),
                "motivo": "Tu licencia cubre las versiones publicadas hasta "
                          f"{hasta.isoformat()}; esta es posterior. Renueva o usa una versión anterior."}
    return {"edicion": datos["edicion"], "correo": datos["correo"],
            "actualizaciones_hasta": hasta.isoformat(), "motivo": None}


def emitir(privada: bytes, correo: str, hasta: date, hoy: date | None = None) -> str:
    datos = {"version": VERSION_FORMATO, "correo": correo, "edicion": "pro",
             "emitida": (hoy or date.today()).isoformat(), "actualizaciones_hasta": hasta.isoformat()}
    firma = base64.b64encode(firmar(privada, bytes_a_firmar(datos))).decode("ascii")
    return json.dumps({"datos": datos, "firma": firma}, ensure_ascii=False, indent=2) + "\n"


# --- Herramientas del vendedor -----------------------------------------------------------------
def _main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Herramientas del vendedor para licencias de Parley.")
    sub = p.add_subparsers(dest="orden", required=True)
    g = sub.add_parser("generar-claves", help="Crea el par de claves (una sola vez).")
    g.add_argument("--clave", type=Path, default=CLAVE_PRIVADA_POR_DEFECTO)
    e = sub.add_parser("emitir", help="Escribe en la salida una licencia Pro firmada.")
    e.add_argument("--correo", required=True)
    e.add_argument("--hasta", required=True, type=date.fromisoformat, help="Fin de actualizaciones (AAAA-MM-DD)")
    e.add_argument("--clave", type=Path, default=CLAVE_PRIVADA_POR_DEFECTO)
    args = p.parse_args(argv)

    if args.orden == "generar-claves":
        if args.clave.exists():
            print(f"Ya existe {args.clave}; no la sobrescribo.", file=sys.stderr)
            return 1
        args.clave.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        privada = os.urandom(32)
        fd = os.open(args.clave, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(privada.hex() + "\n")
        print(f"Clave privada guardada en {args.clave}. Haz copia de seguridad y no la subas a git.")
        print(f"Pon esto en CLAVE_PUBLICA_HEX de licencia.py:\n{clave_publica_de(privada).hex()}")
        return 0

    privada = bytes.fromhex(args.clave.read_text().strip())
    sys.stdout.write(emitir(privada, args.correo, args.hasta))
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
