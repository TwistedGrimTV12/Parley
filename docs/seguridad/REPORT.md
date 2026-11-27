# Informe de Auditoría de Seguridad — Parley (Fase 1 · Solo lectura)

**Fecha:** 2026-11-27  
**Alcance:** Código actual de Parley (`/home/twistedgrimtv/proyectos/chat-ias-v2-mejorado`, commit `4781a0f`, rama `main`) antes de la migración gradual a Angular definida en [ADR-001](../adr/ADR-001-arquitectura.md).  
**Autores:** Claude (revisión estática inicial del backend en `REPORT-parte-claude.md`) + Gemini (auditoría de secretos/logs/ZIPs, revisión completa de código, pruebas dinámicas en entorno aislado y consolidación final).  
**Metodología:** Revisión orientada a límites de confianza (*security-audit*): inspección estática de todos los módulos `.py`, `.js`, `.html`, `.sh` y `.github/workflows/release.yml`, escaneo completo del historial Git y logs locales, y verificación dinámica positiva/negativa contra una instancia aislada de `servidor.py` en puerto efímero de `127.0.0.1` (sin modificar el código fuente ni tocar el servidor en producción).

---

## 1. Resumen ejecutivo

El código base de Parley tiene una base defensiva sólida para una aplicación local de escritorio: escucha únicamente en `127.0.0.1`, valida `Host`, `Origin` y token de sesión (`X-Chat-Token` con `secrets.compare_digest`), ejecuta los subprocesos de las IAs con listas de argumentos sin `shell=True`, aplica una CSP estricta sin scripts en línea y escapa el HTML en Markdown y en los extractores Office. Además, **no hay secretos ni claves API en el historial de Git ni en `servidor.log`**.

Sin embargo, la auditoría ha confirmado **2 hallazgos de severidad Alta**, **2 de severidad Media**, **2 de severidad Baja** y **1 observación Informativa** (más un defecto funcional en `/actualizacion`) que conviene corregir antes de migrar a Angular:

| ID | Severidad | Hallazgo | Estado | Ubicación |
|---|---|---|---|---|
| **F-01** | **Alta** | Escape de directorio mediante enlace simbólico (*symlink*) en `/adjuntos/` | Confirmado (dinámico) | `servidor.py:1650-1659` |
| **F-02** | **Alta** | Clave `deepseek.key` en texto plano dentro de ZIPs de migración sin cifrar (+ usuario hardcodeado en repo público) | Confirmado (dinámico) | `restaurar.sh:12,29-39` y ZIPs en disco |
| **F-03** | **Media** | `imagenes_de()` copia imágenes arbitrarias fuera de `TRABAJO` desde rutas escritas por una IA (bypassa `acceso_pc=False`) | Confirmado (dinámico) | `servidor.py:1128-1149` |
| **F-04** | **Media** | Bombas ZIP (descompresión sin límite real en RAM) en importación, extractores Office y actualizador | Confirmado (estático + dinámico) | `importar_web.py:87-90`, `extractores.py:49-55`, `actualizador.py:105-113` |
| **F-05** | **Baja** | `/documento/crudo` sirve archivos `.js` de `TRABAJO` como `text/javascript` en el mismo origen (gadget CSP) y lee sin límite de RAM | Confirmado (dinámico) | `servidor.py:1704-1727` |
| **F-06** | **Baja** | Actualizador sin verificación SHA-256/firma y posible downgrade HTTPS→HTTP en redirecciones (+ `GET /actualizacion` devuelve 404) | Confirmado (estático + dinámico) | `actualizador.py:46-58,130-138`, `servidor.py:1674,1688` |
| **F-07** | **Informativa** | Secreto en texto plano en disco (`0600`) y modelo de confianza loopback monousuario (`GET /` y `Sec-Fetch-Site` por defecto) | Confirmado (diseño) | `servidor.py:58,133,1636,1654,2030` |

---

## 2. Hallazgos confirmados (detalle, evidencia y corrección mínima)

### F-01 · Escape de directorio mediante *symlink* en `GET /adjuntos/` — **Alta**

- **Límite de confianza violado:** `GET /adjuntos/<nombre>` solo debe exponer archivos regulares situados dentro de `TRABAJO/adjuntos/`.
- **Causa raíz:** `servidor.py:1651` únicamente toma `nombre = Path(ruta).name` (lo que frena `../`), pero pasa `ADJUNTOS / nombre` directamente a `_archivo()` o `_descarga()` sin comprobar `is_symlink()` ni validar `.resolve().relative_to(ADJUNTOS.resolve())`. A diferencia de `documentos.ruta_segura()` (que sí bloquea symlinks externos), `Path.is_file()` sigue enlaces simbólicos.
- **Evidencia dinámica (instancia aislada en `127.0.0.1`):**
  - Se crearon enlaces simbólicos `adjuntos/symlink_secret.txt -> <tmp>/outside_secret.txt` y `adjuntos/symlink_secret.png -> <tmp>/outside_secret.png`.
  - `GET /adjuntos/symlink_secret.txt` (con `Sec-Fetch-Site: same-origin` o sin cabecera) devolvió **`200 OK`** con el contenido de `outside_secret.txt` (`leaked=True`).
  - `GET /adjuntos/symlink_secret.png` devolvió **`200 OK`** con `Content-Type: image/png` y el contenido de `outside_secret.png` (`leaked=True`).
  - En contraste, `GET /documento?ruta=enlace_fuera.txt` devolvió **`404`** (correctamente bloqueado).
- **Impacto:** Cualquier enlace simbólico creado en `TRABAJO/adjuntos/` (por ejemplo, por una IA víctima de *prompt injection* con acceso de escritura/bash en `TRABAJO`, o al extraer un archivo) permite exfiltrar cualquier archivo legible del sistema (`~/.ssh/id_rsa`, `~/.config/parley/deepseek.key`, `~/.claude/.credentials.json`, `/etc/passwd`) a través de HTTP local.
- **Corrección mínima recomendada:**
  - En `servidor.py:1650-1659`, validar la ruta de forma equivalente a `documentos.ruta_segura()`:
    1. Rechazar si `(ADJUNTOS / nombre).is_symlink()`.
    2. Resolver `base = ADJUNTOS.resolve()` y `p = (base / nombre).resolve()` y exigir `p.relative_to(base)` y `p.is_file()`.
  - Añadir prueba de regresión en `tests/test_servidor.py` con un symlink apuntando fuera de `ADJUNTOS` esperando `404`.

---

### F-02 · Clave API en texto plano en los ZIPs de migración sin cifrar (+ usuario hardcodeado) — **Alta**

- **Límite de confianza violado:** Las credenciales (`deepseek.key`) deben mantenerse fuera de paquetes de migración/respaldo sin cifrar y fuera del repositorio.
- **Evidencia (solo nombres y metadatos; ningún secreto fue impreso):**
  - `restaurar.sh:29-39` espera y copia `extras/config-supremacychat/deepseek.key` hacia `~/.config/parley/deepseek.key`.
  - Inspección de archivos ZIP locales existentes:
    - `/home/twistedgrimtv/proyectos/SupremacyChat-laptop.zip` contiene `extras/config-supremacychat/deepseek.key` (**sin cifrar**, `encrypted=False`, 36 bytes) además de 124 conversaciones y `config.json`.
    - `/home/twistedgrimtv/Descargas/SupremacyChat_clave_deepseek.zip` contiene `supremacychat/deepseek.key` (**sin cifrar**, `encrypted=False`, 36 bytes).
  - Adicionalmente, `restaurar.sh:12` (rastreado en el repositorio público `TwistedGrimTV12/Parley`) incluye `USUARIO_ANTIGUO=/home/twistedgrimtv` hardcodeado (divulgación menor del nombre de usuario local) y `restaurar.sh:45` ejecuta `sed -i "s#$USUARIO_ANTIGUO#$HOME#g" "$f"` sin escapar metacaracteres (`#`, `&`, `\`) en `$HOME`.
- **Impacto:** Si el ZIP de migración se sube a la nube, se envía por mensajería o queda en `~/Descargas/`, expone la clave en claro.
- **Corrección mínima recomendada:**
  - Eliminar la inclusión de `deepseek.key` en futuros ZIPs de migración y documentar que las claves se configuran tras restaurar (o se transfieren en un archivo cifrado aparte, p. ej. `age`/`gpg`).
  - Borrar o cifrar los ZIPs antiguos en `~/proyectos/` y `~/Descargas/` que contienen `deepseek.key` (y rotar la clave si alguno salió del equipo).
  - En `restaurar.sh`, sustituir `USUARIO_ANTIGUO=/home/twistedgrimtv` por un parámetro opcional/env var y realizar el reemplazo de rutas en Python (sin `sed` vulnerable a delimitadores).

---

### F-03 · `imagenes_de()` copia imágenes arbitrarias fuera de `TRABAJO` — **Media**

- **Límite de confianza violado:** Cuando `acceso_pc` es `False`, las IAs no deben poder acceder a archivos fuera de `TRABAJO` (ni OpenRouter free, que es de solo texto, debería poder leer archivos locales).
- **Causa raíz:** `servidor.py:1128-1149` busca con `RE_RUTA_IMAGEN` cualquier ruta absoluta terminada en `.png/.jpg/.jpeg/.gif/.webp` en el texto de respuesta de cualquier IA (incluido `OpenRouter free`) y ejecuta `shutil.copyfile(origen, destino)` hacia `TRABAJO/adjuntos/` sin comprobar que `origen` esté dentro de `TRABAJO`, sin rechazar symlinks y sin validar magic bytes con `tipo_imagen()`.
- **Evidencia dinámica:**
  - Llamando a `servidor.imagenes_de(f"Aquí tienes: {outside_png}")` con un archivo fuera de `TRABAJO`, `servidor.py` copió el archivo a `TRABAJO/adjuntos/private_id_card.png` (`copied=True`).
- **Impacto:** Una IA manipulada por *prompt injection* (incluso una sin herramientas como OpenRouter free) puede adivinar o repetir una ruta absoluta de una imagen sensible del usuario (capturas, documentos escaneados) para que el propio backend la copie a `TRABAJO/adjuntos/`, haciéndola visible en el chat y legible para las demás IAs.
- **Corrección mínima recomendada:**
  - Pasar `config` (o las carpetas permitidas) a `imagenes_de()`: permitir solo rutas cuya resolución `.resolve()` caiga dentro de `TRABAJO.resolve()` (y, opcionalmente, carpetas explícitas de salida de generación de imágenes si el usuario las habilita, o `HOME` solo cuando `config.get("acceso_pc")` es `True`).
  - No ejecutar `imagenes_de()` para respuestas de `OpenRouter free` (solo texto).
  - Rechazar symlinks (`origen.is_symlink()`), validar magic bytes con `tipo_imagen()` y aplicar un tope de tamaño (p. ej. `MAX_ADJUNTO` o 25 MB).

---

### F-04 · Bombas ZIP (descompresión sin límite real en memoria) — **Media**

- **Límite de confianza violado:** Los límites de descompresión (`MAX_JSON`, `MAX_XML_BYTES`, `MAX_ZIP`) deben impedir el agotamiento de memoria al procesar archivos ZIP no confiables (exportaciones importadas, documentos `.docx`/`.xlsx`/`.pptx` o paquetes de actualización).
- **Causa raíz:**
  1. `importar_web.py:87-90`: valida `i.file_size > MAX_JSON` (tamaño **declarado** en la cabecera del ZIP, fácilmente falsificable; además `MAX_JSON = 1 GB` se evalúa por entrada y no acumulado) y luego llama a `z.read(i)`.
  2. `extractores.py:49-55`: `_leer_zip_xml()` valida `info.file_size > limite` (declarado) y luego llama a `zf.read(ruta)`.
  3. `actualizador.py:105-113`: limita el ZIP comprimido a `MAX_ZIP` (100 MB), pero llama a `z.read(info)` sin límite alguno de bytes descomprimidos por entrada ni acumulados.
- **Evidencia dinámica:**
  - Al manipular el campo `file_size` de un ZIP DEFLATE y llamar a `z.read(info)`, Python `zipfile` ejecuta `fp.read()` descomprimiendo **todos** los bytes en memoria (`buf += self._read1(...)`) antes de comprobar el CRC-32 al llegar al final de la entrada. Un ZIP pequeño con cabecera falsificada agota la RAM antes de que salte ninguna excepción.
  - *Nota positiva verificada:* `xml.etree.ElementTree` sobre `expat_2.10.0` local **sí bloquea** ataques XML *Billion Laughs* (comprobado dinámicamente con `lol9`: `ParseError: limit on input amplification factor (from DTD and entities) breached`).
- **Corrección mínima recomendada:**
  - Implementar un lector acotado por flujo (`with z.open(info) as f:` leyendo trozos y abortando al superar `limite + 1` bytes reales descomprimidos, llevando además un contador acumulado por archivo ZIP) en `importar_web.py`, `extractores.py` y `actualizador.py`.
  - Reducir `MAX_JSON` o aplicar un tope acumulado razonable (p. ej. 256–512 MB totales) y añadir pruebas de regresión con ZIP altamente comprimido / cabecera falsificada.

---

### F-05 · `/documento/crudo` sirve `.js` de `TRABAJO` en el mismo origen y sin límite de RAM — **Baja**

- **Límite de confianza violado:** Archivos creados por IAs o usuarios dentro de `TRABAJO` nunca deben servirse como `text/javascript` desde el origen de Parley (`'self'`), ya que debilitan la CSP `script-src 'self'`, ni deben cargarse completos en RAM sin límite.
- **Causa raíz:** `servidor.py:1707-1716` recurre a `TIPOS.get(ext)`, que incluye `.js: text/javascript` y `.css: text/css`, y lee todo el archivo con `p.read_bytes()` sin comprobar tamaño.
- **Evidencia dinámica:**
  - `GET /documento/crudo?ruta=evil.js` devolvió `200 OK` con `Content-Type: text/javascript` (aunque con `CSP: sandbox; frame-ancestors 'self'`, un `<script src="/documento/crudo?ruta=evil.js">` no se ve bloqueado por el `CSP` de la respuesta sino por el de la página padre, que tiene `script-src 'self'`).
  - No existe hoy ningún XSS explotable para inyectar `<script>`, por lo que es una debilidad de defensa en profundidad (*CSP gadget*) y un vector de alto consumo de RAM en archivos grandes.
- **Corrección mínima recomendada:**
  - En `_documento_crudo`, usar una lista blanca explícita de tipos renderizables en línea (`.pdf`, `.html`, `.htm`, `.svg` e imágenes `EXT_IMAGEN`); cualquier `.js`, `.css` u otro tipo debe ir por `_descarga(p)` (`application/octet-stream` + `Content-Disposition: attachment`).
  - Hacer *streaming* por trozos (o imponer un tamaño máximo) en lugar de `p.read_bytes()`.

---

### F-06 · Actualizador sin verificación de integridad y downgrade HTTPS→HTTP (+ bug `/actualizacion`) — **Baja**

- **Límite de confianza violado:** Las actualizaciones automáticas sobrescriben `servidor.py` y ejecutan `os.execv()` (`servidor.py:400`), por lo que equivalen a ejecución de código.
- **Causa raíz:**
  1. `actualizador.py:46-58` comprueba `url.startswith("https://")` solo en la URL inicial, pero `urllib.request.urlopen()` sigue redirecciones HTTP 301/302 automáticamente, permitiendo un downgrade a `http://`.
  2. `actualizador.py:130-138` no verifica un hash SHA-256 ni firma criptográfica del `.zip` descargado antes de aplicarlo.
  3. **Defecto funcional encontrado:** `servidor.py:1674-1676` omite `"/actualizacion"` en la lista blanca de rutas GET permitidas, por lo que `elif ruta == "/actualizacion":` (`servidor.py:1688`) es código muerto y devuelve siempre `404` (confirmado dinámicamente: `GET /actualizacion` con token válido → `404`).
  4. *Nota menor:* `actualizador.py:113` escribe con `write_bytes()`, por lo que los scripts `chat-ias.sh` e `instalar.sh` podrían perder el permiso `+x` tras una actualización.
- **Corrección mínima recomendada:**
  - Añadir un `urllib.request.HTTPRedirectHandler` personalizado que rechace cualquier destino que no empiece por `https://` (y preferiblemente restringido a dominios de GitHub: `api.github.com`, `github.com`, `objects.githubusercontent.com`, `release-assets.githubusercontent.com`).
  - Publicar `Parley-vX.Y.Z.zip.sha256` en `.github/workflows/release.yml` y verificar el SHA-256 en `actualizador.py` antes de extraer.
  - Añadir `"/actualizacion"` a la tupla de `servidor.py:1674` y restaurar permisos ejecutables de `*.sh` en `actualizador.py`.

---

### F-07 · Almacenamiento de secretos en disco y modelo loopback monousuario — **Informativa**

- **Observaciones verificadas:**
  - `~/.config/parley` tiene permisos `700` y `~/.config/parley/deepseek.key` tiene permisos `600`. No está cifrada con keyring del SO (aceptable en escritorio monousuario, aunque el checklist recomienda evaluar `secretstorage`/keyring cuando se incorporen más claves).
  - `GET /` inserta `CLAVE` (`X-Chat-Token`) en `index.html` sin autenticación previa, y los endpoints de recursos embebidos (`/adjuntos/`, `/documento/crudo`, `/documento/descargar`) usan `self.headers.get("Sec-Fetch-Site", "same-origin")`, lo que permite acceso desde clientes no navegador (como `curl`) en el mismo equipo.
  - En un equipo **monousuario** (modelo de Parley según ADR-001) esto protege correctamente frente a cualquier web externa abierta en el navegador (que siempre envía `Sec-Fetch-Site: cross-site` o `same-site` y está sujeta a SOP). En un servidor **Linux multiusuario compartido**, otro usuario local podría consultar `http://127.0.0.1:8765/`, leer `CLAVE` y lanzar comandos como el dueño del proceso.
- **Recomendación:** Documentar explícitamente en `README.md`/`PRODUCT.md` que Parley está diseñado para entornos locales monousuario.

---

## 3. Matriz completa de verificación (Backend + Frontend + Secretos + Pruebas dinámicas)

Estados: **OK (verificado)** · **OK (estático)** · **FALLA** · **NO VERIFICADO** · **NO APLICA (app local)**

### A. Vectores auditados sobre el código actual

| # | Vector | Estado | Tipo | Evidencia |
|---|---|---|---|---|
| 1 | Inyección de comandos en `subprocess` | **OK (estático)** | Estático | `servidor.py:735,1199,1233,1282`: lista de argumentos sin `shell=True`; sin `os.system`/`eval`/`exec`. `RE_MODELO` (`servidor.py:465`) bloquea argumentos que empiecen por `-` (confirmado dinámicamente: `POST /config` con `--dangerously-skip-permissions` → `400`). |
| 2 | Protección contra DNS rebinding (`Host`) | **OK (verificado)** | Dinámico | `servidor.py:1592-1595`. `127.0.0.1:<p>` y `localhost:<p>` → `200`; `evil.com:<p>`, `evil.com`, `127.0.0.1.evil.com:<p>` y `""` → `403`. |
| 3 | Protección CSRF (`Origin` + `X-Chat-Token`) | **OK (verificado)** | Dinámico | `servidor.py:1597-1604`. Sin token o token inválido → `403`; con token válido + `Origin: https://evil.com` o `http://127.0.0.1:9999` → `403`; con token válido + origen propio → `200`. |
| 4 | Escucha exclusiva en loopback | **OK (verificado)** | Estático + Dinámico | `servidor.py:2030` enlaza exclusivamente `("127.0.0.1", PUERTO)`. |
| 5 | Path traversal y symlinks en panel de documentos | **OK (verificado)** | Dinámico | `documentos.py:147-172`. `nota.txt` → `200`; `../outside_secret.txt`, `.oculto.txt`, `enlace_fuera.txt` (symlink) → `404` en `/documento`, `/documento/crudo` y `/documento/descargar`. |
| 6 | Path traversal y symlinks en `/adjuntos/` | **FALLA (Alta · F-01)** | Dinámico | `servidor.py:1650-1659`. `..%2F..%2Foutside_secret.txt` → `404` (bloqueado), pero **`symlink_secret.txt` y `symlink_secret.png` → `200` con fuga de archivo externo**. |
| 7 | Zip Slip en el actualizador | **OK (verificado)** | Dinámico | `actualizador.py:109-111`. Probado con entradas `../escape.txt` y `/tmp/abs_escape.txt` → bloqueados con `ErrorActualizacion`. |
| 8 | Zip Slip en importación claude.ai | **OK (estático)** | Estático | `importar_web.py:83-90` solo lee en memoria con `z.read()`, y `limpio()` (`importar_web.py:47-50`) sanea nombres de proyectos/documentos. |
| 9 | Zip Bomb (descompresión acotada) | **FALLA (Media · F-04)** | Dinámico | `importar_web.py:87-90`, `extractores.py:49-55` y `actualizador.py:105-113` no limitan bytes reales descomprimidos durante la lectura de `zipfile`. |
| 10 | XXE / Billion Laughs en extractores Office | **OK (verificado)** | Dinámico | `extractores.py:49-55` sobre `expat_2.10.0`: *Billion Laughs* (`lol9`) bloqueado con `ParseError: limit on input amplification factor breached`; `ElementTree` no resuelve entidades externas por defecto. |
| 11 | XSS en Markdown y UI del chat | **OK (estático)** | Estático | `app.js:117-125` escapa `& < > "` antes de formatear; URLs solo `https?:`; `cuotas`, `paleta`, `historial` y `encuestas` usan `textContent` o `esc()`. |
| 12 | XSS en vista de Office y panel de documentos | **OK (estático)** | Estático | `panel-documentos.js:60-71`: `.html`/`.htm` en `<iframe sandbox="">` + `CSP: sandbox`; `.svg` en `<img>` + `CSP: sandbox`; `html_doc` escapa todo con `html.escape()` en `extractores.py`. |
| 13 | Subida de archivos y detección de tipo (`/subir`) | **OK (verificado)** | Dinámico | `servidor.py:1743-1785`. `../../evil.png` con contenido HTML se renombra a `*_evil.png.bin` (`imagen: false`) y se sirve solo como `attachment`; `.svg` se guarda como `imagen: false` y se sirve como `attachment`. Límite 200 MB en streaming. |
| 14 | Copia de imágenes locales desde texto de IAs | **FALLA (Media · F-03)** | Dinámico | `servidor.py:1128-1149` copia cualquier `.png/.jpg/...` legible fuera de `TRABAJO` a `TRABAJO/adjuntos/`. |
| 15 | Servido de estáticos y cabeceras HTTP/CSP | **OK con salvedad (Baja · F-05)** | Dinámico (`curl`) | Estáticos en lista blanca estricta (`/servidor.py` y `/config.json` → `404`). Todas las respuestas llevan `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store` y `CSP` estricta sin `'unsafe-inline'` en scripts. Salvedad: `/documento/crudo` sirve `.js` como `text/javascript` (F-05). |
| 16 | Integridad del actualizador + `/actualizacion` | **FALLA (Baja · F-06)** | Dinámico | Falta SHA-256/firma, `urlopen` permite redirect a `http://`, y `GET /actualizacion` devuelve `404` por omisión en `servidor.py:1674`. |
| 17 | Secretos en historial Git y `.gitignore` | **OK (verificado)** | Dinámico | Escaneados los 133 blobs únicos de todo el historial Git (patrones de claves + búsqueda exacta de `deepseek.key`): **0 secretos**. `.gitignore` excluye `config.json`, `uso.json`, `conversaciones/`, `adjuntos/`. (`gitleaks` no está instalado localmente; añadir a CI). |
| 18 | Secretos en `servidor.log` | **OK (verificado)** | Dinámico | Revisados los 14.3 KB (328 líneas) de `~/.local/state/chat-ias/servidor.log`: **0 secretos/tokens** ni rastro de `deepseek.key`. Solo trazas de arranque y `BrokenPipeError`. `~/.local/state` es `700`. |
| 19 | Secretos en ZIPs de migración | **FALLA (Alta · F-02)** | Dinámico | `SupremacyChat-laptop.zip` y `SupremacyChat_clave_deepseek.zip` contienen `deepseek.key` sin cifrar (`encrypted=False`), y `restaurar.sh` asume ese empaquetado. |
| 20 | Permisos de configuración local | **OK (verificado)** | Dinámico | `~/.config/parley` es `700` (`drwx------`) y `deepseek.key` es `600` (`-rw-------`). |

### B. Correspondencia con el checklist de 27 puntos (alcance ADR-001)

- **Aplica y cumple actualmente:** escucha solo en `127.0.0.1`, validación `Host`/`Origin`/`X-Chat-Token`, `subprocess` sin `shell=True`, validación de `config.json` (`RE_MODELO`, tipos, listas blancas), escape de contenido IA (Markdown/Office), restricción de subidas por contenido real y tamaño en `/subir`, cabeceras `CSP`/`nosniff`/`Referrer-Policy`/`Cache-Control`, secretos fuera de Git y de `servidor.log`, `.gitignore` de datos sensibles, permisos `700`/`600` en `~/.config/parley`.
- **Aplica y requiere acción antes/durante migración:**
  - Corregir **F-01** (symlink en `/adjuntos/`), **F-02** (clave en ZIPs de migración + `restaurar.sh`), **F-03** (`imagenes_de()` fuera de `TRABAJO`), **F-04** (Zip Bomb en 3 módulos), **F-05** (`.js` en `/documento/crudo` + streaming), **F-06** (integridad y redirects HTTPS en `actualizador.py` + ruta `/actualizacion`).
  - **Escaneo automatizado de dependencias y secretos:** añadir `gitleaks` en CI (`.github/workflows/`) y `npm audit` en cuanto se cree `web/` (Angular).
  - **Validación E2E en navegador real (Playwright):** `playwright` CLI no está instalado todavía en el entorno; se cubrirá en la suite `e2e/` de Fase 2 (verificando en navegador real que la CSP bloquea scripts en iframes sandbox y que no hay regresiones de flujo).
  - **Cifrado de secretos en disco:** evaluar integración opcional con keyring del sistema para futuras claves (F-07).
- **No aplica (según ADR-001, app local sin cuentas ni hosting):** RLS, clave pública de BD, hash de contraseñas, rate-limiting de login, anti-bots/CAPTCHA, HTTPS forzado en el servidor local.

---

## 4. Plan de remediación recomendado (orden previo a migrar a Angular)

1. **Inmediato (prioridad Alta — antes de tocar `web/`):**
   - **F-01:** Bloquear symlinks y validar `.resolve().relative_to(ADJUNTOS.resolve())` en `GET /adjuntos/` (`servidor.py:1650-1659`) + test de regresión.
   - **F-02:** Eliminar `deepseek.key` del flujo de `restaurar.sh` y limpiar/cifrar `SupremacyChat-laptop.zip` y `SupremacyChat_clave_deepseek.zip` en disco; parametrizar `USUARIO_ANTIGUO` en `restaurar.sh`.
2. **Corto plazo (prioridad Media — en la misma tanda de endurecimiento):**
   - **F-03:** Restringir `imagenes_de()` a `TRABAJO` (salvo `acceso_pc=True`), omitirla para `OpenRouter free`, rechazar symlinks y validar magic bytes (`tipo_imagen()`).
   - **F-04:** Sustituir `z.read()` por lectura acotada por flujo con tope real por entrada y acumulado en `importar_web.py`, `extractores.py` y `actualizador.py`.
3. **Endurecimiento complementario (prioridad Baja — antes de publicar siguiente release):**
   - **F-05:** Servir solo tipos renderizables en `/documento/crudo` (`.js`/`.css` siempre como descarga) y acotar/hacer streaming de lectura.
   - **F-06:** Añadir `"/actualizacion"` a la lista blanca en `servidor.py:1674`, bloquear redirects a `http://` y validar SHA-256 en `actualizador.py` + `release.yml`.
   - **CI:** Añadir `gitleaks` a `.github/workflows/` (y `npm audit` cuando exista `web/`).
