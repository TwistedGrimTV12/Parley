# Auditoría Fase 1 (solo lectura) — Parte Claude: vectores del backend

Estados: OK / FALLA / NO APLICA / NO VERIFICADO. Nada se ha modificado en el código.
Revisión estática por lectura y grep; **no se ejecutaron pruebas dinámicas** (eso queda para Fase 2).

| # | Vector | Estado | Evidencia |
|---|--------|--------|-----------|
| 1 | Inyección de comandos en `subprocess` | OK (estático) | `servidor.py:735` usa lista de argumentos, sin `shell=True`; no hay `os.system`/`eval`/`exec` en los .py |
| 2 | DNS rebinding | OK (estático) | `servidor.py:1593-1595` valida `Host` exacto |
| 3 | CSRF / acceso desde otras webs | OK (estático) | `servidor.py:1597-1604` exige `Origin` propio + `X-Chat-Token` con `compare_digest`; token aleatorio `servidor.py:58` |
| 4 | Escucha solo en loopback | OK | `servidor.py:2030` `("127.0.0.1", PUERTO)` |
| 5 | Path traversal en panel de documentos | OK (estático) | `documentos.py:151-160` y `166-172`: `resolve()` + `relative_to`, bloquea ocultos y `\x00`; token de versión solo hex |
| 6 | Zip Slip en el actualizador | OK (estático) | `actualizador.py:104-110` comprueba que el destino esté bajo `tmp` |
| 7 | Zip Slip en importación claude.ai | OK (estático) | `importar_web.py:83-90` solo **lee** entradas con `z.read`, no extrae a disco |
| 8 | Zip bomb en importación | FALLA (menor) | `importar_web.py:87` limita `file_size` declarado, no el tamaño real descomprimido; `z.read` podría agotar RAM con una cabecera falsa |
| 9 | XSS en Markdown del chat | OK (estático) | `app.js:117-124` escapa `& < > "` antes de formatear; enlaces solo `https?:` |
| 10 | XSS en vista de Office | OK (estático) | `panel-documentos.js:69` usa `innerHTML`, pero `extractores.py:156,345-428` escapa todo con `html.escape` |
| 11 | Copia de imágenes locales desde respuestas de IA | NO VERIFICADO / riesgo | `servidor.py:1127-1150` copia a `adjuntos/` cualquier ruta de imagen que escriba la IA (`is_file` + extensión). Una IA manipulada por prompt injection podría exfiltrar imágenes locales a la UI. Impacto bajo (solo imágenes, solo a localhost) |
| 12 | `.gitignore` de datos sensibles | OK | `config.json`, `adjuntos/`, `conversaciones/`, `uso.json` ignorados |
| 13 | Permisos de la carpeta de config | OK | `~/.config/parley` es `drwx------` |

## Pendiente (NO VERIFICADO, para Gemini)
- Secretos en el historial de Git (`gitleaks` no instalado) y en `servidor.log`.
- Contenido del ZIP de migración (¿incluye la clave de OpenRouter?).
- Servido de estáticos (`servidor.py` ~1650+) y cabeceras CSP/nosniff en la práctica.
- Pruebas dinámicas positivas y negativas de los puntos 2, 3, 5, 6 con Playwright/curl.
