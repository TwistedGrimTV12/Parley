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

### Ancho del chat y tipo de fuente — S
Controles persistentes para ensanchar la columna del chat y cambiar la fuente.
- `estilos.css` ya centraliza ambos valores en variables (`--ancho-col`, `--fuente`).
- Por decidir: dónde viven los controles y si se guardan por usuario o por conversación.

### Parpadeo al pasar el cursor por tablas — S
Al pasar el cursor sobre una celda de una tabla generada por una IA, la tabla parpadea. Se ha visto en Ubuntu con el gestor de ventanas BSPWM, así que depende del sistema.
- Sospechosos: el `:hover` de `.md tbody tr` y el `backdrop-filter` de la cabecera, que fuerzan repintados.
- Estado: mitigado, pendiente de comprobar en BSPWM. Ya está aplicado en `estilos.css`: `contain: paint` en `.md .tabla`, `will-change: transform` en el `header` y el `:hover` de las filas solo con puntero real (`@media (hover: hover) and (pointer: fine)`). El propio CSS lo marca como «sin verificar».
- Falta: abrir una tabla generada por una IA en BSPWM y pasar el cursor por las celdas. Si ya no parpadea, se da por hecho; si sigue, el siguiente paso es quitar el `backdrop-filter` de la cabecera (se pierde el desenfoque).

## Esfuerzo medio

### Skills fijas activables o desactivables — M
Poder dejar una skill activada para que se aplique en todos los prompts, y apagarla cuando se quiera.
- Hoy `skills_en()` en `servidor.py` solo detecta `/skill` dentro del último mensaje.
- Por decidir: si la lista de skills activas es global o por conversación, y cómo se inyecta junto al prompt.

### Selector de modelos y de quién responde — M
Mejorar visualmente el cambio de modelo de cada IA y la elección de qué IA responde. Hoy son `<select>` y botones simples.
- Por decidir: hacerlo directamente en Angular para no construirlo dos veces.

### Cambio de idioma — M
- Angular ya tiene una base en `web/src/app/i18n/es.ts`; la UI clásica tiene los textos en español dentro del código.
- Por decidir: si el cambio cubre solo Angular o también la UI clásica, y si afecta al idioma en que responden las IAs o solo a la interfaz.

## Funciones grandes

### Micrófono con selector de dispositivo — L
Dictar mensajes y elegir qué micrófono se usa.
- No hay soporte de audio hoy.
- La Web Speech API suele fallar en Linux con Chromium o Brave y no siempre respeta el dispositivo elegido. La opción más fiable es `navigator.mediaDevices.enumerateDevices()` + `getUserMedia` con `deviceId`, más transcripción local (por ejemplo `faster-whisper` o `whisper.cpp`).
- Por decidir: qué motor de transcripción usar y si se acepta esa dependencia.

### Combinar chats — L
Que una conversación pueda usar respuestas de otras conversaciones.
- Por decidir: cómo se elige qué traer (conversación entera, mensajes sueltos o un resumen) y cómo se limita el tamaño del contexto.

### Botón de traspaso de contexto a un chat nuevo — L
Un botón que prepare el contexto completo del chat para llevarlo a uno nuevo.
- Si el chat es de documentación, basta un resumen.
- Si es de desarrollo o diseño, el paquete debería incluir también los archivos trabajados, reunidos en una carpeta que se exporte al chat nuevo.
- Hoy `/exportar-conversacion` en `servidor.py` solo exporta la conversación actual en Markdown o JSON.
- Por decidir: cómo se registran los archivos que toca cada chat y cómo se controla el tamaño al importarlos.
