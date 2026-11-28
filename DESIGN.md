---
name: Parley
description: Chat local entre varias IAs; interfaz cálida y sobria de herramienta de trabajo, en grafito marrón y verde musgo.
colors:
  fondo-grafito: "#1a1712"
  superficie-tostada: "#221e18"
  superficie-elevada: "#2b261f"
  superficie-hover: "#363026"
  texto-marfil: "#efe9de"
  texto-fuerte: "#fffaf0"
  texto-suave: "#a89f90"
  acento-musgo: "#587534"
  acento-musgo-hover: "#4a6429"
  acento-linea: "#8fae58"
  enlace-salvia: "#b3cf84"
  error-coral: "#f87171"
  error-texto: "#fca5a5"
  ok-menta: "#3ddc97"
typography:
  title:
    fontFamily: "Inter, system-ui, -apple-system, Segoe UI, Roboto, sans-serif"
    fontSize: "14.5px"
    fontWeight: 650
    lineHeight: 1.3
    letterSpacing: "-0.01em"
  body:
    fontFamily: "Inter, system-ui, -apple-system, Segoe UI, Roboto, sans-serif"
    fontSize: "13.5px"
    fontWeight: 400
    lineHeight: 1.5
  label:
    fontFamily: "Inter, system-ui, -apple-system, Segoe UI, Roboto, sans-serif"
    fontSize: "12px"
    fontWeight: 600
    lineHeight: 1.3
rounded:
  xs: "7px"
  sm: "10px"
  md: "14px"
  lg: "18px"
spacing:
  xs: "4px"
  sm: "8px"
  md: "12px"
  lg: "20px"
components:
  conv-fila:
    backgroundColor: "transparent"
    textColor: "{colors.texto-marfil}"
    rounded: "{rounded.sm}"
    padding: "10px 12px"
  conv-fila-hover:
    backgroundColor: "{colors.superficie-hover}"
  conv-boton-accion:
    backgroundColor: "transparent"
    textColor: "{colors.texto-suave}"
    rounded: "{rounded.xs}"
    size: "28px"
  conv-borrar-confirmar:
    backgroundColor: "{colors.error-coral}"
    textColor: "{colors.fondo-grafito}"
    rounded: "{rounded.xs}"
    padding: "5px 10px"
  boton-primario:
    backgroundColor: "{colors.acento-musgo}"
    textColor: "#ffffff"
    rounded: "{rounded.sm}"
    padding: "9px 16px"
---

# Design System: Parley

> Los valores del frontmatter son una foto del tema oscuro (el de por defecto) para dar contexto a quien lea este archivo. La fuente normativa es `tokens.css`, que además define el tema claro. En código no se escribe ningún color, radio ni sombra literal: solo `var(--…)`.

## Overview

**Creative North Star: "La mesa de trabajo"**

Parley es una herramienta de uso diario, no una página que convenza a nadie. La interfaz se parece a una mesa de madera oscura bajo una lámpara cálida: superficies marrón-grafito que se separan por tono y por un borde fino, nunca por sombras dramáticas; texto marfil de alto contraste; y un único acento verde musgo que no pertenece a ninguna IA, para que Claude, Gemini y los demás conserven el color de su marca sin competir con la interfaz.

El modo es **Operate**: lo que importa es escanear rápido, no perderse y que cada control sea el que el usuario espera. La barra de conversaciones es una lista densa pero respirable. La personalidad vive en los detalles (el borde cálido, el radio generoso, la voz cercana en español), no en adornos.

**Key Characteristics:**
- Superficies planas por tonos; la sombra solo aparece en elementos que flotan (menús, paneles).
- Un solo acento, usado con poca frecuencia: foco, botón primario, indicador de actividad.
- Radios medianos (7–18px) y bordes de 1px translúcidos; nada puntiagudo ni totalmente redondo salvo píldoras.
- Español llano, sin jerga; los errores dicen qué hacer a continuación.
- Teclado completo y `prefers-reduced-motion` respetado.

## Colors

Paleta cálida y contenida: grafito marrón como suelo, marfil como texto, musgo como única voz propia. Los colores de las IAs (`--claude`, `--gemini`, `--deepseek`) son de ellas, no de la interfaz.

### Primary
- **Verde musgo** (`--acento`, hover `--acento-hover`, línea de foco `--acento-linea`): botón primario, anillo de foco, indicador «Respondiendo…». Nunca como fondo de áreas grandes.

### Secondary
- **Salvia** (`--enlace`, `--enlace-hover`): enlaces y etiquetas de sección pequeñas.

### Neutral
- **Grafito** (`--fondo`): fondo de la pantalla.
- **Tostado** (`--superficie`) y **Tostado elevado** (`--superficie-2`): barra lateral, tarjetas, campos y botones secundarios.
- **Tostado de hover** (`--superficie-hover`): fila bajo el cursor o con foco dentro.
- **Marfil** (`--texto`, `--texto-fuerte`) y **Arena apagada** (`--suave`, `--muy-suave`): título de la fila frente a sus metadatos.
- **Borde cálido** (`--borde`, `--borde-suave`, `--borde-foco`): separadores y contornos de campos.

### Semantic
- **Error** (`--error`, `--error-suave`, `--error-borde`, `--error-texto`): errores de acción dentro de la fila, error de carga de la barra, botón «Sí, borrar».
- **Aviso** (`--pregunta-*`): solo si hace falta un aviso no bloqueante.
- **Correcto** (`--ok-*`): confirmaciones de éxito (descarga lista), si se muestran.

### Named Rules
**The One Voice Rule.** El musgo aparece en pocos puntos por pantalla. Si una barra lateral entera lo lleva como fondo, está mal.
**The Brand Colors Are Theirs Rule.** Ningún elemento de la interfaz usa el color de una IA salvo para identificarla.

## Typography

**Fuente:** Inter (con `system-ui` de respaldo) vía `--fuente`. **Mono:** `--fuente-mono`, solo para comandos o rutas.

**Character:** neutra y legible; el peso 600–650 marca jerarquía, no el tamaño.

### Hierarchy
- **Title** (650, 14.5px, 1.3): título de conversación en la fila y encabezados de bloque.
- **Body** (400, 13.5px, 1.5): textos de estado, descripciones, mensajes de error.
- **Label** (600, 12px): botones pequeños, píldoras, «Respondiendo…».
- **Meta** (400, 12px, color `--suave`): proyecto, nº de mensajes y fecha relativa en la fila.
- **Kicker** (600, 11.5px, mayúsculas, `letter-spacing: 0.04em`, `--enlace`): etiqueta de sección en cabeceras.

### Named Rules
**The Meta Is Quiet Rule.** El título nunca compite con sus metadatos: título en `--texto-fuerte`, metadatos en `--suave`, una sola línea cada uno, con elipsis.

## Layout

Pantalla `/app/chat`: cabecera fija arriba (marca, selector de tema, enlace «Volver al chat») y debajo una rejilla de dos columnas a pantalla completa.

- **Barra lateral:** columna izquierda de `clamp(260px, 26vw, 340px)`, altura completa bajo la cabecera, con su propio scroll; la cabecera de la barra (buscador y filtro de proyecto) queda fija arriba y solo se desplaza la lista.
- **Área derecha:** ocupa el resto. Por ahora muestra un mensaje centrado «Elige una conversación» en `--suave`; será el área de mensajes cuando se migre.
- **Ritmo:** pasos de 4 / 8 / 12 / 20px. Relleno de la barra 12px; separación entre filas 2px; la fila lleva 10px 12px.
- **Pantallas estrechas (< 900px):** la barra pasa a ocupar todo el ancho y el área derecha se oculta mientras no tenga contenido; abrir una conversación ya navega a `/`, así que no hace falta cajón ni segunda pantalla. Cuando exista el área de mensajes, en estrecho se mostrará una sola de las dos a la vez, con botón para volver a la lista.
- **Táctil (`hover: none`) y estrecho:** los botones de acción de cada fila se ven siempre, sin depender del hover. Objetivos táctiles de al menos 36px.
- **Densidad:** media. Entran unas 9–11 filas en una pantalla de 800px de alto sin que parezca una tabla.

## Elevation & Depth

Sistema **plano por tonos**. La jerarquía se consigue con el salto entre `--fondo` → `--superficie` → `--superficie-2` → `--superficie-hover` y con bordes de 1px. La barra lateral no lleva sombra: se separa del área derecha con un borde `--borde` a su derecha.

### Shadow Vocabulary
- **Mensaje / tarjeta** (`--sombra-msg`): tarjetas del instalador; no se usa en filas.
- **Popover** (`--sombra-popover`): solo si algún menú flota sobre la lista.

### Named Rules
**The Flat-At-Rest Rule.** Una fila de conversación no tiene sombra en reposo ni en hover; el hover cambia el tono de fondo.

## Shapes

Lenguaje de formas suave pero técnico: radios `--radio-xs` (7px) para controles pequeños (botones de acción, campos), `--radio-sm` (10px) para filas y botones, `--radio-md` (14px) para tarjetas, `--radio-lg` (18px) para bloques grandes. Píldoras (999px) solo para etiquetas de estado y el selector de tema. Bordes de 1px translúcidos siempre; nunca bordes gruesos ni de color como acento lateral.

## Components

### Buscador y filtro de proyecto
- **Buscador:** campo de texto de ancho completo, fondo `--superficie-2`, borde `--borde`, radio `--radio-sm`, relleno 8px 12px. Sin botón de lupa: el marcador de posición dice «Buscar conversaciones».
- **Filtro:** `<select>` del mismo estilo bajo el buscador; opciones «Todos los proyectos», cada proyecto y «Sin proyecto».
- **Foco:** anillo global `:focus-visible` de 2px `--acento-linea`, separación 2px. No se elimina el contorno.

### Fila de conversación
- **Reposo:** sin fondo ni borde. Línea 1: título (Title) en una sola línea con elipsis. Línea 2: Meta con «proyecto · N mensajes · hace 3 h».
- **Hover o foco dentro:** fondo `--superficie-hover`; aparecen los cuatro botones de acción a la derecha.
- **Estructura:** el botón «Abrir» ocupa toda la fila; los botones de acción son hermanos, nunca anidados.
- **Botones de acción:** cuadrados de 28px (36px en táctil), icono de 16px con trazo, color `--suave`; al hover `--texto-fuerte` sobre `--superficie-2`. Cada uno con su `aria-label`.
- **«Respondiendo…»:** píldora pequeña junto a la meta, texto `--enlace` sobre `--acento-suave`, punto de 6px en `--acento-linea` que pulsa lentamente; con `prefers-reduced-motion` el punto queda quieto.

### Formularios en línea (renombrar, mover, exportar)
- **Principio:** la fila cambia de modo en el sitio; no hay diálogos ni ventanas emergentes.
- **Renombrar:** el título se convierte en un campo con el texto seleccionado; Enter guarda, Esc cancela.
- **Mover:** debajo del título aparece un `<select>` (primera opción «Mover a…», luego proyectos, «Sin proyecto», «Nuevo proyecto…»). Con «Nuevo proyecto…» surge un campo «Nombre del proyecto nuevo» y el botón «Crear proyecto» (secundario).
- **Exportar:** un `<select>` con «Elige formato…», «Markdown (.md)», «JSON (.json)»; al elegir, descarga y vuelve al modo normal.
- **Cancelar:** Esc en cualquier modo vuelve a la fila normal sin cambios.

### Confirmación de borrado en línea
La fila entera se sustituye por: «¿Borrar?» (Title), el título de la conversación atenuado en Meta (nunca tachado) y dos botones. **«No, conservar»** recibe el foco por defecto y es el botón secundario; **«Sí, borrar»** usa `--error-suave` de fondo, `--error-borde` y texto `--error-texto` (como los avisos de error), porque ningún token de texto da buen contraste sobre `--error` en los dos temas. Mientras se envía, ambos se desactivan para no duplicar la petición.

### Error de acción (en la fila)
Franja bajo la fila con `role="alert"`, fondo `--error-suave`, borde `--error-borde`, texto `--error-texto`, radio `--radio-xs`, 12px 8px. Dice lo que pasó y qué hacer («Hay una IA respondiendo en esa conversación. Espera a que termine e inténtalo de nuevo.»). No tapa el título ni desaparece sola; se cierra al volver a intentar o cancelar.

### Estados de la barra
- **Cargando:** `role="status"` con «Cargando conversaciones…» en `--suave` y tres filas esqueleto de `--superficie-2` (sin animación bajo `prefers-reduced-motion`).
- **Vacío:** texto centrado en `--suave`: «Aún no hay conversaciones guardadas. Se guardan solas desde tu próximo mensaje.»
- **Sin coincidencias:** «Ninguna coincide.» en `--suave`, sin icono.
- **Error de carga:** bloque `role="alert"` con el estilo de error y un botón secundario «Reintentar».

### Cabecera de la pantalla
Igual que la del instalador: marca «⚡ Parley», selector de tema y enlace-botón secundario «Volver al chat», fondo `--cabecera-fondo` con desenfoque y borde inferior `--borde`.

## Do's and Don'ts

### Do:
- **Do** usar solo variables de `tokens.css` para color, radio, sombra y fuente; si falta un valor, se propone el token, no se escribe un literal.
- **Do** mostrar siempre en la propia fila el resultado de una acción (éxito o error) y dejar la fila reutilizable.
- **Do** dar foco inicial al botón seguro («No, conservar») en la confirmación de borrado.
- **Do** mantener los textos en `i18n/es.ts`, en español llano y con tildes.
- **Do** respetar `prefers-reduced-motion`: sin pulso ni esqueleto animado.

### Don't:
- **Don't** usar `prompt()`, `confirm()` ni `alert()`.
- **Don't** poner botones dentro de botones; la acción de abrir y las acciones de la fila son hermanas.
- **Don't** pintar con el color de una IA nada que no sea esa IA.
- **Don't** dar sombra ni borde de color a la fila; ni franjas laterales de acento.
- **Don't** esconder los botones de acción solo con hover donde no hay hover (táctil y pantallas estrechas).
