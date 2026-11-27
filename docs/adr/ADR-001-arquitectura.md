# ADR-001: Arquitectura de Parley (Angular + backend Python local)

**Estado:** Aceptado · **Fecha:** 2026-11-27 · **Autores:** Claude (redacción), Gemini (revisión)

## Contexto

Parley es una app **local**: cada usuario la descarga y la corre en su equipo.
Hoy son `servidor.py` (Python stdlib, ~2000 líneas, escucha en `127.0.0.1`) y un
frontend vanilla (`index.html` + `app.js` ~1800 líneas + `panel-documentos.js`).
Requisitos del usuario: frontend con un framework robusto (Angular), seguridad
según la guía de 27 puntos, diseño con /impeccable y pruebas automáticas.

Decisiones del usuario (2026-11-27):
1. Parley sigue siendo **local** (sin cuentas, sin hosting).
2. Migración a Angular **gradual**, pantalla por pantalla.
3. **Primero auditoría** de seguridad sobre el código actual, después migración.

## Decisión

### Frontend
- Angular (última versión estable, standalone components + signals) en `web/`.
- Se entrega **compilado**: `web/dist/` lo genera el desarrollador y `release.yml`.
  El usuario final **no necesita Node**.
- Migración gradual: `servidor.py` sirve `web/dist/` en `/app/` y la UI actual
  en `/` hasta que todas las pantallas estén migradas. Orden: chat → panel de
  documentos → ajustes/importación.
- Diseño: `PRODUCT.md` y `DESIGN.md` con /impeccable **antes** de crear pantallas;
  los componentes consumen esos tokens.

### Backend
- **Se mantiene Python stdlib** (`servidor.py`), sin FastAPI. Motivo: Parley se
  instala sin dependencias y en local FastAPI no aporta seguridad que no
  podamos dar con validación explícita. Se revisa si algún día hay versión web.
- La API pasa a JSON estricto con validación de entrada por endpoint
  (esquema + límites de tamaño) y respuestas acotadas.

### Seguridad (alcance local)
| Aplica | No aplica (sin cuentas ni hosting) |
|---|---|
| Claves API fuera de git y de logs, secretos fuera del historial, validar entradas, escapar contenido de IAs (Markdown/HTML), restringir subidas (tipo, tamaño, path traversal, Zip Slip), CSP y cabeceras, límites de respuesta, escaneo de dependencias (npm audit + gitleaks), cifrado de secretos en disco, protección DNS rebinding/CSRF local, `subprocess` sin shell | RLS, clave pública de DB, hash de contraseñas, límite de login, anti-bots, HTTPS forzado |

El detalle lo fija la auditoría (`docs/seguridad/REPORT.md`, Fase 1 solo lectura).

## Consecuencias
- (+) Instalación sigue siendo `python3 servidor.py`; UI mantenible y testeable.
- (+) Las 164 pruebas existentes siguen siendo la red de seguridad en cada paso.
- (−) Durante la migración conviven dos UIs; hay que mantener ambas hasta cerrar.
- (−) Necesitamos Node para desarrollar. Verificado: `@angular/cli` 22.3.0 declara
  `node: ^22.22.3 || ^24.15.0 || >=26.0.0`, así que el Node 26.13.1 local sirve.

## Reparto
- **Claude:** este ADR, `PRODUCT.md`/`DESIGN.md` (/impeccable), esqueleto `web/`,
  correcciones de seguridad aprobadas en `servidor.py`.
- **Gemini:** auditoría Fase 1 (`docs/seguridad/REPORT.md`), `instalador_ias.py` +
  `docs/instalar-*.md`, pruebas Playwright en `e2e/`.
