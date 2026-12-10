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
