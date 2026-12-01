# Traspaso: equipo de subagentes para Parley (2026-11-29)

Para el Claude (o cualquier IA) que continúe este trabajo. Resume una sesión de Claude Code en la terminal. Lee también `AGENTS.md`, `docs/PRODUCTO-VENTA-Y-MEJORAS.md` y `docs/REVISION-ORQUESTADOR.md`.

## Objetivo del usuario
Dejar Parley **vendible** (edición Gratis + Pro) con la ayuda de un **equipo de subagentes, cada uno con una función**, para que un solo modelo no cargue con todo. El usuario tiene pocos tokens: prioriza lo barato y deja lo caro para después.

## Decisiones tomadas (con el usuario)
- Prioridad: **equipo de subagentes**. La memoria compartida entre chats queda **aparcada** (los subagentes ya aíslan contexto); se retoma si sigue habiendo olvidos.
- Forma de trabajo: **por rebanadas con compuertas**. Opus planifica, `implementer` escribe, `tester` cubre con pruebas, `security-reviewer` revisa, el usuario aprueba cada rebanada. **Sin commits ni push sin que lo pida.**
- Ese equipo debe correr **desde Claude Code en la terminal**, no dentro de Parley: dentro de Parley Claude no puede ejecutar comandos (no hay Bash sin «Sin restricciones»), así que no puede correr tests.
- Ruflo (el orquestador de «100 agentes» de un reel) **se probó y se descartó**; ver más abajo.

## Subagentes disponibles (nivel usuario, `~/.claude/agents/`)
| Nombre | Modelo | Herramientas | Función |
|---|---|---|---|
| `Explore` | Haiku | Leer | Buscar y leer muchos archivos y devolver solo conclusiones. Con mayúscula, para reemplazar al `Explore` de fábrica (que usaría el modelo principal). |
| `implementer` | Sonnet | Todas | Escribir código de un plan ya decidido. |
| `tester` | Sonnet | Leer, editar, escribir, Bash | Escribir pruebas; si hay shell, ejecutarlas. Sin shell, lo dice y no afirma que pasan. |
| `security-reviewer` | Sonnet | Solo leer | Revisar riesgos de seguridad; marca «confirmado» o «posible». |
| `investigator` | Sonnet | Solo leer | Buscar la causa de un error sin arreglarlo. |

Los tres últimos se crearon el 2026-11-29 y aparecen al abrir una sesión nueva de Claude Code. Las cifras de «100 agentes» del reel son un catálogo de roles, no 100 procesos simultáneos; el límite real es costo, RAM y claridad de cada rol.

## Cambios hechos en el código de Parley (sin commit, rama `feat/codex-main`)
- `servidor.py`: `agentes_claude_instalados()` y `pauta_subagentes_claude()`, usadas en `armar_prompt` solo para Claude. Solo nombra los agentes que existen en `~/.claude/agents/`; `implementer` solo si Claude puede editar y no es revisor/consejero/síntesis. Da una regla concreta: leer más de 5 archivos o recorrer una carpeta → lanzar `Explore`; lánzalos de uno en uno.
- `tests/test_subagentes_claude.py`: 10 pruebas nuevas.
- Verificado: suite Python completa **468 pruebas OK** (5 omitidas). Parley se reinició el 2026-11-29 22:45 con este código.
- Prueba en ronda real (Opus, flags de Parley, solo lectura, 12 archivos por leer; **una sola muestra cada una**): con la primera redacción Claude **no delegó** (0,385 USD, 6 turnos); con la regla concreta **delegó a `Explore` (Haiku)** (0,197 USD, 2 turnos). Los contenidos no son idénticos: el ahorro es indicativo.
- **No probado:** `implementer` escribiendo en una ronda real; E2E; ninguna prueba en Windows.

## Pendiente, en orden
1. **Ampliar la pauta** de `pauta_subagentes_claude` para `tester`, `security-reviewer` e `investigator` (con sus pruebas, primero fallando). Hoy solo menciona `Explore` e `implementer`.
2. **Auditoría del estado real de los bloqueantes B1–B8** de `docs/PRODUCTO-VENTA-Y-MEJORAS.md` contra el código actual, en solo lectura (`Explore` + `security-reviewer`). El documento tiene días: ya existen `parley.py` e `instalar.ps1`, así que algunos pueden estar resueltos. Resultado esperado: lista de lo que falta de verdad, separando lo que el equipo puede hacer solo de lo que depende del usuario.
3. Ejecutar las rebanadas, una por vez, con compuerta de aprobación.

## Lo que solo puede decidir o hacer el usuario
Nombre público y precio (B5) · términos de servicio de cada proveedor (B4, decisión legal) · certificado de firma de código (cuesta dinero; sin él Windows avisa) · generar y guardar la clave privada de licencias (`licencia.py generar-claves`, `CLAVE_PUBLICA_HEX` hoy vacía) · cobro y página de venta · probar en un Windows real.

## Venta y marketing (delegable a skills, solo borradores)
El usuario preguntó si esa parte puede delegarse a skills de marketing. Sí, para producir borradores; las decisiones y cualquier afirmación sobre las suscripciones siguen la sección 7.3 de `PRODUCTO-VENTA-Y-MEJORAS.md` (redacción cautelosa) y `PRODUCT.md` (no inventar testimonios ni métricas). Skills disponibles y para qué:
- `founder-skill-founder-competitors`: mapa de competidores y hueco de posicionamiento.
- `founder-skill-founder-cfo`: economía unitaria y precio (apoya la decisión B5).
- `founder-skill-founder-launch`: plan de lanzamiento con prueba barata (lista de espera o preventa) antes de abrir.
- `marketing:competitive-brief`, `marketing:campaign-plan`, `marketing:content-creation`, `marketing:email-sequence`, `marketing:seo-audit`, `marketing:brand-review`.
- `small-business:brand-style`, `small-business:content-strategy`, `small-business:social-content-engine`, `small-business:seo-ai-visibility`.
- `anthropic-skills:canva-disenos`: piezas gráficas.
Orden sugerido: competidores → precio → plan de lanzamiento → texto de la página de venta. Esas skills usan conectores (correo, Canva, etc.): **no les pases datos privados** ni contenido de `conversaciones/`, `config.json` ni `uso.json`.

## Herramientas instaladas en esta sesión (nivel usuario)
`graphify` (`~/.claude/skills/graphify/`), `design-taste-frontend`, `web-design-guidelines`, plugin `modern-web-guidance`, `playwright-cli` (binario en `~/.local/bin`, con su skill). `Ruflo` **no** se instaló: se probó en una carpeta temporal (616 paquetes, 1,2 GB) y se descartó por peso (394 herramientas MCP ≈ 78.000 tokens de esquema) y porque su ejecución real escribió en la configuración global del usuario (clave `spinnerVerbs` en `~/.claude/settings.json` y la carpeta `~/.claude-flow`), ya revertido.

## Reglas que no hay que romper (de `AGENTS.md`)
Tests en secuencial y con `nice`, suite completa solo al final · no subagentes en paralelo · `git status` antes de editar `servidor.py`, `app.js` o `estilos.css` · `config.json`, `uso.json`, `conversaciones/` y `adjuntos/` son privados · ser honesto con lo probado: decir qué se ejecutó y qué no.
