# Registro de cambios

Todos los cambios relevantes de Parley se anotan aquí, agrupados por bloque. Formato inspirado en *Keep a Changelog*. Cada bloque se sube como una rama y un PR; se fusiona cuando Gemini lo aprueba.

## Sin publicar

**Corregido**
- En Delegado solo Claude o Codex pueden coordinar, porque integran el trabajo de los ayudantes leyendo archivos. Gemini, DeepSeek y AI Studio como coordinadores se rechazan en el servidor (400 `delegado_coordinador_invalido`) y la interfaz avisa y no envía la ronda.

**Limitaciones conocidas**
- Pendiente de verificar con una llamada real que `agy 1.5.29` puede leer archivos en modo plan. No afecta hoy a Delegado, porque Gemini solo puede ayudar, no coordinar.

## 0.3.0

Cambios fusionados en `main` desde la 0.2.5. Pendiente de etiquetar `v0.3.0` tras la validación manual de `↪`.

**Cambiado**
- Rediseño de la interfaz, PWA y filtrado de MCP ([PR #27](https://github.com/TwistedGrimTV12/Parley/pull/27)).
- Accesibilidad de imágenes y sección «Acerca de / Legal» ([PR #26](https://github.com/TwistedGrimTV12/Parley/pull/26)).

**Corregido**
- Ayuda de MCP y fallo intermitente en `mcp.spec.ts` ([PR #28](https://github.com/TwistedGrimTV12/Parley/pull/28)).
- Contador, carreras y errores en skills fijas y panel de documentos ([PR #29](https://github.com/TwistedGrimTV12/Parley/pull/29)).
- Errores HTTP, carreras al cambiar de chat y atajos en `app.js` ([PR #30](https://github.com/TwistedGrimTV12/Parley/pull/30)).
- Carreras pendientes de cambio de chat, reintentar y cola de skills ([PR #31](https://github.com/TwistedGrimTV12/Parley/pull/31)).
- `enviar()` ya no invalida el chat, y los `POST /config` van en cola para que un `/estado` lento no pise la configuración ([PR #32](https://github.com/TwistedGrimTV12/Parley/pull/32)).
- Al renombrar una carpeta de skills, se conserva el texto si termina de cargar la lista de skills o vuelve a llegar la misma configuración ([PR #33](https://github.com/TwistedGrimTV12/Parley/pull/33)).
- Los textos del panel de documentos se traducen al inglés ([PR #35](https://github.com/TwistedGrimTV12/Parley/pull/35) y [PR #38](https://github.com/TwistedGrimTV12/Parley/pull/38), este con «Copy content», «Close document panel» y «Document view»).
- `↪` (llevar contexto) ya no pierde el mensaje ni la ruta del adjunto ([PR #36](https://github.com/TwistedGrimTV12/Parley/pull/36)).
- `#bl-recientes` se repinta al cambiar de conversación, enviar, renombrar o borrar, y descarta respuestas tardías de `/conversaciones`. El menú `/` oculta las acciones que no aplican según las IAs activas, guarda el borrador al elegir una acción e ignora `/` con Ctrl, Meta, Alt o durante IME ([PR #37](https://github.com/TwistedGrimTV12/Parley/pull/37)).

**Limitaciones conocidas**
- Si otra ventana cambia la configuración mientras carga `/estado`, la carga inicial puede aplicar datos viejos.
- Falta probar a mano el recorrido completo de `↪` (#36): que una sesión nueva de Codex recupere del adjunto un dato exacto que quedó fuera del prompt.
- Los textos del menú `/` en `app.js` siguen fijos en español.
- El test de la cola de guardados depende de un margen de 1 s; si falla, no detecta la regresión, pero no da falsos rojos.

## 0.2.5

**Cambiado**
- El actualizador consulta `latest.json` del release público para detectar versiones nuevas y mostrar sus notas sin usar la API de GitHub. Si el archivo no está disponible, consulta la redirección del último release para detectar su versión.
- La guía de publicación exige generar y subir `latest.json` con cada release.

**Añadido**
- `tools/firma_release.py latest` genera `latest.json` a partir del tag y las notas, sin usar la clave privada de firma.

## 0.2.4

### Bloque 2 — Recursos y aviso de RAM sin bloqueo ([PR #13](https://github.com/TwistedGrimTV12/Parley/pull/13))

Estado: **aprobado por Gemini y fusionado** (commit `33201ee`, merge `1148144`).

**Cambiado**
- `recursos.py`: `_esperar_memoria` pasa a `_avisar_memoria`. Comprueba la RAM una vez al tomar plaza, sin `sleep` ni espera. El perfil `ligero` baja a 2048 MiB.
- `app.js` / `i18n.js`: con `motivo === "memoria"` se muestra un aviso (`toast-aviso`) y el turno sigue. Se actualiza la ayuda del perfil `ligero`.
- `servidor.py`: todas las IAs de solo texto (`IAS_SOLO_TEXTO`: `deepseek`, `aistudio`) se saltan la cola local de procesos.

**Añadido**
- `memoria_total_mb()` y `perfil_recomendado()` (≤ 8192 MiB → `ligero`; más, o desconocida → `normal`). Incluye lectura de memoria en Windows.
- Pruebas: `tests/test_recursos.py` y `e2e/recursos.spec.ts`.

**Corregido**
- Gemini AI Studio (`aistudio`) entraba por error en la cola local de procesos.

**Pruebas:** 34 Python y 1 E2E (Codex); 34 + 23 (2 omitidas) + 27 Python y comprobaciones de sintaxis (Gemini). **No probado:** lectura de memoria en Windows real; suite completa.

### Bloque 1 — Cuotas ([PR #14](https://github.com/TwistedGrimTV12/Parley/pull/14))
Estado: **aprobado por Gemini y fusionado** (merge `40d5a8d`). Unifica el encabezado y el panel en «% restante» por defecto, con alternador persistente a «% usado». Usa solo la cuota de la sesión de cinco horas; si falta, muestra tokens. OpenRouter free y Gemini AI Studio muestran consumo en tokens sin barra porcentual. Claude conserva la utilización de cinco horas recibida en los eventos de cuota. El botón de reintento avisa del consumo posible.

**Pruebas:** 9 Python y 18 E2E locales del área afectada, un worker; sintaxis JavaScript y `git diff --check`. CI 7/7 en verde.

### Bloque 3 — Aislamiento y cabeceras de seguridad ([PR #18](https://github.com/TwistedGrimTV12/Parley/pull/18))
Estado: **fusionado en `main`** (`cfc4429`); auditoría de Gemini: aprobado; CI 7/7 en verde.

**Cambiado**
- `aislamiento.py`: el estado de Gemini (`~/.gemini/antigravity-cli`) se monta en `--tmpfs` en cada turno. Solo se reinyectan, en solo lectura, los archivos estáticos de identidad. `conversations/`, `brain/` e `history.jsonl` del equipo quedan ocultos y no se escribe nada persistente, con o sin acceso al PC.
- `servidor.py`: Claude se lanza con `--no-session-persistence`, así que no guarda ni cruza sesiones en disco.
- `servidor.py`: los archivos estáticos de `web/dist/` con hash de 8 caracteres (sin `.html`) se sirven con `Cache-Control: private, max-age=31536000, immutable`, y solo con sesión válida. Todo HTML con `CLAVE` inyectada, los estáticos sin hash y la API JSON siguen en `no-store`. Se mantienen `nosniff`, CSP y `Referrer-Policy: no-referrer`.

**Pruebas:** Codex: 90 específicas y suite Python completa (591 correctas, 6 omitidas, entre ellas las de bubblewrap real). Gemini: `test_aislamiento.py` 30/30 con `bwrap` real; 186 correctas y 3 omitidas (solo Windows nativo). `git diff --check` limpio.

**Límites conocidos:** el `--tmpfs` aplica en Linux con `bwrap`; en Windows sigue sin sandbox del sistema operativo. Sin cambios del bloque 5 en este PR.

### Bloque 4 — «Quién responde» ([PR #15](https://github.com/TwistedGrimTV12/Parley/pull/15))
Estado: **aprobado por Gemini y fusionado** en la rama temporal de cuotas (merge `57102b0`) y después en `main` mediante el [PR #17](https://github.com/TwistedGrimTV12/Parley/pull/17) (merge `0c9a12d`). El chat nuevo empieza sin IA elegida; enviar requiere selección explícita y conserva el borrador si falta. Se puede desmarcar todo y «Nueva» limpia la selección. Las respuestas a encuestas esperan a que se elija equipo y se pulse «Enviar ahora».

**Pruebas:** 29 E2E locales con un worker; sintaxis JavaScript y `git diff --check`. CI 7/7 en verde.

### Bloque 5 — Historial y contexto para llevar ([PR #19](https://github.com/TwistedGrimTV12/Parley/pull/19))
Estado: **en corrección** tras la auditoría de Gemini (con cambios); no fusionado.

**Añadido**
- `servidor.py`: índice en caché del historial, invalidado por `(st_mtime_ns, st_size)` y carpeta.
- `servidor.py`: `POST /llevar-contexto` genera `contexto_para_llevar` y lo guarda como adjunto privado (`0600`). Exige sesión y cabecera `X-Parley-Clave`.
- `app.js`: botón ↪ (PAR-002) que abre un chat nuevo con el adjunto y marca la IA destinataria.

**Corregido**
- El `<select>` cambiado por código no actualizaba el equipo de los chips.

**Pruebas:** Codex: 593 Python correctas, 6 omitidas; E2E de ↪ con un worker. Gemini: 178 correctas, 3 omitidas. CI de Windows en rojo (aserción de permisos sin guarda de SO); en corrección.

**Límites conocidos:** cada `*_contexto_*.md` permanece en `TRABAJO/adjuntos/`, visible para el sandbox de las IAs, hasta que se quite el adjunto o lo barra la limpieza automática (ver abajo).

**Corregido después ([PR #22](https://github.com/TwistedGrimTV12/Parley/pull/22), `c066b65`):** `POST /borrar-contexto` borra el borrador al quitar el adjunto; al arrancar y cada hora se eliminan los `*_contexto_*.md` huérfanos de más de 24 h. Se conservan los referenciados por mensajes guardados; no se siguen enlaces simbólicos ni se tocan otros adjuntos.

### Bloque 6 — Angular con carga diferida ([PR #20](https://github.com/TwistedGrimTV12/Parley/pull/20), `7e5f04e`)
Rutas con carga diferida. `web/dist` se regenera una sola vez, aquí.

**Cambiado**
- `web/src/app/app.routes.ts`: `/` y `/chat` cargan `InstaladorComponent` y `ChatComponent` con `loadComponent`. Cada pantalla descarga solo su chunk.
- `web/dist` regenerado: chunks separados por ruta y `modulepreload` del chunk común.

**Medición (build de producción):** archivos iniciales 297,24 → 249,16 kB (−48,08 kB); transferencia estimada 76,66 → 68,08 kB (−8,58 kB).

**Pruebas:** Codex: 142 Angular correctas, incluidas las de rutas (3/3). Gemini: 18/18 E2E de la barra de conversaciones y comprobación real con un worker (`/` ~69 ms, `/chat` ~75 ms, sin errores de consola ni violaciones de CSP).

### Bloque 7 — Documentación ([PR #16](https://github.com/TwistedGrimTV12/Parley/pull/16))
`LICENSE`, `docs/seguridad/RELEASE.md`, este registro, `docs/SEGUIMIENTO.md`, el generador reproducible y el Word de seguimiento en `docs/`. La licencia definitiva se incluye en el ZIP público; el Word y el seguimiento permanecen en el repo privado y se excluyen del ZIP.

## 0.2.3

Último release publicado antes de este registro. El historial anterior está en `CAMBIOS.md`.
