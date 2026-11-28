# Barra lateral de conversaciones en Angular (primer trozo de la migración del chat)

Fecha: 2026-11-27 · Estado: **aprobado (2026-11-27)** · Marco: [ADR-001](../../adr/ADR-001-arquitectura.md)

## Intención y por qué

Empezar la migración gradual del chat (`index.html` + `app.js`, 1871 líneas) a Angular por el trozo más aislado: la gestión de conversaciones, que hoy vive en el modal `#panel-historial`. Con este trozo se deja montada la base que reutilizarán los siguientes (cliente HTTP común, servicios con signals, estructura de pantalla, E2E con Playwright) sin tocar todavía el streaming de `/ronda/eventos` ni el renderizado de mensajes.

El chat viejo sigue siendo el que funciona en `/`. Principio rector de `PRODUCT.md`: *migrar sin romper*.

## Objetivos

- Pantalla nueva en `/app/chat` con la barra lateral de conversaciones a la izquierda y, a la derecha, un hueco con el texto «Elige una conversación».
- La barra cubre lo que hace hoy el modal, salvo la importación: listar, buscar por título, filtrar por proyecto, abrir, renombrar, mover de proyecto, exportar (md/json) y borrar.
- Al pulsar una conversación se guarda su `id` en `sessionStorage["conv"]` y se navega a `/`, donde `app.js` ya la restaura con `/reanudar` (`app.js:1805-1807`). No se modifica el chat viejo.
- Base reutilizable: `ApiService` común, `ConversacionesService` con signals, componentes pequeños.
- Playwright instalado y enganchado a la CI (ver reparto).

## No objetivos

- No se migra el área de mensajes, la ronda, los modelos, las cuotas ni las skills.
- No se migra la importación desde claude.ai (`#hist-importar`, `/importar-claude-web`): el ADR la deja para el final. Sigue en `/`.
- No se toca `servidor.py`: los seis endpoints existen y bastan.
- No se retira el modal del chat viejo.

## Anti-objetivos (fallaría aunque «funcione»)

- Que `/app/` (instalador) deje de abrirse o que cambie el enlace de `index.html`.
- Que abrir una conversación desde la barra nueva no llegue a mostrarse en `/`.
- Que un error del servidor (p. ej. 409 al borrar con una IA respondiendo) falle en silencio.
- Que la barra use `prompt()`, `confirm()` o `alert()`: no son deterministas en E2E.

## Restricciones

- Angular standalone, sin librería de estado; estilos desde `tokens.css` (fuente única), textos desde `i18n/es.ts`.
- El token de sesión sale de `<meta name="chat-token">`, que `servidor.py` inyecta también en las subrutas bajo `/app/` (`__CHAT_TOKEN__`).
- `web/dist` se versiona y la CI exige que esté al día: cualquier cambio en `web/` implica recompilar.
- `DESIGN.md` no existe y el ADR lo exige antes de maquetar pantallas nuevas.
- Idioma de la interfaz: español.

## Enfoques considerados

- **A. Servicios con signals y componentes pequeños — elegida por el usuario.** `ApiService` + `ConversacionesService` + `ChatComponent` / `BarraLateralComponent` / `FilaConversacionComponent`. Más archivos al inicio; el área de mensajes se añade después sin tocar la barra.
- **B. Un solo componente grande.** Más rápido ahora, pero hay que partirlo y reescribir sus pruebas al migrar los mensajes. Descartada.
- **C. NgRx SignalStore.** Con una lista y seis endpoints sobra y añade una dependencia a `web/`. Descartada.

## Diseño

### Datos y endpoints (ya existen)

| Acción | Endpoint | Notas |
|---|---|---|
| Listar | `GET /conversaciones` | `{conversaciones: [{id, titulo, actualizada, mensajes, respondiendo, proyecto}]}`, la más reciente primero |
| Renombrar | `POST /renombrar-conversacion` `{id, titulo}` | Título vacío = vuelve al automático; devuelve `{ok, titulo}` |
| Mover | `POST /mover-conversacion` `{id, proyecto}` | Proyecto vacío = sin proyecto; máx. 80 caracteres |
| Exportar | `POST /exportar-conversacion` `{id, formato: "md"\|"json"}` | Devuelve `{nombre, contenido}`; la descarga se hace en el cliente |
| Borrar | `POST /borrar-conversacion` `{id}` | **409** si hay IA o ronda activa en esa conversación |

### Piezas (en `web/src/app/`)

- **`servicios/api.service.ts`** — extraído de `DiagnosticoService`: lee `X-Chat-Token`, hace `get` y `post` JSON (`Content-Type`, `cache: 'no-store'`) y convierte los errores en `Error` con el `body.error` del servidor. `DiagnosticoService` pasa a usarlo (refactor sin cambio de comportamiento).
- **`servicios/conversaciones.service.ts`** — signals: `lista`, `busqueda`, `proyectoFiltro`, `cargando`, `error`; computadas: `visibles` (aplica búsqueda y filtro) y `proyectos`. Métodos: `cargar`, `renombrar`, `mover`, `exportar`, `borrar`, `abrir(id)` (guarda `sessionStorage["conv"]` y navega a `/`). El filtro se comparte con el chat viejo mediante `sessionStorage["proyecto"]`, con el mismo centinela que `app.js` (`"\u0000sin"` = «Sin proyecto»; `""` = todos). Si el valor guardado no es el centinela ni un proyecto existente, se resetea a `""`.
- **`chat/chat.component.ts`** — pantalla de `/app/chat`: rejilla con la barra y el hueco de la derecha.
- **`chat/barra-lateral.component.ts`** — buscador, selector de proyecto, lista, estado vacío y error de carga con reintento. No hay botón «Nuevo proyecto» en la cabecera: los proyectos no existen vacíos en el servidor (nacen al asignar `proyecto` con `/mover-conversacion`), así que «Nuevo proyecto…» vive solo en la acción Mover de la fila.
- **`chat/fila-conversacion.component.ts`** — una fila con título, proyecto, nº de mensajes, fecha e indicador «respondiendo»; acciones en línea.
- **Ruta:** `/app/chat` en `app.routes.ts`; el instalador se queda en `/app/`.
- **Textos:** todo en `i18n/es.ts`.

### Comportamiento de la fila

- Clic en la fila → `abrir(id)`.
- Renombrar: la fila cambia a un campo de texto; Enter guarda, Esc cancela.
- Mover: selector con los proyectos existentes, «Sin proyecto» y «Nuevo proyecto…» (campo en línea, sin `prompt()`).
- Exportar: selector md/json; descarga un `Blob` con `nombre` y `contenido` de la respuesta.
- Borrar: botón → la fila pide confirmación visible («¿Borrar? Sí / No»). Si el servidor responde 409 u otro error, el mensaje aparece en esa fila.
- Accesibilidad: roles y `aria-label` en todos los controles, para que los E2E seleccionen por rol y no por clase CSS.

### Estados que hay que cubrir

Cargando, lista vacía, búsqueda sin resultados, error de carga (con reintento), error por acción (en su fila), conversación con IA respondiendo (se muestra el indicador; el borrado lo rechaza el servidor y se informa).

## Reparto (para no pisarse)

- **Claude:** `DESIGN.md` (con `/impeccable`, antes de maquetar), `ApiService`, refactor de `DiagnosticoService`, `ConversacionesService`, los tres componentes, la ruta y `es.ts`, recompilar `web/dist`.
- **Gemini:** suite Playwright en `e2e/` (con `servidor.py` aislado en una carpeta temporal) y su paso o job propio en `ci.yml`, separado del check de `web/`.

## Plan de pruebas

- Unitarias (Angular): `ConversacionesService` (filtro, búsqueda, errores), `ApiService` (token, error JSON).
- E2E (Playwright): listar, buscar, filtrar, renombrar, mover (incluido proyecto nuevo), exportar, borrar con confirmación, 409 visible, y abrir una conversación → aterriza en `/` con esa conversación cargada.
- Regresión: `/` y `/app/` siguen funcionando igual.

## Decisiones mías (aprobadas)

- Ruta `/app/chat` en vez de mover el instalador.
- Confirmaciones y campos en línea en lugar de diálogos nativos.
- Compartir `sessionStorage["proyecto"]` con el chat viejo.
- Trabajar en una rama nueva desde `main`, sin tocar las ramas viejas.

## Lo que queda para quien construya

Maquetación concreta (la fija `DESIGN.md`), nombres internos de métodos, y comportamiento responsive de la barra en pantallas estrechas.
