#!/bin/sh
# Crea (o con --desinstalar, borra) las entradas «SupremacyChat» y «Detener SupremacyChat»
# del menú de aplicaciones, con sus iconos.
set -eu
RAIZ=$(cd "$(dirname "$0")" && pwd)
DATOS=${XDG_DATA_HOME:-$HOME/.local/share}
DESTINO=$DATOS/applications
ICONOS=$DATOS/icons/hicolor/scalable/apps

if [ "${1:-}" = "--desinstalar" ]; then
  for f in chat-ias-iniciar.desktop chat-ias-detener.desktop; do
    # solo borramos las nuestras (llevan la marca X-Chat-IAs)
    if [ -f "$DESTINO/$f" ] && grep -q '^X-Chat-IAs=1$' "$DESTINO/$f"; then rm "$DESTINO/$f"; echo "Borrada $f"; fi
  done
  rm -f "$ICONOS/chat-ias.svg" "$ICONOS/chat-ias-detener.svg"
  exit 0
fi

mkdir -p "$DESTINO" "$ICONOS"
cp "$RAIZ/iconos/chat-ias.svg" "$RAIZ/iconos/chat-ias-detener.svg" "$ICONOS/"

entrada() { # archivo, nombre, comentario, orden, icono, línea extra
  {
    echo "[Desktop Entry]"
    echo "Type=Application"
    echo "Name=$2"
    echo "GenericName=Chat IAs · Claude y Gemini"
    echo "Comment=$3"
    echo "Keywords=chat;ia;ias;claude;gemini;antigravity;agy;"
    echo "Exec=\"$RAIZ/chat-ias.sh\" $4"
    echo "Icon=$ICONOS/$5.svg"
    echo "Terminal=false"
    echo "Categories=Network;Chat;Development;"
    echo "StartupNotify=false"
    [ -n "$6" ] && echo "$6"
    echo "X-Chat-IAs=1"
  } >"$DESTINO/$1"
  echo "Creada $DESTINO/$1"
}

# StartupWMClass: nombre que Brave da a la ventana en modo app; así la barra muestra este icono.
entrada chat-ias-iniciar.desktop "SupremacyChat" "Chat grupal con Claude Code y Antigravity" iniciar chat-ias \
  "StartupWMClass=brave-127.0.0.1__-Default"
entrada chat-ias-detener.desktop "Detener SupremacyChat" "Apaga el chat y cualquier IA que esté respondiendo" detener \
  chat-ias-detener ""
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$DESTINO" 2>/dev/null || true
mkdir -p "${CHAT_IAS_TRABAJO:-$HOME/proyectos/chat-ias-trabajo}"
echo "Listo. Busca «SupremacyChat» (o «chat») en el menú de aplicaciones."
