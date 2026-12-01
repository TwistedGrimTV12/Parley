# Revisión del orquestador — primera pasada

Fecha: 2026-11-28. Revisor: Codex. Rama `feat/codex-main`, base `a9a1eb5` más los cambios locales existentes. No se encontró una revisión integral anterior ni evidencia en el repositorio de que los agentes de Claude la hubieran terminado. Esta revisión es parcial; no sustituye la auditoría de seguridad histórica.

## Selector: correcciones de esta pasada

- **Equipo individual:** `ejecutar_ronda` pasaba `None` con una sola IA y `armar_prompt` descartaba equipos individuales. Ahora también se transmite y nombra la selección de una IA, indicando quiénes no intervienen.
- **Orden:** el prompt reconstruía el equipo en orden canónico. Ahora conserva el orden de intervención y elimina duplicados.
- **Conversar:** con una sola IA el botón ampliaba silenciosamente a todas. Ahora pide elegir al menos dos sin iniciar otra ronda.
- **Teclado:** reconstruir los interruptores eliminaba el foco. Se restaura sobre la IA que estaba enfocada; Espacio permite quitarla y volver a activarla.
- **Persistencia:** se eliminan participantes repetidos de los datos guardados. Se conserva el tratamiento existente de IAs opcionales no disponibles.
- **Pantalla estrecha:** a 390 px, el estado y el uso de la cabecera ensanchaban el documento. Ahora se distribuyen en varias líneas. La barra de modelos mantiene su desplazamiento horizontal propio.

Las regresiones de contexto, orden, foco, duplicados y conversación individual se reprodujeron con pruebas que fallaron antes de la corrección. Se inspeccionaron capturas de Chromium a 1440 × 1000 y 390 × 844, sin GPU. No se usaron cuentas de IA ni se gastaron tokens para estas comprobaciones.

## Hallazgos de la primera pasada

Estado inicial; la continuación al final documenta la corrección de los tres P1.

### P1 — «Que conversen» cambia el modo mostrado

En `app.js`, el manejador de `#debatir` conserva Consejo, pero convierte Ejecutar y revisar en Libre mediante `modoDebate`. El resumen puede anunciar revisores mientras la petición solicita una ronda libre, cuyos turnos no reciben roles de solo lectura. La corrección de selección de esta pasada no cambia ese comportamiento anterior.

Siguiente paso: prueba de la petición enviada desde el botón con Ejecutar y revisar seleccionado y conservación del modo elegido. Verificar después los roles y flags recibidos por cada CLI.

### P1 — Los reintentos fuerzan modo libre

`Manejador._iniciar_ronda` reemplaza `modo` por `libre` cuando `reintentar` es verdadero. Un error de un consejero o revisor puede repetirse sin su restricción de rol. Comprobado por lectura del flujo; falta reproducir el caso completo con una CLI falsa antes de corregirlo.

Siguiente paso: conservar el rol original del turno fallido, incluidas rondas con varios participantes; no basta con aplicar de nuevo los roles a una lista de una sola IA.

### P1 — Revisores sin ejecutor si empieza una IA de solo texto

`roles_de_modo('revisar', ['deepseek', 'claude'])` devuelve consejero y revisor; `ejecutar_ronda` comienza con `hubo_cambios=True` y lo actualiza solo tras un ejecutor. Por tanto, puede revisar sin que nadie haya ejecutado. El resumen muestra esos roles, pero no explica que falta un ejecutor.

Siguiente paso: impedir iniciar ese modo con una IA de solo texto en primer lugar y explicar cómo elegir una IA con herramientas. Conservar el orden explícito del usuario.

### P2 — Coherencia de disponibilidad y validación

`iasActivas()` y el selector siempre consideran disponibles Claude y Gemini, aunque `/estado` informe lo contrario. Las IAs opcionales sí dependen del estado. Además, `_iniciar_ronda` valida nombres y longitud, pero admite nombres repetidos en la API. El saneamiento de localStorage de esta pasada protege el selector, no esa entrada HTTP.

Siguiente paso: probar cambios de disponibilidad durante la sesión y rechazo de rondas duplicadas; distinguir instalación de autenticación antes de cambiar el concepto de disponibilidad.

### P2 — Resumen individual y accesibilidad restante

Con una sola IA, `resumen()` siempre dice «Responde solo…», incluso en Consejo; no comunica la restricción de edición. Los interruptores miden 32 px de alto en móvil, mientras otros controles suben a 40 px. No constituye por sí solo una infracción del mínimo AA de 24 px, pero conviene unificar la facilidad de pulsación. Falta comprobar lector de pantalla, zoom de texto y dispositivos táctiles reales.

## Seguridad y estructura revisadas

Por inspección del código: los roles de solo lectura tienen prioridad sobre «sin permisos» en las tres CLI: Claude usa `plan` y bloquea Edit/Write/NotebookEdit/Bash; Gemini usa `--mode plan`; Codex usa `--sandbox read-only`. Esto comprueba la construcción de argumentos, no una prueba adversarial de las CLI ni de herramientas externas conectadas.

Se mantienen el backend Python estándar, la UI clásica y la migración gradual a Angular. Los caminos de documentos y las defensas HTTP existentes no se han rediseñado. Los resultados antiguos de `docs/seguridad/REPORT.md` corresponden a otro commit y no se consideran pruebas actuales.

## Diseño y detector

Las capturas muestran selección con color propio de cada IA, número de intervención y resumen separado de los controles. En pantalla estrecha los controles se distribuyen en filas y el botón Enviar sigue accesible. No se ha realizado todavía una inspección visual completa de conversaciones largas, errores, ajustes, panel de documentos ni ambas variantes de tema.

Se ejecutó una vez `impeccable detect --json app.js quien-chips.js estilos.css index.html`: salida 2, 96 observaciones automáticas; **no equivalen a 96 fallos confirmados**. Predominan radios, tamaños y colores no reconocidos en el documento de diseño. Los avisos sobre Inter y paleta crema contradicen la identidad ya acordada y no justifican cambiarla. Las advertencias de colores renderizados deben cotejarse también con `tokens.css`, que incluye el tema claro. El detector señala contraste hover 4,48:1: queda pendiente identificar el control y medirlo en la aplicación servida. No se ha certificado conformidad WCAG.

## Verificación de esta sesión

- Python específico: 12 pruebas de `test_equipo.py` aprobadas tras corregir los tres fallos reproducidos.
- Suite Python completa: `nice -n 10 python3 -m unittest discover -s tests`: **295 pruebas aprobadas en 52,540 s**. La primera ejecución se interrumpió con señal 143 sin resumen; solo se contabiliza la repetición terminada con salida 0. Hubo trazas de `ConnectionResetError` en hilos HTTP; no fue una ejecución sin avisos.
- Suite E2E completa: `cd e2e && nice -n 10 npx playwright test --workers=1`: **35 pruebas aprobadas en 18,6 s**, incluidos los ocho casos del selector. Aviso de entorno `NO_COLOR`/`FORCE_COLOR`, sin fallos de pruebas.
- Capturas: `e2e/test-results/equipo-Elegir-quién-trabaj-c2828-ritorio-y-pantalla-estrecha-chromium/equipo-1440.png` y `equipo-390.png` en la misma carpeta. Son resultados temporales que Playwright reemplaza en ejecuciones posteriores.
- `git diff --check`: sin errores. No quedaron navegadores ni servidores de pruebas abiertos. Se conservó el servidor que ya estaba ejecutándose antes de esta sesión.

## Continuación

Cerrar primero los tres hallazgos P1 con pruebas de permisos y rondas. Después revisar disponibilidad cambiante, errores/reconexión/parada, ajustes, documentos, contraste y temas. La revisión integral sigue abierta. No se hicieron commits, push, merge ni cambios a la entrega v0.2.0.


## Continuación: corrección de P1 y rutas de A-3 (2026-11-28)

- `app.js`, botón «Que conversen»: transmite el modo elegido sin convertir Revisar en Libre.
- `servidor.py`, reintentos: recupera el rol del mensaje fallido guardado; no vuelve a calcularlo como si fuese una ronda individual nueva. Conserva el equipo original en los mensajes nuevos. La prueba vacía tanto rondas como conversaciones en memoria para obligar a recuperar los metadatos del disco. Los mensajes antiguos sin equipo conservan su rol disponible, pero no permiten reconstruir participantes que nunca se guardaron.
- `/ronda` rechaza Revisar cuando empieza OpenRouter free o AI Studio, con un mensaje que pide elegir primero Claude, Gemini o Codex. No cambia silenciosamente el orden elegido. La ejecución comienza sin presumir cambios; solo un ejecutor o un reintento validado habilita la revisión.
- `/responder`, ruta antigua: respeta Consejo y valida IA/modo. Rechaza Revisar sin equipo y devuelve 409 si existe una ronda activa o una conversación con roles, indicando usar `/ronda`. El historial mantiene esta protección al vaciar las cachés. Es un cambio de compatibilidad para clientes que usen directamente esa ruta; la UI clásica ya usa `/ronda`.

Pruebas añadidas en `tests/test_equipo.py` y `e2e/equipo.spec.ts`. Antes del arreglo se observaron fallos por rol vacío, HTTP 200 donde debía rechazarse y modo Libre en la petición del navegador. Se comprueban argumentos de una CLI Codex falsa (`read-only` para revisor, consejero y síntesis; `workspace-write` para ejecutor). Esto comprueba el contrato de lanzamiento, no el aislamiento interno real de los proveedores.

La primera suite Python de esta continuación terminó con 312 pruebas y un error en `test_openrouter_free_no_genera_documentos`: se había añadido innecesariamente `equipo` a `/responder`, incompatible con su doble de prueba. Se retiró ese argumento y las 23 pruebas focalizadas de equipo/documentos pasaron. La verificación final se registra debajo.

A-1 y A-2 quedan abiertos. Validar el formato de `config.json` no evita que una IA con permiso de escritura cambie un booleano válido para elevar permisos; requiere una frontera de autorización efectiva. Gemini puede integrar ahora su capa de procesos en `servidor.py`, conservando estas correcciones de rondas. No se modificaron `procesos.py`, los instaladores ni los informes de Claude. Sin commit ni push.

Verificación final de esta continuación:

- `nice -n 10 python3 -m unittest discover -s tests`: **312 pruebas OK**, 52,647 s, salida 0. Avisos: `ConnectionResetError` en hilos HTTP y `ResourceWarning` de limpieza de un `HTTPError 403: rate limit exceeded`; no fue una ejecución sin avisos.
- `cd e2e && nice -n 10 npx playwright test --workers=1`: **36 pruebas OK**, 18,8 s, salida 0. El spec de equipo usa Chromium con `--disable-gpu`. Aviso `NO_COLOR`/`FORCE_COLOR`.
- `git diff --check`: sin errores. Tras Playwright no quedaron servidores aislados ni sus navegadores abiertos; se mantuvo el servidor existente del usuario (PID 9211). El código nuevo necesita reiniciar ese servidor para entrar en vigor; no se interrumpió el chat activo.
