# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

Hoy: servidor Python (solo biblioteca estándar, `servidor.py`) en `127.0.0.1` + frontend vanilla (`index.html`, `app.js`, `estilos.css`, `panel-documentos.js`), abierto como app en su propia ventana (Brave/Chromium) o en una pestaña. Decidido (ADR-001): migración gradual del frontend a Angular, pantalla por pantalla, sin romper lo que ya funciona; el backend sigue en Python y sirve el build compilado para que el usuario final no necesite Node.

## Users

Cualquier persona, también no técnica: quien descargue Parley y lo corra en su propio equipo. No se asume que sepa usar una terminal, instalar CLIs ni entender qué es una API key. El instalador y la interfaz tienen que guiarla paso a paso. El primer usuario real es el autor, que lo usa a diario con suscripciones de pago.

## Product Purpose

Parley es un chat grupal local entre el usuario y varias IAs (Claude, Gemini/Antigravity, OpenRouter free) que leen la misma conversación, se responden entre sí y crean o editan archivos en una carpeta de trabajo compartida. Existe para que una persona saque más partido a las suscripciones de IA que ya paga, sin saltar entre pestañas ni copiar y pegar. Éxito: alguien no técnico lo instala, conecta sus IAs sin ayuda y logra que dos o más colaboren en una tarea real.

## Positioning

Dos cosas que una app de chat con una sola IA no puede copiar tal cual, y ninguna pesa más que la otra:
1. Varias IAs debaten y editan archivos juntas, con modos de trabajo explícitos: Libre, Ejecutar y revisar (una ejecuta, las demás revisan) y Consejo (todas opinan, la última sintetiza).
2. Usa las suscripciones que el usuario ya paga: habla con las CLIs oficiales con su sesión iniciada, en vez de cobrar por token con claves API.

## Operating Context

App local de escritorio, no un servicio web: el servidor escucha solo en `127.0.0.1` (con protección contra DNS rebinding). Las IAs trabajan sobre una carpeta de trabajo y los archivos que crean o modifican aparecen en un panel lateral (Artifacts) con vista previa, texto y cambios. Se pueden abrir varias ventanas, cada una con su conversación. Historial local, importación de chats de claude.ai, barras de uso con los límites de cada suscripción. Se arranca desde el menú de aplicaciones o con `chat-ias.sh`.

## Capabilities and Constraints

- Modos: Libre, Ejecutar y revisar, Consejo; roles visibles por burbuja (Ejecuta, Revisa, Aconseja, Resume).
- Los revisores y consejeros son de solo lectura (impuesto con flags de cada CLI); OpenRouter free nunca ejecuta.
- Cada mensaje gasta tokens de las cuentas del usuario; no hay tope. Hay que decirlo con claridad.
- Requiere que las CLIs (`claude`, `agy`) estén instaladas y con sesión iniciada. Un instalador guiado detectará lo que falte y mostrará una guía por IA, priorizando las de pago. Nunca ejecuta instaladores remotos ni `sudo` en silencio ni pide contraseñas.
- Seguridad: es local sin cuentas ni login; RLS, HTTPS y autenticación de usuarios no aplican. Sí aplican secretos fuera de git, validación de entradas, escape de contenido, subidas restringidas, CSP y rutas seguras.
- Idioma: interfaz en español ahora; i18n preparado desde el inicio de la migración a Angular, inglés después (sin traducir todavía).
- Pruebas existentes: 164 en verde; deben seguir pasando en cada paso.
- Sin decidir: distribución (instalador/release en GitHub), nombre público definitivo, plataformas más allá de Linux.

## Brand Commitments

Nombre: Parley. Iconos y entradas de menú ya existentes (`iconos/`, «Parley» y «Detener Parley»). Voz en español, cercana y directa. Sin otros compromisos de marca confirmados.

## Evidence on Hand

README, CONTEXTO.md, CAMBIOS.md y `docs/adr/ADR-001-arquitectura.md`. Uso real diario del autor. No hay testimonios, métricas de usuarios ni estudios de usuarios no técnicos: no inventarlos.

## Product Principles

1. **Guiar antes que exigir.** Nadie debería necesitar saber de terminales para empezar; cada paso técnico (instalar, iniciar sesión, elegir modo) se explica donde ocurre.
2. **Las suscripciones del usuario primero.** Lo de pago y ya contratado va delante; claves API y opciones gratuitas son alternativa, no el camino principal.
3. **Colaboración legible.** Quién habla, con qué rol y qué archivo tocó tiene que verse de un vistazo, aunque cuatro actores escriban a la vez.
4. **Local y honesto con el coste.** Los datos se quedan en el equipo; el gasto de tokens y los límites se muestran, no se esconden.
5. **Migrar sin romper.** Cada cambio de arquitectura deja la app funcionando y las pruebas en verde.

## Accessibility & Inclusion

Al dirigirse también a gente no técnica: lenguaje llano, sin jerga en textos de interfaz y errores con la acción siguiente. Teclado completo (ya existe Esc para cerrar paneles), contraste suficiente y respeto a `prefers-reduced-motion`. Sin estándar formal exigido; apuntar a WCAG 2.2 AA como referencia.
