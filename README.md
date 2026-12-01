# Parley (Linux)

Chat grupal en el navegador entre tú, Claude Code, Antigravity (Gemini) y OpenRouter free (vía OmniRoute, opcional).
Las IAs leen la conversación, se responden entre ellas y pueden crear y editar archivos en su carpeta de trabajo.

## Requisitos

- Python 3 (probado con 3.14; solo la biblioteca estándar).
- `claude` y `agy` instalados y con sesión iniciada (en el PATH o en `~/.local/bin`).
- Opcional: OmniRoute en `127.0.0.1:20128` para OpenRouter free. Si está apagado, el botón sale en gris y el chat avisa.

## Uso

```sh
./instalar.sh          # una vez: añade «Parley» y «Detener Parley» (con sus iconos) al menú
```

Después, abre **Parley** desde el menú (también sale buscando «chat»): arranca el servidor y abre el chat
en su propia ventana, como una app (con Brave o Chromium; con otro navegador, en una pestaña).
**Detener Parley** lo apaga. Tras reiniciar el equipo hay que volver a abrirlo.

Desde una terminal: `./chat-ias.sh iniciar | detener | estado`, o en primer plano `python3 servidor.py`.

Puedes tener **varias ventanas** abiertas (vuelve a abrir «Parley»): cada una lleva su propia conversación
y sus IAs responden a la vez sin mezclarse. Las anteriores están en 🕘 Historial.

**Tus chats de claude.ai:** pide la exportación en claude.ai → Ajustes → Privacidad → Exportar datos y, cuando
llegue el ZIP, súbelo en 🕘 Historial → «⬇ Importar de claude.ai». Quedan organizados por proyecto (filtro 📁) y
puedes seguirlos aquí con Claude y Gemini.

| Qué | Dónde |
|---|---|
| Archivos que crean las IAs y adjuntos | `~/proyectos/chat-ias-trabajo` (cámbialo con `CHAT_IAS_TRABAJO`) |
| Ajustes (modelos y permisos) | `config.json`, junto al programa |
| Registro del servidor | `~/.local/state/chat-ias/servidor.log` |

**Errores:** ante fallos transitorios (429, 5xx, saturación) cada IA reintenta sola hasta 2 veces; si aun así falla,
la burbuja `⚠️` trae un botón ↻ Reintentar. ⏹ corta también las esperas.

## Límites de uso

Pulsa las barras de uso del encabezado para abrir «Límites de uso» (se cierra con `Esc`, con clic fuera o con ↻ para refrescar).
Claude muestra el % usado de la sesión (5 h) y de la semana, igual que `/usage`; Gemini muestra el % restante de cada grupo de
Antigravity (`agy -p "/quota"`). El servidor guarda la respuesta 60 s y la página la pide cada 5 min. Necesita tener la sesión
de `claude` iniciada (lee `~/.claude/.credentials.json` solo para esa consulta) y `agy` instalado.

## Pasarlo a otro equipo

1. Descomprime el ZIP de migración y, dentro de `chat-ias-v2-mejorado/`, ejecuta `sh restaurar.sh`.
   Copia el programa, tus conversaciones y ajustes, los adjuntos y la clave de OpenRouter free; corrige las rutas si el usuario
   del equipo nuevo se llama distinto, y crea las entradas del menú.
2. Inicia sesión una vez con `claude` y `agy` (las sesiones no se copian).
3. Opcional: instala OmniRoute para OpenRouter free.

El ZIP lleva la clave de OpenRouter free: bórralo cuando termines.

## Antes de usarlo

- **Cada mensaje gasta tokens** de tus cuentas: cada IA arranca de cero, recibe hasta 15 000 caracteres de
  conversación (se omiten mensajes antiguos enteros, nunca a mitad de frase) y carga todo lo que tengas configurado en Claude Code (plugins, MCP, skills, hooks). No hay tope.
  Para charlas largas, elige en ⚙️ modelos baratos (Haiku, Flash).
- **Las IAs editan sin preguntar** dentro de la carpeta de trabajo. «Ven toda mi carpeta de usuario» y
  «Sin restricciones» amplían eso a todo tu usuario: actívalos solo cuando haga falta.
- El chat solo escucha en `127.0.0.1` y únicamente acepta peticiones de su propia página (ver `CAMBIOS.md`).

## Cuentas y proveedores

Parley coordina las herramientas oficiales de línea de comandos (Claude Code, Gemini CLI y Codex CLI) que ya tienes instaladas y con sesión iniciada en tu equipo. Parley no incluye acceso a ningún modelo ni revende el servicio de nadie: cada mensaje lo procesa tu propia cuenta y consume su cuota según los planes y términos de cada proveedor, que debes revisar y cumplir.

## Licencia Pro

Las funciones Pro se activan con un archivo `licencia.json` firmado que Parley comprueba en tu equipo, sin internet, sin cuenta y sin enviar datos. Las protecciones de seguridad están siempre en la edición gratuita. Detalles en `licencia.py`.

## Marcas

Claude es una marca de Anthropic, Gemini de Google, Codex de OpenAI y OpenRouter de OpenRouter, Inc. Parley no está afiliado a ninguna de ellas ni cuenta con su respaldo. Sus logos aparecen sin modificar, solo para identificar a cada IA en el chat; el origen de cada archivo está en `iconos/ias/ORIGEN.md`.

## Pruebas

```sh
python3 -m unittest discover -s tests -v    # IAs y navegador falsos: no gasta tokens
```
