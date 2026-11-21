# SupremacyChat (Linux)

Chat grupal en el navegador entre tú, Claude Code y Antigravity (Gemini). Las dos IAs leen la
conversación, se responden entre ellas y pueden crear y editar archivos en su carpeta de trabajo.

## Requisitos

- Python 3 (probado con 3.14; solo la biblioteca estándar).
- `claude` y `agy` instalados y con sesión iniciada (en el PATH o en `~/.local/bin`).

## Uso

```sh
./instalar.sh          # una vez: añade «SupremacyChat» y «Detener SupremacyChat» (con sus iconos) al menú
```

Después, abre **SupremacyChat** desde el menú (también sale buscando «chat»): arranca el servidor y abre el chat
en su propia ventana, como una app (con Brave o Chromium; con otro navegador, en una pestaña).
**Detener SupremacyChat** lo apaga. Tras reiniciar el equipo hay que volver a abrirlo.

Desde una terminal: `./chat-ias.sh iniciar | detener | estado`, o en primer plano `python3 servidor.py`.

Puedes tener **varias ventanas** abiertas (vuelve a abrir «SupremacyChat»): cada una lleva su propia conversación
y sus IAs responden a la vez sin mezclarse. Las anteriores están en 🕘 Historial.

**Tus chats de claude.ai:** pide la exportación en claude.ai → Ajustes → Privacidad → Exportar datos y, cuando
llegue el ZIP, súbelo en 🕘 Historial → «⬇ Importar de claude.ai». Quedan organizados por proyecto (filtro 📁) y
puedes seguirlos aquí con Claude y Gemini.

| Qué | Dónde |
|---|---|
| Archivos que crean las IAs y adjuntos | `~/proyectos/chat-ias-trabajo` (cámbialo con `CHAT_IAS_TRABAJO`) |
| Ajustes (modelos y permisos) | `config.json`, junto al programa |
| Registro del servidor | `~/.local/state/chat-ias/servidor.log` |

## Antes de usarlo

- **Cada mensaje gasta tokens** de tus cuentas: cada IA arranca de cero, recibe hasta 15 000 caracteres de
  conversación y carga todo lo que tengas configurado en Claude Code (plugins, MCP, skills, hooks). No hay tope.
  Para charlas largas, elige en ⚙️ modelos baratos (Haiku, Flash).
- **Las IAs editan sin preguntar** dentro de la carpeta de trabajo. «Ven toda mi carpeta de usuario» y
  «Sin restricciones» amplían eso a todo tu usuario: actívalos solo cuando haga falta.
- El chat solo escucha en `127.0.0.1` y únicamente acepta peticiones de su propia página (ver `CAMBIOS.md`).

## Pruebas

```sh
python3 -m unittest discover -s tests -v    # IAs y navegador falsos: no gasta tokens
```
