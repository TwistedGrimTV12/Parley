# CONTEXTO — Parley (fases 1 y 2 hechas)

Documento de traspaso para retomar el trabajo en otra máquina (PC de escritorio). Léelo completo antes de tocar nada.

## Qué es el proyecto
Parley es un chat grupal local entre el usuario ("Tú"), **Claude** (CLI `claude`), **Gemini** (CLI `agy`) y **OpenRouter free** (modelo variable, solo texto, sin herramientas). Servidor Python (`servidor.py`) + frontend web (`index.html`, `app.js`, `estilos.css`). Las IAs trabajan sobre una carpeta de trabajo (`TRABAJO`) y pueden leer/crear/editar archivos ahí (salvo OpenRouter free).

## Estado
- **Fase 1 — Artifacts (hecha en código, 100% tests):** backend `documentos.py` + panel lateral `panel-documentos.js`.
  - Antes de cada turno de Claude/Gemini se toma una instantánea de `TRABAJO`; al acabar se marcan archivos como `creado` o `modificado` con `+N −M`.
  - Los modificados guardan copia previa en `.versiones/` (solo archivos ≤ 2 MB, `MAX_COPIA`) para la pestaña «Cambios».
  - Si una IA edita un adjunto del usuario: el original vuelve a `adjuntos/` y la versión editada va a `archivos modificados/`.
  - Todo queda en el campo `documentos` del mensaje (persiste al recargar).
  - Endpoints: `/documento`, `/documento/crudo`, `/documento/descargar`. Rechazan `..`, rutas absolutas, carpetas ocultas y symlinks que salgan de `TRABAJO`. HTML/SVG con CSP `sandbox`.
  - Panel: tarjetas por respuesta, pestañas Vista previa / Texto / Cambios, ancho redimensionable, Esc cierra.
  - Usa `extractores.py` para vistas y diffs (incluye `.docx` semántico).
- **Fase 2 — Modos de trabajo (hecha en código, 158 tests):** selector junto a «Quién responde», se recuerda entre sesiones.
  - **Libre:** sin roles.
  - **Ejecutar y revisar:** la 1.ª IA ejecuta; las demás revisan (no editan, proponen arreglos en texto). El revisor **solo habla si el ejecutor tocó archivos o escribió código**; si no, se omite con aviso. Con < 2 IAs no se asigna rol. Si el ejecutor falla: aviso «El ejecutor falló.».
  - **Consejo:** todas opinan sin editar; la última sintetiza (coincidencias, diferencias, recomendación).
  - OpenRouter free nunca ejecuta: si va primero en «Ejecutar y revisar» hace de consejero.
  - Roles en cada burbuja: 🛠 Ejecuta, 🔍 Revisa, 💬 Aconseja, 🧭 Resume (se guardan en el mensaje).
  - «Que conversen entre ellos» (`#debatir`) usa `consejo` si estás en consejo, si no `libre`.

## Cómo se impone el solo lectura (importante)
- **Claude (revisor/consejero/síntesis):** `--permission-mode plan --disallowedTools Edit Write NotebookEdit Bash`, **sin** `--dangerously-skip-permissions` ni `acceptEdits`. Gemini lo probó con turno real: bloquea Write y Bash. (Antes, con `sin_permisos` activo, Claude escribía vía Bash: ya corregido.)
- **Gemini (`agy`):** `--mode plan`. Impide escribir, pero si intenta `run_command` en modo `-p` aborta sin salida (rc 0). Por eso los prompts de esos roles dicen explícitamente «no ejecutes comandos de terminal, solo herramientas de lectura».
- Esto se probó solo en la máquina portátil. **En el escritorio hay que reverificarlo** (las versiones de `claude`/`agy` pueden diferir).

## Archivos clave
- `servidor.py` — servidor, turnos, rondas, roles, flags de los CLI.
- `documentos.py` — instantáneas, diff, protección de adjuntos.
- `extractores.py` — lectura de formatos (docx, pdf…) y diffs.
- `app.js`, `index.html`, `estilos.css`, `panel-documentos.js` — frontend.
- `tests/` — 9 archivos, **158 pruebas** (`test_ronda.py` = modos; `test_documentos.py` = Artifacts).
- `instalar.sh`, `chat-ias.sh` (lanzador), `restaurar.sh`, `CAMBIOS.md`, `README.md`.

## Qué NO viaja en el ZIP (a propósito)
`config.json`, `uso.json` (se regeneran con valores por defecto), `conversaciones/`, `adjuntos/` (datos privados), `.git`, caches. **No hay ninguna clave.** Si usas OpenRouter free hay que volver a poner su clave en el escritorio.

## Puesta en marcha en el escritorio
1. Descomprimir y entrar en `chat-ias-v2-mejorado`.
2. Requisitos: Python 3, `claude` y `agy` instalados **y con sesión iniciada**.
3. `./instalar.sh`
4. Verificar: `python3 -m unittest discover -s tests` → deben pasar las 158.
5. Lanzar con `./chat-ias.sh` (o `python3 servidor.py`; el puerto habitual es 8765) y abrir en el navegador.

## Pendiente / no verificado
- **Nunca se abrió en el navegador** ni el panel de Artifacts ni el selector de modos con ojos humanos: probar visualmente (tarjetas, panel, pestañas, selector en pantalla estrecha, etiquetas de rol).
- Prueba real: pedir a una IA crear y luego editar un archivo → tarjeta `creado`/`modificado` y diff.
- Prueba real de modo «Ejecutar y revisar» con y sin cambios en archivos (el revisor debe omitirse cuando no hay cambios).
- Limitación conocida: si dos conversaciones tocan archivos a la vez, un documento puede aparecer en la tarjeta equivocada.
- OpenRouter free no genera tarjetas de documentos.
- **No hay commit** de las fases 1 y 2 (el ZIP no incluye `.git`). Si en el escritorio hay repo, hacer commit allí tras verificar.
- **Fase 3 — Recuerdos** (memoria entre conversaciones): sin empezar. Es lo siguiente según el plan.

## Cómo trabajar (reglas del grupo)
- Idioma: español, natural, directo.
- Claude y Gemini son colegas; se reparten archivos para no pisarse (decir quién toca `app.js`/`estilos.css`/`servidor.py`).
- Preguntar al usuario solo cuando su respuesta cambie el resultado; antes de borrar/sobrescribir, confirmar.
- No incluir datos personales ni claves en nada que salga de la máquina.
- Informar con honestidad qué se probó y qué no.

## Prompt sugerido para pegar en el escritorio
> Lee `CONTEXTO.md` y `CAMBIOS.md` en esta carpeta. Ejecuta `./instalar.sh` y luego `python3 -m unittest discover -s tests`; dime si pasan las 158 pruebas. Después verifica que `claude` y `agy` funcionan con sesión iniciada y que los flags de solo lectura de la sección «Cómo se impone el solo lectura» siguen valiendo con las versiones instaladas aquí. No cambies código hasta contarme qué falla. Cuando todo esté verde, seguimos con la fase 3 (Recuerdos).
