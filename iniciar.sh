#!/bin/sh
# Arranque en Linux/macOS (en Windows usa iniciar.bat).
cd "$(dirname "$0")" || exit 1
command -v python3 >/dev/null 2>&1 || { echo "No encuentro python3. Instálalo con el gestor de paquetes de tu sistema."; exit 1; }
python3 servidor.py &
PID=$!
trap 'kill $PID 2>/dev/null' INT TERM
# Abre el navegador cuando el servidor ya responde (máx. ~5 s).
i=0
while [ $i -lt 50 ] && ! python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/', timeout=0.2)" 2>/dev/null; do
  i=$((i + 1)); sleep 0.1
done
if command -v xdg-open >/dev/null 2>&1; then xdg-open http://127.0.0.1:8765 >/dev/null 2>&1 &
elif command -v open >/dev/null 2>&1; then open http://127.0.0.1:8765; fi
wait $PID
