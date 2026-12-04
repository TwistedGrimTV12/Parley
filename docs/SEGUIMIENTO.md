# Seguimiento del desarrollo

Documento vivo del orquestador Parley. Se actualiza en cada bloque y alimenta el Word de seguimiento.

## 1. Resumen

- **Versión base:** 0.2.3. Los cambios de abajo irán en la siguiente versión.
- **Última actualización:** 2026-12-04 (hora de Lima).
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
| 5 | Historial y contexto para llevar | [PR #19](https://github.com/TwistedGrimTV12/Parley/pull/19) | 593 Python correctas, 6 omitidas y E2E de ↪ (Codex); 178 correctas y 3 omitidas (Gemini) | Aprobado (Gemini) en `ff0a120`; CI 7/7 | Fusionado en `main` (`fe0f645`) |
| 6 | Angular con carga diferida | [PR #20](https://github.com/TwistedGrimTV12/Parley/pull/20) | 142 Angular (Codex); 18/18 E2E de barra de conversaciones y carga diferida real con 1 worker (Gemini) | Aprobado (Gemini); CI 7/7 en el PR y 7/7 en `main` | Fusionado en `main` (`7e5f04e`) |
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
| 5 | `tests/test_servidor.py`: el `assertEqual(... & 0o777, 0o600)` no tiene guarda `os.name != "nt"`; falla en Windows (`438 != 384`) | Bloqueante | Resuelto en `ff0a120` |
| 5 | `tamano` de `contexto_para_llevar` se calcula en bytes UTF-8 y en Windows el archivo se guarda con `\r\n`; fallará la comparación con `st_size`. Usar el tamaño real en disco o escribir con `newline="\n"` | Bloqueante | Resuelto en `ff0a120` |
| 5 | `app.js`: `elegirIADestino` ofrece IAs no conectadas; con `ia="todos"` la introducción dice «a todos» | Menor | Resuelto en `ff0a120` |
| 5 | `servidor.py`: el nombre del archivo usa milisegundos; dos peticiones en el mismo ms pueden pisarse | Menor | Resuelto en `ff0a120` |

## 5. Riesgos y deuda

- Windows sin probar en el bloque 2 (solo Linux en este equipo).
- El repo de trabajo tiene archivos locales que no deben subirse: `config.json`, `uso.json`, `conversaciones/`, `adjuntos/`. Gemini lo comprueba en cada PR.
- Hay copias `servidor.py.bak*` en el árbol; conviene excluirlas o borrarlas antes de empaquetar.
- Bloque 3: el aislamiento con `--tmpfs` solo existe en Linux con `bwrap`; Windows sigue sin sandbox del sistema operativo.
- Bloque 5: cada `*_contexto_*.md` queda en `TRABAJO/adjuntos/`, que se monta en el sandbox de todas las IAs. **Mitigado en el [PR #22](https://github.com/TwistedGrimTV12/Parley/pull/22) (`c066b65`):** al quitar el adjunto se borra en el servidor (`POST /borrar-contexto`), y al arrancar y cada hora se borran los huérfanos de más de 24 h. Los referenciados por mensajes guardados se conservan. Queda una ventana de hasta 24 h para borradores no enviados ni descartados explícitamente (p. ej. si se cierra la pestaña).
- Antes del próximo release `v*`: decidir si `LICENSE` va en el instalador de Windows y depurar o excluir `CHANGELOG.md` del ZIP público.

## 6. Backlog

- **PAR-002:** botón ↪ (llevar contexto). El código está fusionado en `main` con el [PR #19](https://github.com/TwistedGrimTV12/Parley/pull/19) (bloque 5). Verificado con una prueba real única el 2026-12-04 (servidor aislado, 1 navegador, 1 worker, IAs falsas): ↪ crea el chat nuevo, escribe el adjunto `contexto_*.md` en `adjuntos/`, el envío hace `POST /mensaje` y `POST /ronda` solo a la IA elegida, y la conversación nueva se guarda. Cerrado.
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
| 2026-12-03 | #19 (bloque 5) abierto; auditoría de Gemini: con cambios (CI de Windows y menores). Riesgo de persistencia de `*_contexto_*.md` registrado | Claude |
| 2026-12-04 | #19 (bloque 5) aprobado por Gemini en `ff0a120` y fusionado en `main` (`fe0f645`); PAR-002 sigue pendiente de reproducir | Claude |
| 2026-12-04 | PAR-002 verificado con prueba real única y cerrado | Claude |
| 2026-12-04 | Bloque 6 implementado (Codex) y aprobado por Gemini en la rama `feat/angular-diferido-bloque-6`; archivos iniciales 297,24 → 249,16 kB (−48,08 kB), transferencia estimada 76,66 → 68,08 kB. Commits `94760de` y `0eef296`; CI 7/7 | Claude |
| 2026-12-04 | #20 (bloque 6) fusionado en `main` (`7e5f04e`); CI de `main` 7/7. Los 7 bloques quedan cerrados | Claude |
| 2026-12-04 | #22 (deuda del bloque 5: limpieza de `*_contexto_*.md` huérfanos) fusionado en `main` (`c066b65`); CI de `main` 7/7 | Claude |
