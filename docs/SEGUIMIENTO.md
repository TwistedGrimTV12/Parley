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
| 1 | Cuotas: % restante / % usado y tokens | [PR #14](https://github.com/TwistedGrimTV12/Parley/pull/14) | 9 Python + 18 E2E locales; CI verde | Aprobado (Gemini) | Fusionado en `main` (`40d5a8d`) |
| 2 | Recursos y aviso de RAM | [PR #13](https://github.com/TwistedGrimTV12/Parley/pull/13) | 34 Python + 1 E2E; CI verde | Aprobado (Gemini) | Fusionado en `main` (`1148144`) |
| 3 | Aislamiento y cabeceras | [PR #18](https://github.com/TwistedGrimTV12/Parley/pull/18) | 591 Python correctas, 6 omitidas (Codex); 186 correctas y 3 omitidas, `bwrap` real 30/30 (Gemini) | Aprobado (Gemini) | Fusionado en `main` (`cfc4429`) |
| 4 | «Quién responde» | [PR #15](https://github.com/TwistedGrimTV12/Parley/pull/15), [PR #17](https://github.com/TwistedGrimTV12/Parley/pull/17) | 29 E2E locales; CI del #15 verde | Aprobado (Gemini) | #15 fusionado en la rama del #14 (`57102b0`); #17 fusionado en `main` (`0c9a12d`) |
| 5 | Historial y contexto para llevar | — | — | — | Pendiente |
| 6 | Angular con carga diferida | — | — | — | Pendiente |
| 7 | Documentación | [PR #16](https://github.com/TwistedGrimTV12/Parley/pull/16) | Generación Word y validación de contenido; CI verde antes del ajuste | Aprobado (Gemini) tras el ajuste | Fusionado en `main` (`904e3d4`) |

Orden de implementación: 2, 1, 4, 3, 5, 6, 7. Los bloques 3 y 5 comparten hunks de `servidor.py` y se separan con `git add -p`.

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
- Bloque 3: el aislamiento con `--tmpfs` solo existe en Linux con `bwrap`; Windows sigue sin sandbox del sistema operativo.
- Antes del próximo release `v*`: decidir si `LICENSE` va en el instalador de Windows y depurar o excluir `CHANGELOG.md` del ZIP público.

## 6. Backlog

- **PAR-002:** botón ↪ (llevar contexto). Depende de `contexto_para_llevar` del bloque 5. Pendiente reproducir el fallo en el servidor aislado.
- Encuesta de usuarios: formulario creado, falta probar los saltos con una respuesta de prueba.

## 7. Historial de este documento

| Fecha | Cambio | Autor |
|---|---|---|
| 2026-12-03 | Primera versión: bloques, roles y PR #13 | Claude |
| 2026-12-03 | Estado de fusión del #13 y apertura de los PR #14 y #15; generador incorporado al repo privado | Codex |
| 2026-12-03 | #14 fusionado en `main`; #15 fusionado en su base temporal, con #17 abierto para integrarlo en `main`; #16 corregido para excluir documentación interna y LICENSE temporalmente del ZIP | Codex |
| 2026-12-03 | Licencia completada con los datos del titular e incluida en el ZIP público; la verificación del empaquetado comprueba que no queden marcadores pendientes | Codex |
| 2026-12-03 | #16 y #17 fusionados en `main`; bloque 3 documentado y enviado a revisión (auditoría de Gemini: aprobado) | Claude |
| 2026-12-04 | #18 (bloque 3) fusionado en `main` (`cfc4429`); siguiente: bloque 5 | Claude |
