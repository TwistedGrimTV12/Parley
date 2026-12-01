#!/bin/sh
# Abre y cierra Parley en Linux.
#   chat-ias.sh iniciar   arranca el servidor en segundo plano (si no lo estaba) y abre el navegador
#   chat-ias.sh detener   lo apaga, junto con cualquier IA que estuviera respondiendo
#   chat-ias.sh estado    dice si está en marcha
# Variables (sobre todo para las pruebas): CHAT_IAS_PUERTO, CHAT_IAS_ESTADO, CHAT_IAS_TRABAJO,
# CHAT_IAS_NAVEGADOR, CHAT_IAS_SIN_AVISOS.
set -u

RAIZ=$(cd "$(dirname "$0")" && pwd)
PUERTO=${CHAT_IAS_PUERTO:-8765}
ESTADO=${CHAT_IAS_ESTADO:-${XDG_STATE_HOME:-$HOME/.local/state}/chat-ias}
PIDF=$ESTADO/servidor.pid
LOG=$ESTADO/servidor.log
URL=http://127.0.0.1:$PUERTO/
# Desde el menú de aplicaciones el PATH a veces no trae ~/.local/bin, donde están claude y agy.
PATH="$HOME/.local/bin:$PATH"
export PATH CHAT_IAS_PUERTO="$PUERTO"

avisar() {
  echo "$1"
  if [ -z "${CHAT_IAS_SIN_AVISOS:-}" ] && command -v notify-send >/dev/null 2>&1; then
    notify-send -a "Parley" -i "${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps/chat-ias.svg" "Parley" "$1" 2>/dev/null || true
  fi
}

# El pid guardado sigue vivo y es de verdad nuestro servidor (tras reiniciar el equipo
# el número puede pertenecer a otro programa).
pid_vivo() {
  [ -f "$PIDF" ] || return 1
  pid=$(cat "$PIDF" 2>/dev/null)
  case $pid in '' | *[!0-9]*) return 1 ;; esac
  [ -r "/proc/$pid/cmdline" ] || return 1
  tr '\0' ' ' <"/proc/$pid/cmdline" | grep -qF "$RAIZ/servidor.py"
}

responde() {
  # /salud contesta sin pedir el enlace secreto y sin entregar nada
  python3 -c "import sys, urllib.request; urllib.request.urlopen(sys.argv[1] + 'salud', timeout=0.5)" "$URL" >/dev/null 2>&1
}

puerto_ocupado() {
  python3 -c "import socket, sys; s = socket.socket(); s.settimeout(0.3); sys.exit(s.connect_ex(('127.0.0.1', int(sys.argv[1]))) != 0)" "$PUERTO"
}

navegador() {
  if [ -n "${CHAT_IAS_NAVEGADOR:-}" ]; then echo "$CHAT_IAS_NAVEGADOR"; return; fi
  for n in brave-origin brave brave-browser chromium google-chrome-stable google-chrome vivaldi microsoft-edge-stable microsoft-edge firefox xdg-open; do
    if command -v "$n" >/dev/null 2>&1; then echo "$n"; return; fi
  done
}

# Secreto del enlace de acceso: se crea una vez (archivo privado) y se reutiliza mientras exista.
secreto() {
  ARCHIVO_SECRETO=$ESTADO/acceso.key
  if [ -r "$ARCHIVO_SECRETO" ] && [ "$(wc -c <"$ARCHIVO_SECRETO")" -ge 32 ]; then
    SECRETO=$(cat "$ARCHIVO_SECRETO")
  else
    SECRETO=$(python3 -c "import secrets; print(secrets.token_urlsafe(32))")
    (umask 077; printf '%s\n' "$SECRETO" >"$ARCHIVO_SECRETO")
  fi
}

# Enlace de un solo uso: archivo privado con su caducidad (120 s). El servidor lo canjea por la cookie y
# lo borra; el secreto persistente (acceso.key) no va ni a la URL ni a la línea de comandos.
enlace_unico() {
  NONCE=$(python3 -c "import secrets; print(secrets.token_urlsafe(24))") || return 1
  (umask 077; set -C; python3 -c "import time; print(int(time.time()) + 120)" >"$ESTADO/enlace-$NONCE") || return 1
}

abrir() {
  n=$(navegador)
  enlace_unico || { avisar "No pude crear el enlace de acceso en $ESTADO."; return 1; }
  if [ -z "$n" ]; then avisar "Abre $URL?t=$NONCE en tu navegador (vale una vez y caduca en 120 s)."; return; fi
  # Brave y Chromium lo abren como app: ventana propia, sin pestañas ni barra de direcciones.
  case $(basename "$n") in
    brave* | chromium* | google-chrome* | vivaldi* | microsoft-edge*) setsid "$n" "--app=$URL?t=$NONCE" >/dev/null 2>&1 </dev/null & ;;
    *) setsid "$n" "$URL?t=$NONCE" >/dev/null 2>&1 </dev/null & ;;
  esac
}

iniciar() {
  mkdir -p "$ESTADO" && chmod 700 "$ESTADO" 2>/dev/null
  secreto
  if pid_vivo; then abrir; return 0; fi
  rm -f "$PIDF"
  if puerto_ocupado; then
    avisar "El puerto $PUERTO está ocupado por otro programa. No arranqué el chat."
    return 1
  fi
  cd "$RAIZ" || return 1
  # setsid: grupo de procesos propio, para poder apagar luego el servidor y las IAs que haya lanzado.
  # log y pid privados (0600) sin cambiar el umask del servidor ni de las IAs que lance
  (umask 077; : >>"$LOG"; : >"$PIDF") && chmod 600 "$LOG" "$PIDF"
  setsid python3 "$RAIZ/servidor.py" >>"$LOG" 2>&1 </dev/null &
  echo $! >"$PIDF"
  i=0
  while [ $i -lt 100 ]; do
    responde && break
    pid_vivo || break
    i=$((i + 1)); sleep 0.1
  done
  if ! responde; then
    avisar "El chat no arrancó. Detalles en $LOG"
    rm -f "$PIDF"
    return 1
  fi
  abrir
}

detener() {
  if ! pid_vivo; then
    rm -f "$PIDF"
    avisar "El chat no estaba en marcha."
    return 0
  fi
  pid=$(cat "$PIDF")
  kill -TERM -- "-$pid" 2>/dev/null || kill -TERM "$pid" 2>/dev/null
  i=0
  while [ $i -lt 30 ] && kill -0 "$pid" 2>/dev/null; do i=$((i + 1)); sleep 0.1; done
  kill -0 "$pid" 2>/dev/null && kill -KILL -- "-$pid" 2>/dev/null
  rm -f "$PIDF"
  avisar "Chat apagado."
}

estado() {
  if pid_vivo; then echo "En marcha: $URL (pid $(cat "$PIDF"))"; else echo "Apagado."; fi
}

case "${1:-}" in
  iniciar) iniciar ;;
  detener) detener ;;
  estado) estado ;;
  *) echo "Uso: $0 iniciar|detener|estado" >&2; exit 2 ;;
esac
