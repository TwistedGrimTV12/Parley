# Parley: venta, posicionamiento y mejoras (brainstorming)

Fecha: 2026-11-28. Autor: Claude. Documento de trabajo. Decisiones del usuario (2026-11-28): **Gratis + Pro**, **instalador `.exe` con Python embebido**, **textos sobre suscripciones redactados con cautela** (sección 7).

## 1. Bloqueantes antes de cobrar

| # | Bloqueante | Evidencia | Responsable propuesto |
|---|---|---|---|
| B1 | **No arranca en Windows.** `os.killpg` y `signal.SIGKILL` no existen en Windows; `start_new_session` no crea grupo de procesos allí. Parar una ronda o cerrar el servidor lanzaría `AttributeError`. | `servidor.py:388-402`, `servidor.py:836`, `servidor.py:2501` | Gemini (portabilidad) |
| B2 | **Arranque e instalación solo Linux**: `chat-ias.sh`, `instalar.sh`, `restaurar.sh`, menú `.desktop`, `~/.local/bin`, `nice/ionice`. | `instalador_ias.py:42,108,192`, `recursos.py:14` | Gemini |
| B3 | **Tres P1 de permisos y rondas** (Conversar y reintentos pierden el modo; revisores sin ejecutor). Venderlo con «los revisores no editan» y que no se cumpla es un problema de confianza. | `docs/REVISION-ORQUESTADOR.md` | Codex |
| B4 | **Términos de servicio** (decidido: redacción cautelosa, ver 7.3). Parley usa las suscripciones del propio comprador mediante las CLIs oficiales. No revende acceso, pero conviene revisar los términos de cada proveedor antes de anunciar «aprovecha tus suscripciones» y no prometer nada que dependa de ellos. | PRODUCT.md, «Positioning» | Usuario (decisión legal) |
| B5 | **Licencia y precio sin definir**; tampoco hay nombre público definitivo. | PRODUCT.md, «Sin decidir» | Usuario |
| B6 | Auditoría de seguridad hecha: 5 hallazgos Altos (A-1 a A-5) | `docs/AUDITORIA-SEGURIDAD-2026-11.md` | Reparto abajo |
| B7 | **A-1/A-2**: con la configuración por defecto Gemini ejecuta comandos sin aprobación, y una IA puede editar `config.json` para subirse los permisos | `servidor.py:964-972`, `servidor.py:1700` | Codex (tras los P1) |
| B8 | **A-5**: en Windows el prompt de Gemini va como argumento; con `.cmd` pasa por `cmd.exe` (inyección, límite de 8.191 caracteres) | `servidor.py:978` | Gemini |

## 2. Posicionamiento propuesto

**Frase:** «Tus IAs, trabajando en equipo sobre tus archivos.» (la coletilla sobre suscripciones se sustituye por el texto de 7.3)

- **Para quién:** freelancers, creadores y equipos pequeños que ya pagan dos o más suscripciones de IA (Claude, Gemini, ChatGPT/Codex) y pierden tiempo copiando entre pestañas.
- **Qué lo hace distinto:** (1) varias IAs leen la misma conversación y se corrigen entre sí, con modos explícitos (Libre, Ejecutar y revisar, Consejo); (2) todo es local: los archivos no salen del equipo salvo hacia los proveedores que el usuario ya usa; (3) sin claves API ni coste por token adicional.
- **Qué no prometer:** «gratis», «sin límites» ni «más barato que X». Cada mensaje gasta la cuota de las cuentas del usuario (PRODUCT.md ya lo exige decir con claridad).
- **Prueba social que hace falta:** un vídeo de 60-90 s con una tarea real («Claude escribe, Codex revisa, Gemini resume») y capturas del panel de Artifacts con diferencias.

## 3. Modelo de venta (opciones para decidir)

| Opción | Pros | Contras |
|---|---|---|
| Pago único con un año de actualizaciones | Encaja con app local; simple | Ingresos irregulares |
| Gratis + «Pro» (modos avanzados, plantillas de equipo, historial ilimitado) | Adquisición fácil | Hay que mantener dos ediciones |
| Código abierto + soporte o instalación asistida | Confianza: el usuario ve qué hace con sus credenciales | Menos ingresos directos |

Recomendación de Claude: pago único con prueba gratuita. Una app que maneja sesiones de IA del usuario necesita confianza, y una suscripción adicional sobre otras suscripciones se vende peor.

## 4. Requisitos de producto vendible (aparte de los bloqueantes)

1. **Instalador de un clic por sistema**: `.exe`/MSIX o script PowerShell firmado en Windows; AppImage o `.deb` y script en Linux. Python embebido para que el comprador no lo instale.
2. **Asistente de primer uso** que detecte cada CLI, su sesión iniciada y explique en lenguaje llano qué falta (ya existe `instalador_ias.py`; falta la parte Windows).
3. **Actualizaciones verificadas**: firma o hash publicado para `actualizador.py`.
4. **Registro de diagnóstico exportable** sin secretos, para soporte.
5. **Licencia y activación sencillas**, sin servidor propio al principio (clave offline).
6. **Página de venta** con la demo, requisitos, privacidad y preguntas frecuentes sobre consumo de cuota.

## 5. Ideas de mejora (brainstorming, sin priorizar aún)

**Orquestación**
- Plantillas de equipo guardadas: «Escritor + Revisor», «Código + Pruebas + Revisión», «Consejo de 3».
- Presupuesto por ronda: tope de turnos y aviso antes de rondas largas.
- «Pausar y redirigir»: el usuario interviene a mitad de ronda sin cancelarla.
- Resumen automático de la ronda: qué archivos cambió quién y qué quedó pendiente.

**Experiencia**
- Estado del equipo siempre visible: quién piensa, quién espera, quién falló y por qué.
- Errores accionables («Codex no tiene sesión: abre una terminal y ejecuta `codex login`») en lugar de trazas.
- Atajos de teclado para alternar IAs (1-6) y modo.
- Tema claro y oscuro verificados con capturas (pendiente en la revisión).

**Confianza y seguridad**
- Indicador visible de permisos por turno (lectura o escritura) con la bandera real enviada a la CLI.
- Carpeta de trabajo enjaulada y confirmación antes de acciones destructivas fuera de ella.
- Modo «sin red» para revisores cuando la CLI lo permita.

## 6. Reparto propuesto de esta ronda

| Quién | Tarea | Archivos que toca |
|---|---|---|
| Codex | Corregir los tres P1 con pruebas que fallen primero | `servidor.py` (funciones de ronda, roles y reintentos), `app.js` (manejador `#debatir`), `tests/test_equipo.py`, `e2e/equipo.spec.ts` |
| Gemini | Portabilidad Windows 11 + Linux: lanzador multiplataforma, parada de procesos sin `killpg` en Windows, rutas de CLIs `.cmd`, guía de instalación | Nuevos: `parley.py` (lanzador), `instalar.ps1`, `docs/INSTALACION.md`; editar `instalador_ias.py`, `recursos.py`. En `servidor.py` solo el bloque de parada de procesos (`servidor.py:380-405`) y después de que Codex termine, para no pisarse |
| Claude | Auditoría de seguridad (agente), crítica UX/UI con impeccable (agente, después) y este documento | `docs/AUDITORIA-SEGURIDAD-2026-11.md`, `docs/CRITICA-UX-2026-11.md`, este archivo |

## 7. Decisiones tomadas y plan derivado

### 7.1 Gratis + Pro

Regla: **la seguridad nunca es Pro.** Permisos por rol, revisores sin escritura, aislamiento de carpeta, parada de procesos y avisos de consumo van en ambas ediciones; cobrar por ellos destruiría la confianza que el producto necesita.

Reparto propuesto (pendiente de confirmar por el usuario):

| Gratis | Pro |
|---|---|
| Chat con todas las IAs instaladas, modo Libre y «Ejecutar y revisar» | Modo Consejo y rondas de más de N turnos |
| Historial local, artifacts, documentos adjuntos | Plantillas de equipo guardadas, presupuesto por ronda, resumen automático de ronda |
| Todas las protecciones de seguridad | Búsqueda en historial y exportación (Markdown/HTML) |
| Actualizaciones de seguridad | Soporte prioritario |

Una sola base de código: las funciones Pro se activan con un archivo de licencia, no con una edición aparte (resuelve el contra «mantener dos ediciones»).

**Licencia offline:** archivo JSON firmado con Ed25519 (`{correo, edición, emitida, caduca_actualizaciones}` + firma). La app solo lleva la clave pública y verifica sin red. Requiere la dependencia `cryptography`, aceptable porque el `.exe` ya embebe Python. Sin activación en línea ni telemetría al principio. Comprobación en servidor (no solo en `app.js`), sabiendo que en una app local es disuasoria, no inviolable.

### 7.2 Instalador `.exe` con Python embebido

Propuesta: **Python embeddable oficial (zip de python.org) + Inno Setup**, instalación por usuario en `%LOCALAPPDATA%\Programs\Parley` sin permisos de administrador. Reutiliza `parley.py` e `instalar.ps1` de Gemini.

- Frente a PyInstaller: menos falsos positivos de antivirus y el código sigue siendo legible (bueno para la confianza).
- Construcción reproducible en CI `windows-latest` (también sirve para validar los Job Objects de `procesos.py`, que hoy solo están probados con simulaciones).
- Hash SHA-256 publicado de cada `.exe`; `actualizador.py` lo verifica antes de aplicar.
- **Firma de código:** sin certificado, SmartScreen mostrará «Windows protegió tu equipo». Decisión pendiente (cuesta dinero, ver preguntas).

### 7.3 Texto cauteloso sobre suscripciones

Sustituye a cualquier «usa tus suscripciones» en web, README e interfaz:

> Parley coordina las herramientas oficiales de línea de comandos (Claude Code, Gemini CLI y Codex CLI) que ya tienes instaladas y con sesión iniciada en tu equipo. Parley no incluye acceso a ningún modelo ni revende el servicio de nadie: cada mensaje lo procesa tu propia cuenta y consume su cuota según los planes y términos de cada proveedor, que debes revisar y cumplir. Parley no está afiliado a Anthropic, Google ni OpenAI; sus nombres y marcas pertenecen a sus dueños.

Reglas: no decir «gratis», «ilimitado», «ahorra» ni «sin coste extra»; no usar logotipos de los proveedores; enlazar a los términos de cada uno en la página de venta; si un proveedor cambia sus términos, el aviso de la app se actualiza sin esperar versión nueva (texto en `config`/i18n). Esto reduce el riesgo, no sustituye una revisión legal antes de cobrar.

### 7.4 Reparto propuesto

| Quién | Tarea | Archivos |
|---|---|---|
| Gemini | Empaquetado Windows: script de construcción y Inno Setup, CI `windows-latest` que construya y pase las pruebas | Nuevos: `empaquetado/windows/parley.iss`, `empaquetado/windows/construir.ps1`, `.github/workflows/windows.yml` |
| Codex | A-1 y A-2 (siguen siendo bloqueantes antes de vender, también en Gratis) | `servidor.py`, pruebas |
| Claude | Licencia offline y su prueba; textos 7.3 en README/i18n; después crítica UX | Nuevos: `licencia.py`, `tests/test_licencia.py`; editar `README.md`, `i18n.js` (solo cadenas) |
