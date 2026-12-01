# AGENTS.md — Parley (contexto para Codex y cualquier IA que trabaje en este repo)

Lee esto entero antes de tocar código. Es el resumen de lo que ya está decidido; los detalles están en `CONTEXTO.md`, `PRODUCT.md`, `DESIGN.md`, `ROADMAP.md` y `docs/adr/ADR-001-arquitectura.md`.

## Qué es Parley
Chat grupal **local** entre el usuario («Tú») y varias IAs que leen la misma conversación, se responden y editan archivos en una carpeta de trabajo compartida. Tú, Codex, eres uno de los colegas: Claude (`claude`), Gemini (`agy`), Codex (`codex exec`), y dos colegas de solo texto por OmniRoute (OpenRouter free y Gemini AI Studio). **Ninguna IA manda sobre otra**; el usuario es el cliente.

## Dónde está el código (esta carpeta, `/home/twistedgrimtv/proyectos/chat-ias-v2-mejorado`)
| Archivo | Para qué |
|---|---|
| `servidor.py` | Servidor (solo stdlib), prompts (`armar_prompt`), rondas (`Ronda`, `ejecutar_ronda`), roles (`roles_de_modo`), flags de cada CLI |
| `index.html`, `app.js`, `estilos.css`, `quien-chips.js`, `panel-documentos.js` | UI clásica (la que se usa hoy en `/?chat=1`) |
| `web/` | Migración gradual a Angular (`/app/`); el build compilado va en `web/dist/` |
| `documentos.py`, `extractores.py` | Artifacts: instantáneas, diffs, lectura de docx/pdf |
| `tests/` | Pruebas Python (`python3 -m unittest discover -s tests`) |
| `e2e/` | Pruebas Playwright (servidor aislado en `e2e/servidor-aislado.ts`) |

## Reglas de trabajo
- **Recursos del equipo del usuario**: tests en secuencial (`--workers=1`, un solo navegador), la suite completa solo al final, `nice -n 10`, limita hilos (`-j4`, `-threads 4`), sin GPU, no dejes servidores ni navegadores abiertos al terminar. No lances subagentes en paralelo.
- Español natural y directo. Pregunta al usuario (❓ + opciones 🔘) solo cuando su respuesta cambie el resultado o antes de algo difícil de deshacer.
- Reparto de archivos: di qué archivo toca cada IA para no pisarse. Antes de editar `servidor.py`, `app.js` o `estilos.css` comprueba con `git status` que nadie los tiene a medias.
- Sin datos personales ni claves en nada que salga de la máquina. `config.json`, `uso.json`, `conversaciones/` y `adjuntos/` son privados: no los copies a commits, ZIPs ni peticiones externas.
- No hagas `commit`, `push` ni PR sin que el usuario lo pida. Rama de trabajo actual: `feat/codex-main`.
- Sé honesto con lo probado: di qué ejecutaste y qué no.

## Skills de Claude (también son tuyas)
Son instrucciones en archivos `SKILL.md` dentro de `~/.claude/skills/` y `~/.claude/plugins/`. Si una encaja con la tarea, lee su `SKILL.md` y sigue sus pasos; escribe sola en una línea `🧩 Skill: <nombre>` para que el usuario lo vea. Útiles aquí: `impeccable` (diseño de UI), `make-interfaces-feel-better` (pulido de detalles), `security-audit`, `superpowers:*` (planificar, depurar, verificar). Si el usuario fijó una skill, el prompt te lo dirá.
Límite: cada turno se corta a los 10 minutos. Reparte el trabajo en pasos y di qué falta.

## Modos de trabajo y «quién responde»
- El usuario elige **qué IAs trabajan juntas** con botones-interruptor (`quien-chips.js`): cualquier combinación (Claude + Codex, Gemini + Codex, las tres…). El **orden en que las pulsa es el orden de turno**.
- Modos: **Libre**; **Ejecutar y revisar** (la 1.ª ejecuta, las demás revisan sin editar y solo si hubo cambios); **Consejo** (nadie edita, la última resume).
- Tu prompt incluye «El usuario eligió para esta ronda a: …»: no esperes ni asignes trabajo a quien no esté en esa lista.
- Revisor/consejero = solo lectura (sandbox `read-only` para ti).

## Estado y trabajo pendiente (actualizar al avanzar)
Hecho: selector multi-IA con orden de turno y resumen de roles; el prompt respeta equipos individuales y su orden; Codex recibe skills y límite de tiempo. Corregidos foco del teclado, duplicados guardados, ampliación silenciosa del equipo al conversar y desbordamiento de la cabecera estrecha. Resultados actuales y límites de verificación en `docs/REVISION-ORQUESTADOR.md`; las cifras antiguas no acreditan la sesión actual.
Verificado por Codex el 2026-11-28: suite Python completa, 295 pruebas; suite E2E completa, 35 pruebas con un worker (incluidos 8 casos del selector). Ambas terminaron con salida 0; avisos e interrupción de un primer intento documentados en el informe.
Pendiente acordado con el usuario:
1. Revisión integral abierta: primera pasada de Codex en `docs/REVISION-ORQUESTADOR.md`. No se encontró evidencia de una revisión terminada por agentes de Claude. Priorizar modo de «Que conversen», roles en reintentos y revisión sin ejecutor.
2. Pulir lo que salga de esa revisión, empezando por lo que afecte a seguridad, rondas y roles.
3. Las 3 mejoras grandes del `ROADMAP.md` (micrófono, combinar chats, traspaso de contexto) **siguen fuera** hasta que el usuario lo decida.
4. Codex inspeccionó capturas del selector en Chromium a 1440 × 1000 y 390 × 844 el 2026-11-28. Faltan ambos temas y el resto de pantallas; cualquier cambio visual debe comprobarse con captura.

## Cómo comprobar tu trabajo
```
nice -n 10 python3 -m unittest discover -s tests          # suite Python (≈1 min)
cd e2e && nice -n 10 npx playwright test equipo.spec.ts --workers=1   # un spec cada vez
```
