#!/bin/sh
# Instala Parley en otro equipo a partir del ZIP de migración (sin credenciales).
#   Uso: sh restaurar.sh            (desde dentro de la carpeta descomprimida, junto a «extras/»)
# Variables opcionales:
#   DESTINO          (por defecto ~/proyectos/chat-ias-v2-mejorado)
#   CHAT_IAS_TRABAJO (por defecto ~/proyectos/chat-ias-trabajo)
#   USUARIO_ANTIGUO  (ruta $HOME del equipo anterior si cambió, p. ej. /home/otro; vacío = no reescribir)
set -eu

AQUI=$(cd "$(dirname "$0")/.." && pwd)          # carpeta que contiene chat-ias-v2-mejorado/ y extras/
ORIGEN=$AQUI/chat-ias-v2-mejorado
EXTRAS=$AQUI/extras
DESTINO=${DESTINO:-$HOME/proyectos/chat-ias-v2-mejorado}
TRABAJO=${CHAT_IAS_TRABAJO:-$HOME/proyectos/chat-ias-trabajo}
USUARIO_ANTIGUO=${USUARIO_ANTIGUO:-}

[ -f "$ORIGEN/servidor.py" ] || { echo "No encuentro $ORIGEN/servidor.py: ejecuta este script desde la carpeta descomprimida." >&2; exit 1; }

echo "== Programa → $DESTINO"
mkdir -p "$(dirname "$DESTINO")"
if [ -e "$DESTINO" ] && [ "$ORIGEN" != "$DESTINO" ]; then
  RESP=$DESTINO.antes-de-restaurar.$(date +%Y%m%d%H%M%S)
  echo "   Ya existía: lo muevo a $RESP"
  mv "$DESTINO" "$RESP"
fi
[ "$ORIGEN" = "$DESTINO" ] || cp -a "$ORIGEN" "$DESTINO"

echo "== Adjuntos → $TRABAJO/adjuntos"
mkdir -p "$TRABAJO/adjuntos"
[ -d "$EXTRAS/chat-ias-trabajo-adjuntos" ] && cp -an "$EXTRAS/chat-ias-trabajo-adjuntos/." "$TRABAJO/adjuntos/"

# «config-supremacychat» es el nombre antiguo de la app: se sigue detectando para avisar con paquetes viejos.
CLAVE_EN_PAQUETE=
for carpeta in config-parley config-supremacychat; do
  [ -f "$EXTRAS/$carpeta/deepseek.key" ] && CLAVE_EN_PAQUETE=1
done
if [ -n "$CLAVE_EN_PAQUETE" ]; then
  echo "⚠️  Aviso de seguridad: el paquete trae un archivo deepseek.key sin cifrar; no se copiará automáticamente." >&2
  echo "   Configura tu clave manualmente en ~/.config/parley/deepseek.key (chmod 600) y borra la copia del ZIP." >&2
fi

if [ -n "$USUARIO_ANTIGUO" ] && [ "$HOME" != "$USUARIO_ANTIGUO" ]; then
  echo "== Ajusto las rutas de las conversaciones ($USUARIO_ANTIGUO → $HOME)"
  # Los chats guardan rutas absolutas de adjuntos; reemplazo literal seguro sin sed.
  python3 - "$DESTINO/conversaciones" "$USUARIO_ANTIGUO" "$HOME" <<'PY'
import os, sys
from pathlib import Path

carpeta, viejo, nuevo = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
if carpeta.is_dir():
    for f in sorted(carpeta.glob("*.json")):
        if not f.is_file() or f.is_symlink():
            continue
        texto = f.read_text(encoding="utf-8")
        reemplazado = texto.replace(viejo, nuevo)
        if reemplazado != texto:
            tmp = f.with_suffix(".json.tmp")
            tmp.write_text(reemplazado, encoding="utf-8")
            os.replace(tmp, f)
PY
fi

echo "== Entradas del menú de aplicaciones"
CHAT_IAS_TRABAJO=$TRABAJO sh "$DESTINO/instalar.sh"

echo
echo "Listo. Faltan solo dos cosas que no se copian (son de tu cuenta):"
echo "  1) Iniciar sesión: ejecuta «claude» y «agy» una vez en una terminal (deben estar en ~/.local/bin o en el PATH)."
echo "  2) OpenRouter free (opcional): instala y abre OmniRoute en 127.0.0.1:20128, o guarda tu clave en ~/.config/parley/deepseek.key (chmod 600)."
echo "Después abre «Parley» desde el menú, o ejecuta: $DESTINO/chat-ias.sh iniciar"
