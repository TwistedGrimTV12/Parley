# Seguimiento del desarrollo

Documento vivo del orquestador Parley. Se actualiza en cada bloque y alimenta el Word de seguimiento.

## 1. Resumen

- **Versión base:** 0.2.3. Los cambios de abajo irán en la siguiente versión.
- **Última actualización:** 2026-12-03 (hora de Lima).
- **Proceso:** un bloque = una rama + un PR. Codex prepara y publica, Gemini audita, Claude documenta.
- **Fusión:** automática cuando Gemini aprueba el bloque (decisión del usuario, 2026-12-03). Si Gemini rechaza o pide cambios, no se fusiona.
- **Word:** se genera solo en el repo privado (`docs/`); no se publica en `Parley-releases`.

## 2. Estado de los bloques

| # | Bloque | Rama / PR | Pruebas | Auditoría | Estado |
|---|---|---|---|---|---|
| 1 | Cuotas: % restante / % usado y tokens | [PR #14](https://github.com/TwistedGrimTV12/Parley/pull/14) | 9 Python + 18 E2E locales | Pendiente (Gemini) | PR abierto; CI pendiente |
| 2 | Recursos y aviso de RAM | [PR #13](https://github.com/TwistedGrimTV12/Parley/pull/13) | 34 Python + 1 E2E; CI verde | Aprobado (Gemini) | Fusionado en `main` (`1148144`) |
| 3 | Aislamiento y cabeceras | — | — | — | Pendiente |
| 4 | «Quién responde» | [PR #15](https://github.com/TwistedGrimTV12/Parley/pull/15) | 29 E2E locales | Pendiente (Gemini) | PR abierto sobre #14 |
| 5 | Historial y contexto para llevar | — | — | — | Pendiente |
| 6 | Angular con carga diferida | — | — | — | Pendiente |
| 7 | Documentación | Este PR | Generación Word y validación de contenido | Pendiente (Gemini) | En curso (Claude + Codex) |

Orden de implementación: 2, 1, 4, 3, 5, 6, 7. Los bloques 3 y 5 comparten hunks de `servidor.py` y se separan con `git add -p`. El PR #15 se basa temporalmente en la rama del #14; al fusionar el #14 se cambiará su base a `main`.

## 3. Reparto de roles

| IA | Responsabilidad |
|---|---|
| Claude | `CHANGELOG.md`, este documento, el generador del Word, cuerpos de PR y reproducir PAR-002 |
| Codex | Rama, commit, pruebas en secuencial, PR y fusión tras la aprobación |
| Gemini | Revisión y auditoría de seguridad por bloque; veredicto aprobado / con cambios / rechazado |

## 4. Hallazgos de auditoría

| Bloque | Hallazgo | Gravedad | Estado |
|---|---|---|---|
| 2 | `app.js`: si llegara `libre_mb: null`, `Number(null)` da 0 y mostraría «0.0 GB» | Menor | Abierto; hoy no ocurre |
| 2 | `servidor.py`: tras `cola:memoria` se emite un `cola:fin` inmediato | Menor | Inofensivo en `app.js` |
| 2 | Lectura de memoria de Windows sin validar en equipo real | Riesgo | Sin probar |

## 5. Riesgos y deuda

- Windows sin probar en el bloque 2 (solo Linux en este equipo).
- El repo de trabajo tiene archivos locales que no deben subirse: `config.json`, `uso.json`, `conversaciones/`, `adjuntos/`. Gemini lo comprueba en cada PR.
- Hay copias `servidor.py.bak*` en el árbol; conviene excluirlas o borrarlas antes de empaquetar.

## 6. Backlog

- **PAR-002:** botón ↪ (llevar contexto). Depende de `contexto_para_llevar` del bloque 5. Pendiente reproducir el fallo en el servidor aislado.
- Encuesta de usuarios: formulario creado, falta probar los saltos con una respuesta de prueba.

## 7. Historial de este documento

| Fecha | Cambio | Autor |
|---|---|---|
| 2026-12-03 | Primera versión: bloques, roles y PR #13 | Claude |
| 2026-12-03 | Estado de fusión del #13 y apertura de los PR #14 y #15; generador incorporado al repo privado | Codex |
