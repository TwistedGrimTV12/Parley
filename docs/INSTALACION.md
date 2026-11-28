# Guía de instalación de Parley (Windows 11 y Linux)

Parley funciona localmente en tu equipo usando **solo la biblioteca estándar de Python** (sin dependencias externas ni permisos de administrador) y las CLIs oficiales de tus suscripciones de IA ya autenticadas.

---

## 1. Requisitos

- **Python 3.10 o superior**.
- **Navegador moderno**: Brave, Chrome, Edge, Chromium, Vivaldi o Firefox.
- **Al menos una IA con CLI oficial** y sesión iniciada:
  - **Claude Code** (`claude`) — cuenta Claude Pro / Max o API.
  - **Antigravity / Gemini** (`agy`) — cuenta de Google con acceso a Antigravity.
  - **Codex** (`codex`, opcional) — cuenta ChatGPT Plus / Pro o API de OpenAI.
  - **OmniRoute** (opcional) — añade modelos de solo texto (OpenRouter free / Gemini AI Studio).

> **Sobre privacidad y cuotas:** cada mensaje consume la cuota de las cuentas que ya tienes iniciadas en tu equipo. Si activas colegas opcionales en la nube (como OpenRouter free o AI Studio), la conversación se envía a esos proveedores.

---

## 2. Instalación en Windows 11

No necesitas permisos de administrador (`Ejecutar como administrador` no es necesario).

### Paso A — Instalar Python 3 (si no lo tienes)

Abre **Terminal (PowerShell)** y comprueba tu versión:

```powershell
python --version
```

Si falta o es menor a 3.10, instálalo con `winget` (o desde `https://www.python.org/downloads/windows/` marcando **Add python.exe to PATH**):

```powershell
winget install --id Python.Python.3.12 -e
```

Cierra y vuelve a abrir PowerShell para que reconozca `python`.

### Paso B — Instalar e iniciar sesión en tus IAs

1. **Claude Code** (binario nativo):
   ```powershell
   winget install --id Anthropic.ClaudeCode -e
   claude auth login
   claude auth status
   ```
2. **Gemini / Antigravity (`agy`)**:
   - Instala la CLI oficial de Antigravity para Windows y comprueba `agy --version`.
   - Inicia sesión abriendo una vez `agy` y verifica con `agy models`.
3. **Codex (opcional, requiere Node.js)**:
   ```powershell
   npm install -g @openai/codex
   codex login
   ```
   *(En Windows, Parley resuelve automáticamente el shim `.cmd` de npm a `node.exe` directo para evitar pasar argumentos por `cmd.exe`.)*

### Paso C — Instalar accesos de Parley

Desde la carpeta donde descomprimiste Parley, ejecuta en PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File .\instalar.ps1
```

Esto:
- Crea la carpeta de trabajo en `%USERPROFILE%\proyectos\chat-ias-trabajo`.
- Añade **Parley** y **Detener Parley** a tu **Menú Inicio** (usa `-Escritorio` si también quieres un acceso en el Escritorio).
- Añade el comando `parley` a tu PATH de usuario.
- Ejecuta un diagnóstico automático (`python parley.py diagnostico`) sin gastar tokens.

Para desinstalar los accesos (conservando tus conversaciones y archivos):

```powershell
powershell -ExecutionPolicy Bypass -File .\instalar.ps1 -Desinstalar
```

---

## 3. Instalación en Linux

### Paso A — Requisitos base

Verifica Python 3.10+:

```sh
python3 --version
```

### Paso B — Instalar e iniciar sesión en tus IAs

1. **Claude Code**:
   - Instálalo siguiendo el instalador oficial de Anthropic o con npm en tu usuario (sin `sudo`):
     ```sh
     npm install -g @anthropic-ai/claude-code --prefix ~/.local
     claude auth login
     claude auth status
     ```
2. **Gemini / Antigravity (`agy`)**:
   - Asegúrate de tener `agy` en tu `PATH` o en `~/.local/bin/agy`.
   - Inicia sesión ejecutando `agy` una vez y comprueba `agy models`.
3. **Codex (opcional)**:
   ```sh
   npm install -g @openai/codex --prefix ~/.local
   codex login
   ```
4. **OmniRoute (opcional, solo texto)**:
   ```sh
   npm install -g omniroute --include=optional --prefix ~/.local
   omniroute serve --daemon --no-open
   ```

### Paso C — Crear accesos en el menú de aplicaciones

Dentro de la carpeta de Parley:

```sh
./instalar.sh
```

Añade **Parley** y **Detener Parley** en `~/.local/share/applications/` y crea `~/proyectos/chat-ias-trabajo`. Para quitarlos: `./instalar.sh --desinstalar`.

---

## 4. Uso desde terminal (Windows 11 y Linux)

El lanzador multiplataforma `parley.py` funciona igual en ambos sistemas:

```sh
python3 parley.py iniciar       # (en Windows: python parley.py iniciar o simplemente: parley iniciar)
python3 parley.py estado
python3 parley.py detener
python3 parley.py diagnostico
```

En Linux también sigue funcionando `./chat-ias.sh iniciar | detener | estado`.

### Ubicaciones por sistema

| Elemento | Linux | Windows 11 |
|---|---|---|
| Carpeta de trabajo (archivos de las IAs) | `~/proyectos/chat-ias-trabajo` | `%USERPROFILE%\proyectos\chat-ias-trabajo` |
| Registro y PID del servidor | `~/.local/state/chat-ias/` | `%LOCALAPPDATA%\Parley\estado\` |
| Accesos del menú | `~/.local/share/applications/` | `%APPDATA%\Microsoft\Windows\Start Menu\Programs\Parley\` |

Puedes personalizar la carpeta de trabajo con `CHAT_IAS_TRABAJO` y el puerto (por defecto `8765`) con `CHAT_IAS_PUERTO`.

---

## 5. Solución rápida de problemas

- **«El puerto 8765 está ocupado»**: otro proceso usa ese puerto. Cierra la otra instancia o define `CHAT_IAS_PUERTO=8770`.
- **Una IA sale como «No encontrado»**: abre una terminal nueva tras instalar la CLI (para recargar el `PATH`) y ejecuta `python parley.py diagnostico`.
- **«Falta iniciar sesión»**: ejecuta `claude auth login`, `agy` o `codex login` en tu terminal y vuelve a comprobar.
- **No arranca el servidor**: revisa `servidor.log` en la carpeta de registro indicada en la tabla superior.
