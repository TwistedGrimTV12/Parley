# Seguridad y límites conocidos de Parley

Este documento describe qué garantiza Parley en cada sistema operativo, qué comprobaciones reales se han ejecutado y qué limitaciones conocidas permanecen abiertas.

## Principio: «Contrato no es ejecución»

Conviene distinguir tres capas distintas:

1. **Aislamiento del sistema operativo (`aislamiento.py`)**: barrera a nivel de kernel (namespaces de `bubblewrap` en Linux) que impide leer, escribir o ver procesos fuera de lo permitido, independientemente de lo que haga o decida la CLI.
2. **Contrato declarado (`capacidades()` + `argv` / `--settings`)**: lo que Parley informa en `/estado` y la interfaz, y las banderas/reglas que envía a cada CLI (`claude`, `agy`, `codex`).
3. **Cumplimiento real del binario de terceros**: si la CLI instalada obedece efectivamente esas banderas en el equipo del usuario.

Parley controla las capas 1 (en Linux) y 2; los tests de contrato verifican coherencia entre `capacidades()` y `argv`, pero **no sustituyen** la prueba contra los binarios reales en cada plataforma.

---

## Qué protege Parley según el sistema operativo

| IA / CLI | Linux (con `bwrap`) | Windows 11 (sin sandbox del sistema) |
|---|---|---|
| **Claude (`claude`)** | Confinado en `bwrap` (FS en solo lectura salvo `TRABAJO` si edita, `--unshare-pid`, secretos/configs protegidos). Sin `sin_permisos`, `--disallowedTools Bash PowerShell`. | Sin sandbox del SO. Sin `sin_permisos`, bloquea `Bash`/`PowerShell` (`--disallowedTools`). Con `acceso_pc` sin `windows_permitir_shell`, la shell queda bloqueada incluso con `sin_permisos`, más reglas `Read`/`Edit` `deny` como defensa en profundidad. |
| **Gemini (`agy`)** | Confinado en `bwrap`; neutraliza `mcp_config.json`, `hooks.json`, `plugins` y caché MCP (globales y de workspace). Sin edición o en rol de lectura va con `--mode plan` (sin herramientas). | Sin sandbox del SO. En solo lectura o con `acceso_pc` (sin `windows_permitir_shell`) queda en `--mode plan`. Con edición activa recibe `--settings` (`ajustes_gemini()`) con `deny: ["mcp(*)"]`, `allowNonWorkspaceAccess`, `statusLine`/`title` desactivados y reglas `read_file`/`write_file` `deny`. |
| **Codex (`codex`)** | Confinado en `bwrap` + sandbox propio (`read-only` o `workspace-write`, salvo `sin_permisos`). | Depende de su sandbox propio (`--sandbox read-only` o `workspace-write`). Con `acceso_pc` sin `windows_permitir_shell`, se bloquea `--dangerously-bypass-approvals-and-sandbox` (no la ejecución dentro del sandbox). |
| **Solo texto (`deepseek`, `aistudio`)** | Sin herramientas locales (solo texto vía OmniRoute / API). | Sin herramientas locales (solo texto vía OmniRoute / API). |

---

## Aislamiento de MCP, hooks, plugins y configuración heredada (M-5)

### Claude (`claude`)
- **Mecanismo**: `--setting-sources user --strict-mcp-config --no-chrome --settings '{"disableAllHooks":true,...}'` en `responder_claude()` y también en `_pedir_modelos_claude()`.
- **Cobertura**: impide cargar servidores MCP de usuario, plugins o conectores, ignora `.claude/settings.json` / `.mcp.json` del workspace y desactiva hooks.
- **Verificación real**: `AislamientoMcpClaudeReal` (0 tokens, `initialize` + `mcp_status` contra el binario real `claude` con control positivo).

### Codex (`codex`)
- **Mecanismo**: `--ignore-user-config --ignore-rules --disable hooks --disable plugins --disable apps` en `responder_codex()`.
- **Cobertura**: ignora `~/.codex/config.toml` (incluidos `mcp_servers`, `approval_policy`, `sandbox_mode` y proyectos `trusted`), `.rules` y automatizaciones.
- **Verificación**: comprobado por `argv` (`ContratosCapacidadesYMcp`) y prueba offline previa con `bwrap`; no hay prueba automatizada contra binario real en Windows.

### Gemini (`agy`)
- **En Linux (`bwrap`)**:
  - `aislamiento.envolver_comando(..., ia="gemini")` sustituye en solo lectura por `{}` los archivos `mcp_config.json` y `hooks.json` tanto globales (`~/.gemini/config/`) como del workspace (`.agents`, `.agent`, `_agents`, `_agent`), y oculta con `--tmpfs` `~/.gemini/config/plugins` y la caché `~/.gemini/antigravity-cli/mcp`.
  - Se aplica tanto a `responder_gemini()` como a `cuotas_gemini()` (`agy -p /quota --mode plan --settings ...`) y `_pedir_modelos_gemini()` (`agy models`).
  - **Verificación real**: `AislamientoMcpGeminiReal` comprueba contra `agy` real que dentro de `bwrap` **no** arranca un servidor MCP stdio canario global, mientras que el control positivo fuera de `bwrap` sí lo arranca.
- **En Windows (sin `bwrap`)**:
  - `ajustes_gemini(config, solo_lectura=...)` pasa siempre `--settings` con:
    - `permissions.deny` incluyendo `"mcp(*)"` (bloquea invocación de herramientas MCP en todos los modos, incluso con `--dangerously-skip-permissions`).
    - `permissions.allow: []` en todo turno salvo `sin_permisos` con edición activa.
    - `allowNonWorkspaceAccess`: `false` fuera de `acceso_pc` con edición, evitando acceso fuera de la carpeta de trabajo; sin `--add-dir HOME` en turnos `solo_lectura`.
    - `statusLine: {"enabled": false}` y `title: {"enabled": false}` para evitar que scripts configurados en `settings.json` corran al abrir sesión.
    - Con `acceso_pc`, reglas `read_file(...)` y `write_file(...)` de defensa en profundidad sobre secretos (`.ssh`, `.gnupg`, `.aws`, `.kube`, `.omniroute`, `ESTADO`, `.claude`, `.codex`), scripts de arranque, `~/.gemini/config`, `~/.gemini/antigravity-cli/settings.json` y la carpeta del programa (normalizadas con `/` y sin letra de unidad).
  - **Verificación real**: `AislamientoMcpGeminiReal.test_agy_real_acepta_settings_de_responder_gemini` confirma que `agy` real acepta la sintaxis del JSON generado por `ajustes_gemini()` sin errores en los 4 perfiles de permisos.
- **Limitación conocida de `agy` en Windows (`agy` 1.5.20)**:
  - `agy` no ofrece `--strict-mcp-config` ni un flag para desactivar `hooks.json` o plugins desde la línea de comandos.
  - Se verificó empíricamente contra `agy 1.5.20` que `permissions.deny: ["mcp(*)"]` bloquea el permiso de llamada a herramientas MCP, pero **no impide** que `agy` arranque al inicio los procesos stdio declarados en `%USERPROFILE%\.gemini\config\mcp_config.json` (ni desactiva `hooks.json` o plugins globales/del workspace).
  - Parley no sobrescribe `USERPROFILE` / `HOME` al lanzar `agy` en Windows porque rompería la resolución de `~`, herramientas locales y credenciales del usuario. En Windows, el aislamiento MCP/hooks de `agy` queda en modo «mejor esfuerzo».

---

## Limitaciones conocidas y deuda técnica explícita

1. **«Shell bloqueada en Windows» vs Codex (`ejecuta=True`)**: cuando `windows_permitir_shell` está desactivado con `acceso_pc`, Codex no recibe `--dangerously-bypass-approvals-and-sandbox`, pero **mantiene `ejecuta=True`** dentro de su propio sandbox (`workspace-write` o `read-only`). El nombre de la opción puede llevar a pensar que ningún modelo ejecuta comandos; en realidad impide saltar el sandbox de Codex, no desactiva la ejecución dentro de él.
2. **Las reglas `deny` no frenan una shell en Windows**: tanto en Claude como en `agy`, si el usuario activa la ejecución de comandos (`sin_permisos` o `gemini_puede_editar` con `windows_permitir_shell`), un comando de consola puede leer o escribir archivos que `Read`/`Edit` o `read_file`/`write_file` deniegan.
3. **Cobertura real vs `argv` y validación pendiente en Windows (M-6)**: las pruebas contra binarios reales (`AislamientoMcpClaudeReal`, `AislamientoMcpGeminiReal`) se ejecutan en Linux; en Windows nativo aún falta validar en CI (`windows-latest`) el comportamiento real del sandbox de Codex (`--sandbox read-only`/`workspace-write`), de `agy` y de la limpieza de procesos con Job Objects.
4. **Carpetas de persistencia aún inexistentes en Linux**: `bwrap` no puede montar `--ro-bind` sobre una ruta que no existe todavía en el host (por ejemplo, `~/.config/environment.d` si nunca se creó). Cuando esa carpeta no existe, no queda protegida frente a escritura si `acceso_pc` con escritura estuviera activo.
5. **Combinación Codex en Windows (`codex_puede_editar=False`, `sin_permisos=True`, `acceso_pc=True`, shell bloqueada)**: al tener `sin_permisos=True` pero la shell bloqueada, Codex pasa a `--sandbox workspace-write` (coherente con `capacidades()`, donde `edita=True`) y recibe `--add-dir HOME`, lo que otorga escritura en la carpeta personal dentro de su sandbox.
6. **Autoedición de Parley**: la carpeta del programa y `config.json` quedan protegidos en solo lectura dentro de `bwrap`; habilitar la edición del código de Parley desde Parley requiere `CHAT_IAS_PERMITIR_AUTOEDICION=1` al arrancar el servidor (nunca se lee de `config.json`), y aun así `config.json` y `uso.json` siguen en solo lectura.
7. **Primer arranque de `agy` bajo `bwrap` (riesgo pendiente de reproducción)**: `~/.gemini/config` queda en solo lectura. El test real de aislamiento crea previamente `projects/default-cli-project.json`; por tanto, no valida el arranque con esa configuración existente pero sin proyecto por defecto. Si `agy` intenta crear ese archivo al iniciar, el primer turno podría fallar. Falta reproducir el caso con un HOME temporal y comprobar también el caso sin directorio de configuración. No se considera corregido ni se recomienda desactivar el aislamiento como solución.
8. **Deuda de seguridad fuera del Bloque 1** (detallada en `docs/AUDITORIA-SEGURIDAD-2026-11.md`):
   - **M-2**: consentimiento explícito y aviso de privacidad antes de enviar conversaciones a proveedores externos gratuitos (OpenRouter free / Gemini AI Studio).
   - **M-3**: verificación criptográfica / firma de releases en `actualizador.py` antes de ejecutar actualizaciones.
   - **M-4**: permisos restrictivos (`0600`/`0700`) y ubicación estándar de datos privados en todos los entornos.
   - **B-1..B-7**: endurecimiento de `imagenes_de()`, detalles HTTP, `SO_EXCLUSIVEADDRUSE` en Windows, retención de `.versiones/`, PDFs, revisión legal del token OAuth para cuotas y guías de instalación.
