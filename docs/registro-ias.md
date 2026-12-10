# Registro de IAs — contrato entre servidor, interfaz y estilos

Fuente de verdad: `registro_ias.py`. Nadie escribe a mano la lista de IAs; se lee de `GET /ias` (o de `ias` en `GET /estado`).

## Objeto IA

| Campo | Tipo | Notas |
|---|---|---|
| `id` | texto `[a-z0-9-]` | Estable: no cambia al renombrar. Integradas: `claude`, `gemini`, `codex`, `deepseek` (= OpenRouter free), `aistudio`. Personalizadas: `p-…` |
| `nombre` | texto ≤ 40 | Visible. Es también `autor` en los mensajes nuevos |
| `inicial` | 1 carácter | Monograma `.ia-mono` |
| `color` | `c1`…`c10` | Pintar con `var(--ia-<color>)` (p. ej. `--ia-color: var(--ia-c6)`) |
| `plan` | `pago` \| `gratuita` | Etiqueta neutra «De pago» / «Gratuita» |
| `metrica` | `cuota` \| `tokens` \| `sin_datos` | Forma del anillo (pantalla 06). Personalizadas: siempre `sin_datos` |
| `tipo` | `cli` \| `omniroute` \| `personalizada` | |
| `solo_texto` | bool | `true` en omniroute y personalizadas (Parley no les da herramientas) |
| `integrada` | bool | Integradas: no se renombran ni se quitan; sí se desactivan |
| `comando` | texto | Integradas: solo informativo. Personalizadas: plantilla que se ejecuta |
| `entrada` | `argumento` \| `stdin` \| `null` | Solo personalizadas |
| `activa` | bool | Si sale en «Quién responde» |
| `disponible` | bool | Su programa/servicio existe ahora (solo en `GET /ias` y `/estado`) |

Colores fijos de las integradas: claude `c1`, gemini `c2`, codex `c3`, deepseek `c4`, aistudio `c5`. Las personalizadas reciben el primer color libre (`c6`…).

## Endpoints (todos con la clave de sesión)

- `GET /ias` → `{"ias": [IA…], "max_personalizadas": 10, "colores": ["c1", …]}`
- `POST /ias/agregar` `{nombre, comando, entrada?="argumento", plan?="gratuita", color?}` → `{"ok", "ia", "ias"}`
- `POST /ias/editar` `{id, nombre?, comando?, entrada?, plan?, color?}` (solo personalizadas) → `{"ok", "ias"}`
- `POST /ias/activar` `{id, activa: bool}` (cualquiera) → `{"ok", "ias"}`
- `POST /ias/quitar` `{id}` (solo personalizadas) → `{"ok", "ias"}`
- `POST /ias/probar` `{comando, entrada}` → `{"ok": true, "salida"}` o `{"ok": false, "error", "salida"?}` (no guarda nada; tarda hasta 45 s)
- Errores de validación: HTTP 400 con el texto listo para mostrar.

Cambios en lo que ya existía:
- `GET /estado` añade `ias` (lista de arriba) y `capacidades` trae también las personalizadas (con `segun_programa: true`). Las claves sueltas `claude`, `gemini`… (disponible sí/no) se mantienen por compatibilidad: no usarlas en código nuevo.
- `POST /ronda` acepta cualquier `id` de `GET /ias` que esté activo, hasta 10 por ronda.
- Los mensajes nuevos guardan `ia` (id) además de `autor` (nombre). Para pintar un mensaje: usar `ia` si existe; si no (chats antiguos), buscar por `autor` entre los nombres; si no aparece, monograma neutro con la inicial de `autor`.
- `POST /config` ignora `ias_personalizadas` e `ias_inactivas`: solo cambian por `/ias/*`.
- `uso` en `/estado` sigue trayendo solo las integradas; una IA sin entrada en `uso` = «Sin datos de uso».

## Comando personalizado (seguridad)

- La plantilla se parte en argumentos (`shlex`) **antes** de meter el mensaje y se lanza sin shell.
- Con `entrada: "argumento"`, `{prompt}` aparece una sola vez y como argumento entero (`--chat {prompt}` o `--chat "{prompt}"`; no `--chat={prompt}`).
- Con `entrada: "stdin"`, la plantilla no lleva `{prompt}`: el mensaje va por la entrada estándar.
- Se rechazan shells (`sh`, `bash`, `cmd`, `powershell`, `env`, `sudo`…). Los intérpretes (`python`, `node`, `perl`, `awk`…) solo valen si su primer argumento es fijo (`python3 mi_ia.py {prompt}`), nunca una opción, `-`, `{prompt}` ni a secas por stdin. Los lanzadores de subcomando (`uv run`, `docker run`, `npx`, `npm exec`…) necesitan dos argumentos fijos. Es una lista de bloqueo amplia, no perfecta: por eso la pantalla 22 avisa de que el comando es del usuario.
- El programa se resuelve a ruta absoluta y nunca se acepta uno dentro de la carpeta de trabajo (ahí escriben las IAs).
- Los errores (stderr) y la salida de «Probar» también pasan por el tapado de secretos.
- Corre en la carpeta de trabajo, con tus variables de entorno (salvo las internas de Parley: si tienes claves de API en el entorno, las ve) y en la fila de procesos (cuida RAM/CPU). **No** va dentro del aislamiento bwrap: es un programa del usuario y suele necesitar su propia configuración en `~`.
- Los secretos de Parley se tapan en el prompt, igual que con OpenRouter y AI Studio.
