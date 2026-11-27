# Guía de instalación de las IAs para Parley (Linux)

Parley no instala programas ni ejecuta `sudo` por su cuenta: utiliza las CLIs oficiales instaladas en tu usuario con su sesión ya iniciada.

## 1. Requisitos base

- **Python 3.10 o superior** (solo biblioteca estándar).
- Un navegador moderno (`brave`, `chromium`, `google-chrome` o `firefox`).
- Carpeta de trabajo con permisos de escritura (por defecto `~/proyectos/chat-ias-trabajo`).

## 2. Claude Code (`claude`)

1. Instala Claude Code en tu usuario:
   ```sh
   curl -fsSL https://claude.ai/install.sh | bash
   ```
2. Inicia sesión con tu cuenta de Claude:
   ```sh
   claude auth login
   ```
3. Comprueba que está listo:
   ```sh
   claude auth status
   ```

## 3. Gemini / Antigravity (`agy`)

1. Asegúrate de tener el binario `agy` en tu `PATH` o en `~/.local/bin/agy`.
2. Inicia sesión abriendo una vez:
   ```sh
   agy
   ```
3. Verifica que responde y lista los modelos:
   ```sh
   agy models
   ```

## 4. OpenRouter free vía OmniRoute (opcional)

Parley funciona solo con Claude y Gemini. Si quieres sumar OpenRouter free como tercer colega (solo texto, sin acceso a archivos):

1. Instala OmniRoute sin `sudo`:
   ```sh
   npm install -g omniroute --include=optional --prefix ~/.local
   ```
2. Arráncalo en segundo plano:
   ```sh
   omniroute serve --daemon --no-open
   ```

## 5. Accesos en el menú de aplicaciones

Dentro de la carpeta de Parley:

```sh
./instalar.sh
```

Añade las entradas **Parley** y **Detener Parley** en `~/.local/share/applications/`.
