# Roadmap de Parley

Ideas de mejora pendientes. Ninguna está comprometida ni tiene fecha: es una lista para priorizar cuando toque. Cada punto indica el esfuerzo estimado y qué hay que decidir antes de empezar.

Esfuerzo: **S** = cambio pequeño, **M** = varias piezas, **L** = función grande con decisiones técnicas previas.

> Parley está migrando de la UI clásica (`index.html` + `app.js`) a Angular (`web/`). Antes de construir una función de interfaz conviene decidir si va solo en Angular o también en la clásica; ver [PRODUCT.md](PRODUCT.md).

## Salidas rápidas

### Aviso de uso de sesión y cuota semanal — S (hecho)
Avisa cuando la sesión actual (5 h) llega al 90 % y cuando el uso semanal pasa del 50 %. Cada aviso sale una vez por ventana de reinicio.
- Hecho en la UI clásica (`avisos-uso.js`, toast de 12 s) y en Angular (`web/src/app/servicios/avisos-uso.ts`, toast y notificación del navegador si la pestaña está oculta). Ambas comparten la clave `avisos_uso`, así que no se repiten aunque las dos estén abiertas.
- Decidido: umbrales fijos (90 % y 50 %), sin ajustes de usuario. El permiso de notificaciones se pide desde un botón del propio toast.
- Pendiente: la notificación del navegador solo existe en Angular. Si la pestaña clásica consume el aviso primero, Angular no lo notifica.

### Ancho del chat y tipo de fuente — S (hecho en la UI clásica)
Controles persistentes para ensanchar la columna del chat y cambiar la fuente.
- Hecho en la UI clásica (`apariencia.js`): controles en Ajustes, guardados en `localStorage` con `data-ancho` y `data-fuente`, sobre las variables `--ancho-col` y `--fuente` de `estilos.css`.
- Pendiente: llevarlo a Angular si la migración sigue adelante.

### Parpadeo al pasar el cursor por tablas — S
Al pasar el cursor sobre una celda de una tabla generada por una IA, la tabla parpadea. Se ha visto en Ubuntu con el gestor de ventanas BSPWM, así que depende del sistema.
- Sospechosos: el `:hover` de `.md tbody tr` y el `backdrop-filter` de la cabecera, que fuerzan repintados.
- Estado: mitigado, pendiente de comprobar en BSPWM. Ya está aplicado en `estilos.css`: `contain: paint` en `.md .tabla`, `will-change: transform` en el `header` y el `:hover` de las filas solo con puntero real (`@media (hover: hover) and (pointer: fine)`). El propio CSS lo marca como «sin verificar».
- Falta: abrir una tabla generada por una IA en BSPWM y pasar el cursor por las celdas. Si ya no parpadea, se da por hecho; si sigue, el siguiente paso es quitar el `backdrop-filter` de la cabecera (se pierde el desenfoque).

## Esfuerzo medio

### Skills fijas activables o desactivables — M (hecho en la UI clásica)
Poder dejar una skill activada para que se aplique en todos los prompts, y apagarla cuando se quiera.
- Hecho en la UI clásica (`skills-fijas.js`, `skills-carpetas.js`), con soporte global y por conversación y arreglos de carreras en los PR #29 y #31.
- Pendiente: llevarlo a Angular si la migración sigue adelante.

### Selector de modelos y de quién responde — M (hecho en la UI clásica)
Mejorar visualmente el cambio de modelo de cada IA y la elección de qué IA responde.
- Hecho en la UI clásica: chips y pastilla de «quién responde» (`quien-chips.js`) y selectores rápidos de modelo por IA (`.modelo-rapido` en `index.html` y `app.js`, rediseño PR #27).
- Pendiente: llevarlo a Angular si la migración sigue adelante.

### Cambio de idioma — M (hecho en la UI clásica)
- Hecho en la UI clásica: interfaz en español/inglés (`i18n.js`) e idioma de respuesta de las IAs configurable en Ajustes (`idioma_ias` en `servidor.py`: por defecto en el idioma en que les escribes, o English). Angular tiene su base en `web/src/app/i18n/es.ts`.
- Hecho: el panel de documentos (`panel-documentos.js`) ya está traducido (PR #35 y #38).
- Pendiente: traducir los textos del menú `/` (fijos en español en `app.js`) y completar el idioma en Angular si la migración sigue adelante.

## Funciones grandes

### Micrófono con selector de dispositivo — L (parcial en la UI clásica)
Dictar mensajes y elegir qué micrófono se usa.
- Hecho en la UI clásica (`microfono.js`): selector de dispositivo con `enumerateDevices()` + `getUserMedia` para validar permiso/dispositivo y dictado con Web Speech API.
- Pendiente: la Web Speech API suele fallar en Linux con Chromium o Brave y no siempre respeta el dispositivo elegido. Para captura dedicada por dispositivo haría falta transcripción local (por ejemplo `faster-whisper` o `whisper.cpp`).
- Por decidir: qué motor de transcripción usar y si se acepta esa dependencia.

### Combinar chats — L (hecho en la UI clásica)
Que una conversación pueda usar respuestas de otras conversaciones.
- Hecho en la UI clásica: selección múltiple en el historial y botón `#hist-combinar` (`app.js`, `index.html`), que crea una conversación nueva conservando las fuentes.
- Pendiente: elegir mensajes sueltos o un resumen en vez de la conversación entera, limitar el tamaño del contexto y llevarlo a Angular si sigue la migración.

### Botón de traspaso de contexto a un chat nuevo — L (parcial en la UI clásica)
Un botón que prepare el contexto completo del chat para llevarlo a uno nuevo.
- Hecho en la UI clásica: el botón `↪` (`.hist-llevar` en `app.js`) abre un chat nuevo con la transcripción adjunta (`contexto_*.md`) y la IA elegida.
- Pendiente: si el chat es de desarrollo o diseño, incluir también los archivos trabajados en una carpeta exportable y controlar el tamaño al importarlos.
- Por decidir: cómo se registran los archivos que toca cada chat y qué límite de tamaño aplicar.

## Funciones inspiradas en DevAgents

Inventario hecho el 2026-12-10 sobre DevAgents (commit `28fb9fa`, Apache-2.0, atribución en `NOTICE`). Se reescriben desde cero en Python y JS; no se copia código. Lo que solo existe en Windows nativo (WebView2, AppContainer, Job Object, DPAPI, Authenticode) no es portable y queda fuera.

Estado: **hecho**, **parcial** (Parley ya tiene una parte) o **pendiente**.

### Paquetes en orden
1. **Control de gasto y turnos — hecho.** Cupo de llamadas de pago, `/costo`, `/contexto`, `/tareas`, `/doctor`, Detener en menos de 2 s y aviso de silencio a los 15 s (`control_gasto.py`, `docs/control-gasto.md`).
2. **Mejor de N — hecho.** N IAs resuelven la misma tarea, cada una en su propia copia (worktree de Git o copia temporal), y el usuario compara y elige cuál aplicar. Trae su propio aislamiento y no depende del punto 3.
3. **Espacios Git y entrega — hecho.** Cada conversación puede trabajar en su rama (`/rama`), en un worktree aparte; commit, push y PR solo tras aprobación desde el panel. Ver `docs/espacios-git.md`.
4. **Orquestado con auditoría cruzada — parcial.** En la UI clásica aparecen «Orquestado» y «Orquestado con auditoría». La primera IA entrega un plan validado con una tarea por constructor. Parley conserva el orden del equipo y omite las tareas que dependen de otra fallida. Los departamentos disponibles son Programación, Auditoría, Testing, Documentación y Corrección.
   - La opción con auditoría necesita al menos tres IAs. La última debe ser Claude o Codex, en modo de solo lectura y distinta de los constructores. El servidor acepta PASS o FAIL con motivo y de una a ocho citas cuyo archivo, número de línea y texto comprueba en el directorio de trabajo de ese turno. La verificación de citas admite archivos UTF-8 de hasta 2 MiB.
   - «Grafo de la ronda» abre los turnos y, cuando hay un plan, la vista de dependencias. Ambas consumen `GET /ronda/grafo?conv=…`. El grafo corresponde a la ronda más reciente en memoria.
   - **Colmena — implementada y probada con CLIs simuladas; falta probarla con las reales.** Modos «Colmena» y «Colmena con auditoría» en el selector. La primera IA planifica, de 2 a 3 constructores trabajan a la vez por oleadas (`grupo` en cada nodo de `/ronda/grafo`) y la última IA opcional audita. Tope real de 3 hilos en todo el servidor (`hilos_colmena`); más de 3 se rechaza con `colmena_demasiados_constructores`. Cada turno paralelo tiene su propia clave (`id#subtarea`), así que ⏹ corta todos. Cubierta con pruebas (`tests/test_colmena.py`, barrera que solo se cruza si corren a la vez). Probada también en navegador con tres CLIs simuladas distintas (`e2e/colmena-clis.spec.ts`: dos constructores que solo avanzan si el otro está vivo) y con el grafo de 3 constructores, dependencias y auditor a 1440, 390 y 320 px (en móvil los orígenes se apilan sobre la flecha). **Sin probar:** las CLIs reales de Claude, Gemini y Codex (para no gastar cupo) y «Colmena con auditoría» con CLIs (hacen falta 4 IAs; solo está cubierta con `correr_turno` simulado). Limitaciones: no hay texto en vivo (el chat recibe cada constructor completo al terminar), y que dos tareas no pisen los mismos archivos depende del plan del planificador; el servidor no lo comprueba.
   - Delegación a subagentes: implementada y probada con IAs simuladas. Además de la pauta a Claude Code (`pauta_subagentes_claude`), el modo «Delegar» (`modo: "delegado"`) hace que la primera IA reparta tareas en un plan JSON, que 1-3 ayudantes las ejecuten con el motor de Colmena (a la vez, con tope de hilos, ⏹ y grafo) y que el coordinador hable otra vez como `integrador` (solo lectura), informado de qué tarea falló o no corrió. Sin probar todavía con CLIs reales ni en navegador.
5. **Modo Estudiante — L, pendiente.** Ruta de estudio desde una carpeta, lecciones con fragmentos de las fuentes, examen de nivel, prácticas, laboratorio, repaso espaciado y tutor ligado a la lección.
6. **Navegador del agente y Parley como servidor MCP — L, pendiente.** Herramientas de navegador con aprobación por sitio; Parley expuesto por MCP a IDEs externas.

### Resto del inventario
| Función | Estado | Esfuerzo |
|---|---|---|
| Revertir por tramos (hunks), no solo por documento o ronda | parcial | M |
| Menú `/` completo y paleta de comandos | parcial | S |
| CLI de órdenes (`order`, `chat`, `models`, `health`…) | parcial | M |
| Reintento con cambio de modelo y router con sonda de salud | parcial | M |
| Búsqueda web (DuckDuckGo; Tavily o Brave con clave) | pendiente | M |
| Búsqueda de texto en el proyecto | pendiente | M |
| Memoria entre sesiones y mapa del repositorio | pendiente | L |
| Varias cuentas por CLI con rotación al agotar cuota | parcial | L |
| Montar carpetas de otros proyectos (agentes, skills, MCP) y reglas por proyecto | parcial | S |
| Detectar si cada CLI va por suscripción o por API | parcial | S |
| Política de comandos y aprobación por comando durante el turno | pendiente | M |
| Raíz de trabajo por proyecto (estrechar la carpeta) | parcial | S |
| Sandbox en Windows (en Linux ya hay bubblewrap) | parcial | M |
| Claves guardadas cifradas | parcial | M |
| Registro de auditoría verificable (recibo con hash encadenado) | pendiente | M |
| Modos de gasto gratis/pagado/híbrido, coste por modelo y tope por orden | parcial | S |
| Acceso remoto desde el móvil (token, Origin/Host, túnel) | pendiente | L |
| Webhooks firmados con HMAC y notificaciones de escritorio | parcial | M |
| Layout de ventanas guardado | parcial | S |
| Editor de código con diff | pendiente | L |
| Terminal integrada | pendiente | L |
| Búsqueda en el árbol de archivos | parcial | M |
| LSP (diagnósticos y navegación) | pendiente | L |
| Monitor de actividad en vivo | parcial | M |
| Archivar chats sin borrarlos | parcial | S |
| Más proveedores por API (NVIDIA, Groq, Cohere…), Ollama y OpenCode | parcial | M/S |

Ya los tenía Parley: consumir MCP externos, consentimiento para terceros, acceso local con clave, tema/fuente/idioma, adjuntos, panel de documentos con versiones, Claude Code/Gemini/Codex, selección de modelo y esfuerzo, actualizador e instalador.
