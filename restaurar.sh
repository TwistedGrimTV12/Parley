#!/bin/sh
# Instala SupremacyChat en otro equipo a partir del ZIP de migración.
#   Uso: sh restaurar.sh            (desde dentro de la carpeta descomprimida, junto a «extras/»)
# Variables: DESTINO (por defecto ~/proyectos/chat-ias-v2-mejorado), CHAT_IAS_TRABAJO (por defecto ~/proyectos/chat-ias-trabajo).
set -eu

AQUI=$(cd "$(dirname "$0")/.." && pwd)          # carpeta que contiene chat-ias-v2-mejorado/ y extras/
ORIGEN=$AQUI/chat-ias-v2-mejorado
EXTRAS=$AQUI/extras
DESTINO=${DESTINO:-$HOME/proyectos/chat-ias-v2-mejorado}
TRABAJO=${CHAT_IAS_TRABAJO:-$HOME/proyectos/chat-ias-trabajo}
USUARIO_ANTIGUO=/home/twistedgrimtv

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

if [ -f "$EXTRAS/config-supremacychat/deepseek.key" ]; then
  echo "== Clave de OpenRouter free → ~/.config/supremacychat/deepseek.key"
  mkdir -p "$HOME/.config/supremacychat"
  chmod 700 "$HOME/.config/supremacychat"
  if [ -e "$HOME/.config/supremacychat/deepseek.key" ]; then
    echo "   Ya había una clave: no la toco."
  else
    cp "$EXTRAS/config-supremacychat/deepseek.key" "$HOME/.config/supremacychat/deepseek.key"
    chmod 600 "$HOME/.config/supremacychat/deepseek.key"
  fi
fi

if [ "$HOME" != "$USUARIO_ANTIGUO" ]; then
  echo "== Ajusto las rutas de las conversaciones ($USUARIO_ANTIGUO → $HOME)"
  # Los chats guardan rutas absolutas de adjuntos; sin esto las miniaturas y enlaces apuntarían al usuario antiguo.
  for f in "$DESTINO"/conversaciones/*.json; do
    [ -f "$f" ] && sed -i "s#$USUARIO_ANTIGUO#$HOME#g" "$f"
  done
fi

echo "== Entradas del menú de aplicaciones"
CHAT_IAS_TRABAJO=$TRABAJO sh "$DESTINO/instalar.sh"

echo
echo "Listo. Faltan solo dos cosas que no se copian (son de tu cuenta):"
echo "  1) Iniciar sesión: ejecuta «claude» y «agy» una vez en una terminal (deben estar en ~/.local/bin o en el PATH)."
echo "  2) OpenRouter free (opcional): instala y abre OmniRoute en 127.0.0.1:20128."
echo "Después abre «SupremacyChat» desde el menú, o ejecuta: $DESTINO/chat-ias.sh iniciar"
