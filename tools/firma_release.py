#!/usr/bin/env python3
"""Herramienta offline. La privada de releases nunca se incorpora al repositorio."""
import argparse
import hashlib
import os
from pathlib import Path
import secrets
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import actualizador
import licencia


def generar(ruta):
    ruta = Path(ruta)
    ruta.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if ruta.parent.is_symlink():
        raise ValueError("El directorio de claves no puede ser un enlace.")
    os.chmod(ruta.parent, 0o700)
    privada = secrets.token_bytes(32)
    fd = os.open(ruta, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="ascii") as f:
        f.write(privada.hex() + "\n")
    return licencia.clave_publica_de(privada).hex()


def huella(publica_hex):
    """SHA-256 de los 32 bytes de la clave pública, para contrastarla por otro canal."""
    clave = bytes.fromhex(publica_hex.strip())
    if len(clave) != 32:
        raise ValueError("La pública debe tener 32 bytes (64 caracteres hexadecimales).")
    return hashlib.sha256(clave).hexdigest()


def leer_privada(ruta):
    texto = Path(ruta).read_text(encoding="ascii").strip()
    if len(texto) != 64:
        raise ValueError("La privada debe contener 64 caracteres hexadecimales.")
    return bytes.fromhex(texto)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="accion", required=True)
    predeterminada = Path.home() / ".config/parley-releases/clave_privada.hex"
    g = sub.add_parser("generar")
    g.add_argument("--privada", type=Path, default=predeterminada)
    h = sub.add_parser("huella")
    h.add_argument("publica", help="Hexadecimal público, 32 bytes")
    for nombre in ("firmar", "verificar"):
        p = sub.add_parser(nombre)
        p.add_argument("zip", type=Path)
        p.add_argument("--tag", required=True)
        if nombre == "firmar":
            p.add_argument("--privada", type=Path, default=predeterminada)
        else:
            p.add_argument("--publica", required=True, help="Hexadecimal público, 32 bytes")
    args = parser.parse_args()
    try:
        if args.accion == "generar":
            print("Clave pública de releases:", generar(args.privada))
            return
        if args.accion == "huella":
            print("Huella SHA-256 de la pública:", huella(args.publica))
            return
        if args.zip.name != actualizador.nombre_release(args.tag):
            raise ValueError("El nombre del ZIP no coincide con el tag.")
        mensaje = actualizador.mensaje_release(args.tag, args.zip.read_bytes())
        ruta_firma = Path(str(args.zip) + ".sig")
        if args.accion == "firmar":
            firma = licencia.firmar(leer_privada(args.privada), mensaje)
            with ruta_firma.open("xb") as f:
                f.write(firma)
            print("Firma creada:", ruta_firma)
        else:
            with ruta_firma.open("rb") as f:
                firma = f.read(65)
            if not licencia.verificar_firma(bytes.fromhex(args.publica), mensaje, firma):
                raise ValueError("Firma inválida.")
            print("Firma verificada.")
    except (OSError, ValueError, actualizador.ErrorActualizacion) as e:
        parser.exit(1, f"Error: {e}\n")


if __name__ == "__main__":
    main()
