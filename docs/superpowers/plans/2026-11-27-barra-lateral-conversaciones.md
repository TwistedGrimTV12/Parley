# Barra lateral de conversaciones — Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Pantalla Angular `/app/chat` con la barra lateral de conversaciones (listar, buscar, filtrar por proyecto, abrir, renombrar, mover, exportar, borrar) sobre los endpoints que ya existen.

**Architecture:** `ApiService` (cliente HTTP con token) extraído de `DiagnosticoService`; `ConversacionesService` con signals; tres componentes standalone pequeños (`ChatComponent` > `BarraLateralComponent` > `FilaConversacionComponent`). Abrir una conversación guarda `sessionStorage["conv"]` y navega a `/`, donde el chat viejo la restaura. No se toca `servidor.py` ni el chat viejo.

**Tech Stack:** Angular 22 standalone + signals, Vitest + jsdom (`npm test` en `web/`), CSS global en `web/src/styles.css` con variables de `/tokens.css`.

**Spec:** `docs/superpowers/specs/2026-11-27-barra-lateral-conversaciones-design.md`

## Global Constraints

- Todo el trabajo va en la rama `feat/barra-conversaciones` (ya creada desde `main`). Comandos de `web/` se ejecutan con `cd web`.
- Sin `prompt()`, `confirm()` ni `alert()`; sin librería de estado; sin dependencias nuevas en `web/package.json`.
- Textos de interfaz solo en `web/src/app/i18n/es.ts` (`TEXTOS_ES`), en español con tildes. Estilos solo desde variables de `tokens.css`, nunca colores literales.
- Cabeceras de toda petición: `X-Chat-Token` leído de `<meta name="chat-token">`; POST con `Content-Type: application/json`; todas con `cache: 'no-store'`.
- Centinela del filtro de proyecto, idéntico al de `app.js`: `"\u0000sin"` = «Sin proyecto», `""` = todos; clave `sessionStorage["proyecto"]`. La conversación abierta va en `sessionStorage["conv"]`.
- `/app/` (instalador) sigue siendo la ruta `''`; la pantalla nueva es `/app/chat`. `web/dist` está versionado: tras cualquier cambio en `web/src`, `npm run build` y commitear `web/dist` (la CI lo exige en la cabeza de la PR).
- Un cambio de comportamiento del instalador no está permitido: `app.spec.ts` debe seguir pasando sin editarse.

## Review Focus

Entradas que el spec implica y ninguna tarea nombraba; cada una tiene su test en la tarea indicada.

- Título de conversación con HTML (`<img src=x onerror=...>`) se pinta como texto literal (Task 4).
- Búsqueda con caracteres de regex (`(`, `.*`) no falla ni coincide de más (Task 2).
- `sessionStorage` que lanza al leer/escribir (modo restringido) no rompe el servicio (Task 2).
- Doble clic en «Sí, borrar» envía un solo POST (Task 4).
- Error del servidor sin cuerpo JSON (500 con HTML) muestra `Error 500`, no una excepción de parseo (Task 1); `GET /conversaciones` sin campo `conversaciones` da lista vacía (Task 2).

## Contrato de accesibilidad (lo usa Gemini para los E2E; no cambiar sin avisar)

`{t}` = título de la conversación.

| Elemento | Rol / etiqueta |
|---|---|
| Barra | `<aside>` con `aria-label="Conversaciones"` |
| Buscador | `role=searchbox`, `aria-label="Buscar conversaciones"` |
| Filtro de proyecto | `<select>`, `aria-label="Filtrar por proyecto"`; opciones «Todos los proyectos», cada proyecto, «Sin proyecto» |
| Lista | `role=list` `aria-label="Lista de conversaciones"`; cada fila `role=listitem` |
| Abrir | botón `aria-label="Abrir «{t}»"` |
| Acciones | botones `Renombrar «{t}»`, `Mover «{t}»`, `Exportar «{t}»`, `Borrar «{t}»` |
| Renombrar | textbox `Nuevo nombre de «{t}»` (Enter guarda, Esc cancela) |
| Mover | select `Mover «{t}» a un proyecto` (opciones: proyectos, «Sin proyecto», «Nuevo proyecto…»); textbox `Nombre del proyecto nuevo` + botón `Crear proyecto` |
| Exportar | select `Formato de exportación de «{t}»` (opciones «Markdown (.md)», «JSON (.json)») |
| Borrar | texto «¿Borrar?» + botones `Sí, borrar «{t}»` y `No, conservar «{t}»` |
| Error de acción / de carga | `role=alert` (en la fila / en la barra); la barra añade botón `Reintentar` |
| Indicador | texto «Respondiendo…» en la fila |

---

### Task 1: `ApiService` y refactor de `DiagnosticoService`

**Files:**
- Create: `web/src/app/servicios/api.service.ts`, `web/src/app/servicios/api.service.spec.ts`
- Modify: `web/src/app/servicios/diagnostico.service.ts` (quitar `token()` y el `fetch`; usar `ApiService`)

**Interfaces:**
- Produces: `ApiService` (`providedIn: 'root'`) con `get<T>(url: string): Promise<T>` y `post<T>(url: string, cuerpo: unknown): Promise<T>`. Si `!resp.ok` lanzan `Error` con `body.error` del servidor, o `Error ${status}` si no hay JSON.

- [ ] **Step 1: Tests en `api.service.spec.ts`** con `vi.stubGlobal('fetch', ...)` y un `<meta name="chat-token" content="tok">` añadido a `document.head` en `beforeEach` (y quitado en `afterEach`):
  - `get` llama `fetch(url, { headers: { 'X-Chat-Token': 'tok' }, cache: 'no-store' })` y devuelve el JSON.
  - `post` llama con `method: 'POST'`, `Content-Type: application/json`, `X-Chat-Token`, `cache: 'no-store'` y `body: JSON.stringify(cuerpo)`.
  - 409 con `{error: 'Hay una IA respondiendo…'}` → rechaza con `Error` cuyo `message` es ese texto.
  - 500 con cuerpo HTML (`json()` rechaza) → rechaza con message `Error 500`.
  - Sin `<meta>` → manda `X-Chat-Token: ''` (no revienta).
- [ ] **Step 2: Verificar que falla** — `cd web && npm test -- --watch=false` → FAIL (`ApiService` no existe).
- [ ] **Step 3: Implementar `ApiService`** moviendo aquí la lógica de `token()` y de errores que hoy está en `DiagnosticoService.obtener`.
- [ ] **Step 4: Refactor** `DiagnosticoService.obtener(refrescar = false)` para que haga `this.api.get<DiagnosticoRespuesta>(url)` con las mismas URLs (`/diagnostico`, `/diagnostico?refrescar=1`). Añadir `diagnostico.service.spec.ts` con dos tests: `obtener()` pide `/diagnostico` y `obtener(true)` pide `/diagnostico?refrescar=1` (con un `ApiService` falso).
- [ ] **Step 5: Verificar** — `cd web && npm test -- --watch=false` → todo PASS, incluidos los dos de `app.spec.ts` sin tocarlos.
- [ ] **Step 6: Commit** — `git add docs web/src && git commit -m "feat(web): ApiService común y DiagnosticoService sobre él"` (incluye spec y plan del repo, que están sin commitear).

### Task 2: `ConversacionesService` y `Navegador`

**Files:**
- Create: `web/src/app/servicios/navegador.ts`, `web/src/app/servicios/conversaciones.service.ts`, `web/src/app/servicios/conversaciones.service.spec.ts`

**Interfaces:**
- Consumes: `ApiService.get/post` (Task 1).
- Produces:
  - `navegador.ts`: `interface Navegador { ir(url: string): void; descargar(nombre: string, contenido: string, mime: string): void }` y `NAVEGADOR = new InjectionToken<Navegador>(...)` con `providedIn: 'root'` y factory real (`window.location.assign`; descarga con `Blob` + `<a download>` + `URL.revokeObjectURL` a los 2 s, igual que `app.js:1347-1355`).
  - `conversaciones.service.ts`: `SIN_PROYECTO = '\u0000sin'`; `interface Conversacion { id: string; titulo: string; actualizada: number; mensajes: number; respondiendo: boolean; proyecto: string }`; `type FormatoExport = 'md' | 'json'`; `ConversacionesService` con signals `lista`, `busqueda`, `proyectoFiltro`, `cargando`, `error` (`string | null`), computadas `visibles` y `proyectos` (únicos, orden `localeCompare(…, 'es')`) y métodos `cargar(): Promise<void>` (no lanza: pone `error`), `elegirFiltro(valor: string): void` (fija y persiste), `renombrar(id, titulo): Promise<void>`, `mover(id, proyecto): Promise<void>`, `exportar(id, formato: FormatoExport): Promise<void>`, `borrar(id): Promise<void>` (los cuatro lanzan el `Error` del servidor y no tocan `lista` si fallan), `abrir(id): void`.

- [ ] **Step 1: Tests** con `ApiService` falso (`get`/`post` espías) y `NAVEGADOR` falso:
  - `cargar` pide `GET /conversaciones`, llena `lista`, `cargando` pasa a `true` y vuelve a `false`; con rechazo pone `error` con el mensaje y `lista` queda como estaba; respuesta sin campo `conversaciones` → `lista` vacía.
  - `visibles`: filtra por `titulo` sin distinguir mayúsculas (igual que `app.js:1367`); `busqueda('(')` y `busqueda('.*')` no lanzan y devuelven solo títulos que contienen ese texto literal; filtro por proyecto; filtro `SIN_PROYECTO` deja solo las de `proyecto === ''`; filtro `''` deja todas.
  - Filtro guardado en `sessionStorage["proyecto"]` se lee al crear el servicio; tras `cargar`, si no es `''`, ni `SIN_PROYECTO`, ni un proyecto existente → `proyectoFiltro` vuelve a `''`. `elegirFiltro('X')` escribe `sessionStorage["proyecto"]`.
  - Con `sessionStorage.getItem`/`setItem` lanzando (espía con `throw`), crear el servicio, `cargar` y `elegirFiltro` no lanzan.
  - `renombrar('a', 'Nuevo')` hace `POST /renombrar-conversacion {id, titulo}` y actualiza el `titulo` con el devuelto por el servidor; `mover('a', 'P')` hace `POST /mover-conversacion {id, proyecto}` y usa el `proyecto` devuelto (p. ej. truncado a 80); `borrar('a')` hace `POST /borrar-conversacion {id}` y quita la fila; si el POST rechaza (409), `lista` no cambia y el `Error` se propaga.
  - `exportar('a', 'md')` hace `POST /exportar-conversacion {id, formato: 'md'}` y llama `navegador.descargar(nombre, contenido, 'text/markdown')`; con `'json'` el mime es `application/json`.
  - `abrir('a')` guarda `sessionStorage["conv"] = 'a'` y llama `navegador.ir('/')`.
- [ ] **Step 2: Verificar que falla** — `cd web && npm test -- --watch=false` → FAIL.
- [ ] **Step 3: Implementar** `navegador.ts` y `conversaciones.service.ts` con las firmas de arriba. Orden de la lista: el que devuelve el servidor (más reciente primero), no reordenar.
- [ ] **Step 4: Verificar** — `cd web && npm test -- --watch=false` → PASS.
- [ ] **Step 5: Commit** — `git add web/src && git commit -m "feat(web): ConversacionesService con signals y Navegador"`.

### Task 3: `DESIGN.md` (puerta antes de maquetar)

**Files:**
- Create: `DESIGN.md` (raíz del repo, junto a `PRODUCT.md`)

- [ ] **Step 1:** Invocar la skill `impeccable` para generar `DESIGN.md` a partir de `PRODUCT.md`, `tokens.css` y el instalador ya migrado; debe cubrir la barra lateral de conversaciones (anchura, fila, estados vacío/cargando/error, confirmación en línea, comportamiento en pantallas estrechas).
- [ ] **Step 2:** Mostrar `DESIGN.md` al usuario y **esperar su aprobación**. No empezar la Task 4 sin ella.
- [ ] **Step 3: Commit** — `git add DESIGN.md && git commit -m "docs: DESIGN.md de la barra de conversaciones"`.

### Task 4: `FilaConversacionComponent`

**Files:**
- Create: `web/src/app/chat/fila-conversacion.component.ts`, `web/src/app/chat/fila-conversacion.component.html`, `web/src/app/chat/fila-conversacion.component.spec.ts`
- Modify: `web/src/app/i18n/es.ts` (añadir bloque `conversaciones` con todos los textos y funciones `(t: string) => string` para las etiquetas del contrato de accesibilidad), `web/src/styles.css` (clases `.conv-*` según `DESIGN.md`)

**Interfaces:**
- Consumes: `ConversacionesService` (Task 2), contrato de accesibilidad de este documento.
- Produces: `FilaConversacionComponent`, selector `app-fila-conversacion`, inputs `conversacion = input.required<Conversacion>()` y `proyectos = input.required<string[]>()`. Modo interno en un `signal<'normal' | 'renombrando' | 'moviendo' | 'exportando' | 'confirmando'>`, `error` y `ocupado` en signals.

- [ ] **Step 1: Tests** con `ConversacionesService` falso (espías) y el contrato de accesibilidad como selectores (`querySelector('[aria-label="…"]')`):
  - Clic en «Abrir «t»» llama `abrir(id)`.
  - Renombrar: aparece el textbox con el título actual; Enter con «Nuevo» llama `renombrar(id, 'Nuevo')` y vuelve al modo normal; Esc cancela sin llamar; Enter con campo vacío llama `renombrar(id, '')`.
  - Mover: elegir un proyecto existente llama `mover(id, 'P')`; «Sin proyecto» llama `mover(id, '')`; «Nuevo proyecto…» muestra el textbox, «Crear proyecto» con «Nuevo» llama `mover(id, 'Nuevo')`, con el campo vacío no llama.
  - Exportar: elegir «JSON (.json)» llama `exportar(id, 'json')`.
  - Borrar: pulsar «Borrar «t»» muestra «¿Borrar?» y **no** llama `borrar`; «No, conservar» vuelve sin llamar; «Sí, borrar» llama `borrar(id)`.
  - Doble clic rápido en «Sí, borrar» → `borrar` se llama una sola vez (`ocupado`).
  - `borrar` rechaza con `Error('Hay una IA respondiendo en esa conversación…')` → aparece un `role=alert` dentro de la fila con ese texto, la fila sigue y vuelve a poder usarse. Igual para un fallo de `mover`/`renombrar`/`exportar`.
  - `respondiendo: true` muestra «Respondiendo…».
  - Título `<img src=x onerror=alert(1)>` se ve como texto literal y no existe ningún `img` dentro de la fila.
- [ ] **Step 2: Verificar que falla** — `cd web && npm test -- --watch=false` → FAIL.
- [ ] **Step 3: Implementar** el componente y los textos. El título y metadatos (proyecto, nº de mensajes, fecha relativa como en `app.js:1244-1252` en español) van con interpolación de Angular, nunca `innerHTML`. Estructura: `<li role="listitem">` con el botón «Abrir» y, al lado (no dentro), los botones de acción — sin botones anidados.
- [ ] **Step 4: Verificar** — `cd web && npm test -- --watch=false` → PASS.
- [ ] **Step 5: Commit** — `git add web/src && git commit -m "feat(web): fila de conversación con acciones en línea"`.

### Task 5: `BarraLateralComponent`

**Files:**
- Create: `web/src/app/chat/barra-lateral.component.ts`, `.html`, `.spec.ts` (misma carpeta `chat/`)
- Modify: `web/src/app/i18n/es.ts`, `web/src/styles.css`

**Interfaces:**
- Consumes: `ConversacionesService` (Task 2), `FilaConversacionComponent` (Task 4).
- Produces: `BarraLateralComponent`, selector `app-barra-lateral`, sin inputs; llama `servicio.cargar()` en `ngOnInit`.

- [ ] **Step 1: Tests** con servicio falso basado en signals reales:
  - Al iniciar llama `cargar()` una vez; con `cargando` muestra un estado accesible (`role=status`).
  - Pinta una `app-fila-conversacion` por cada elemento de `visibles()`.
  - Escribir en el buscador actualiza `busqueda`; cambiar el select llama `elegirFiltro(valor)`; el select muestra «Todos los proyectos», los proyectos y «Sin proyecto» solo si hay proyectos y alguna conversación sin proyecto (como `app.js:1271`).
  - Lista vacía y `lista()` vacía → «Aún no hay conversaciones guardadas. Se guardan solas desde tu próximo mensaje.»; `lista()` con datos pero `visibles()` vacío → «Ninguna coincide.»
  - `error()` con texto → `role=alert` con ese texto y botón «Reintentar» que vuelve a llamar `cargar()`.
- [ ] **Step 2: Verificar que falla** — `cd web && npm test -- --watch=false` → FAIL.
- [ ] **Step 3: Implementar** componente y textos; sin botón «Nuevo proyecto» en la cabecera (ver spec).
- [ ] **Step 4: Verificar** — `cd web && npm test -- --watch=false` → PASS.
- [ ] **Step 5: Commit** — `git add web/src && git commit -m "feat(web): barra lateral de conversaciones"`.

### Task 6: `ChatComponent`, ruta `/app/chat` y build

**Files:**
- Create: `web/src/app/chat/chat.component.ts`, `.html`, `.spec.ts`
- Modify: `web/src/app/app.routes.ts` (añadir `{ path: 'chat', component: ChatComponent }` antes de `'**'`), `web/src/app/i18n/es.ts`, `web/src/styles.css`, `web/dist/**` (recompilado)

**Interfaces:**
- Consumes: `BarraLateralComponent` (Task 5).
- Produces: ruta `/app/chat`; `ChatComponent` con cabecera (marca + enlace «Volver al chat» a `/`), `<app-barra-lateral>` a la izquierda y a la derecha un `<main>` con «Elige una conversación».

- [ ] **Step 1: Test** en `chat.component.spec.ts`: renderiza `aside[aria-label="Conversaciones"]` y un `main` con «Elige una conversación»; el enlace «Volver al chat» apunta a `/` (usar `ConversacionesService` falso para no hacer red). Spec nuevo `app.routes.spec.ts`: la ruta `chat` existe y `''` sigue siendo `InstaladorComponent`.
- [ ] **Step 2: Verificar que falla** — `cd web && npm test -- --watch=false` → FAIL.
- [ ] **Step 3: Implementar** componente, ruta y layout (rejilla barra + hueco; responsive según `DESIGN.md`).
- [ ] **Step 4: Verificar todo** — `cd web && npm test -- --watch=false && npm run build` → PASS y build sin errores ni avisos nuevos.
- [ ] **Step 5: Commit** — `git add web && git commit -m "feat(web): pantalla /app/chat y recompilar dist"`.

### Task 7: Verificación en el servidor real (sin cambios de código salvo fallos)

- [ ] **Step 1:** Python y CI local: `python3 -m unittest discover -s tests` → PASS (el backend no se tocó).
- [ ] **Step 2:** Levantar `servidor.py` con `CHAT_IAS_TRABAJO` en una carpeta temporal con 2-3 conversaciones de prueba (variable usada en `servidor.py:48`), abrir `http://127.0.0.1:<puerto>/app/chat` y comprobar a mano, con captura de pantalla: lista, buscar, filtrar, renombrar, mover (proyecto nuevo incluido), exportar md y json (la descarga funciona bajo la CSP de `/app/`), borrar con confirmación, 409 visible con una IA respondiendo, abrir → aterriza en `/` con la conversación cargada.
- [ ] **Step 3:** Regresión: `/` y `/app/` (instalador) cargan igual que antes; recargar `/app/chat` directamente (ruta profunda) funciona.
- [ ] **Step 4:** Si algo falla, corregir con un test que lo reproduzca antes de arreglarlo; commit por corrección. Resumir el resultado al usuario con lo verificado y lo no verificado.

## Reparto y dependencias

- **Claude:** Tasks 1-7. **Gemini:** `e2e/` (Playwright, `servidor.py` aislado con `CHAT_IAS_TRABAJO` temporal) y su job en `ci.yml`, aparte del job `web`. Gemini puede arrancar el andamiaje de `e2e/` ya; los tests de la barra dependen del contrato de accesibilidad de arriba y de que la Task 6 esté commiteada.
- **Fuera de este plan:** enlace desde el chat viejo hacia `/app/chat` (anti-objetivo: no tocar `index.html` ni `app.js`); por ahora se entra escribiendo la URL.

## Autorrevisión

- **Cobertura del spec:** objetivos (pantalla, 8 funciones, abrir → `/`, base reutilizable) → Tasks 1-6; Playwright/CI → Gemini; estados (cargando, vacío, sin resultados, error de carga, error por acción, respondiendo) → Tasks 4-5; anti-objetivos (instalador intacto, 409 visible, sin diálogos nativos) → tests de Task 4, `app.routes.spec.ts` y Task 7. Los dos ajustes de Gemini (sin botón de cabecera, centinela) están en el spec y en Tasks 2 y 5.
- **Consistencia de nombres:** `ApiService.get/post`, `ConversacionesService.{cargar, elegirFiltro, renombrar, mover, exportar, borrar, abrir}`, `NAVEGADOR`, `SIN_PROYECTO` y `Conversacion` se usan igual en todas las tareas.
- **Decisión que difiere del chat viejo:** `app.js` renueva la clave y reintenta ante un 403 si el servidor se reinició; `ApiService` no, y muestra el error del servidor («Falta la clave de esta sesión. Recarga la página del chat.») en la barra. Se acepta por simplicidad; si molesta, se añade después.
