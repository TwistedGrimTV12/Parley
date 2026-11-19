#!/bin/sh
# Crea (o con --desinstalar, borra) las entradas «Chat IAs» y «Chat IAs (detener)» del menú de aplicaciones.
set -eu
RAIZ=$(cd "$(dirname "$0")" && pwd)
DESTINO=${XDG_DATA_HOME:-$HOME/.local/share}/applications

if [ "${1:-}" = "--desinstalar" ]; then
  for f in chat-ias-iniciar.desktop chat-ias-detener.desktop; do
    # solo borramos las nuestras (llevan la marca X-Chat-IAs)
    if [ -f "$DESTINO/$f" ] && grep -q '^X-Chat-IAs=1$' "$DESTINO/$f"; then rm "$DESTINO/$f"; echo "Borrada $f"; fi
  done
  exit 0
fi

mkdir -p "$DESTINO"
entrada() { # archivo, nombre, comentario, orden, icono
  cat >"$DESTINO/$1" <<EOF
[Desktop Entry]
Type=Application
Name=$2
Comment=$3
Exec="$RAIZ/chat-ias.sh" $4
Icon=$5
Terminal=false
Categories=Development;
StartupNotify=false
X-Chat-IAs=1
EOF
  echo "Creada $DESTINO/$1"
}
entrada chat-ias-iniciar.desktop "Chat IAs" "Chat grupal con Claude Code y Antigravity en el navegador" iniciar internet-chat
entrada chat-ias-detener.desktop "Chat IAs (detener)" "Apaga el chat grupal y cualquier IA que esté respondiendo" detener process-stop
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$DESTINO" 2>/dev/null || true
mkdir -p "${CHAT_IAS_TRABAJO:-$HOME/proyectos/chat-ias-trabajo}"
echo "Listo. Busca «Chat IAs» en el menú de aplicaciones."
