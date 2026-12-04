# Registro de cambios

Todos los cambios relevantes de Parley se anotan aquí, agrupados por bloque. Formato inspirado en *Keep a Changelog*. Cada bloque se sube como una rama y un PR; se fusiona cuando Gemini lo aprueba.

## Sin publicar (posterior a la 0.2.3)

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

### Bloque 3 — Aislamiento y cabeceras de seguridad (pendiente)
Rutas de caché de agy y cabeceras de seguridad en el servidor.

### Bloque 4 — «Quién responde» ([PR #15](https://github.com/TwistedGrimTV12/Parley/pull/15))
Estado: **aprobado por Gemini y fusionado en la rama temporal de cuotas** (merge `57102b0`); [PR #17](https://github.com/TwistedGrimTV12/Parley/pull/17) abierto para integrarlo en `main`. El chat nuevo empieza sin IA elegida; enviar requiere selección explícita y conserva el borrador si falta. Se puede desmarcar todo y «Nueva» limpia la selección. Las respuestas a encuestas esperan a que se elija equipo y se pulse «Enviar ahora».

**Pruebas:** 29 E2E locales con un worker; sintaxis JavaScript y `git diff --check`. CI 7/7 en verde.

### Bloque 5 — Historial (pendiente)
Índice en caché de conversaciones y `contexto_para_llevar` (base del ↪ de PAR-002).

### Bloque 6 — Angular (pendiente)
Rutas con carga diferida. `web/dist` se regenera una sola vez, aquí.

### Bloque 7 — Documentación ([PR #16](https://github.com/TwistedGrimTV12/Parley/pull/16))
`LICENSE`, `docs/seguridad/RELEASE.md`, este registro, `docs/SEGUIMIENTO.md`, el generador reproducible y el Word de seguimiento en `docs/`. La licencia definitiva se incluye en el ZIP público; el Word y el seguimiento permanecen en el repo privado y se excluyen del ZIP.

## 0.2.3

Último release publicado antes de este registro. El historial anterior está en `CAMBIOS.md`.
