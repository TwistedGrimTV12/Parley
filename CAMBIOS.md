# Cambios sobre chat-ias-v2 (revisión de seguridad)

Revisado por Claude Code y Antigravity (cada uno por su cuenta, luego comparado).
El primer commit es tu versión tal cual; el resto son los cambios, para que veas el diff exacto.
Esta copia está **adaptada a Linux** (CachyOS) y ya no funciona en Windows: ver «Adaptación a Linux» al final.

## Lo grave: cualquier web podía manejar el chat

El servidor aceptaba peticiones de **cualquier página abierta en el navegador**. Una web
maliciosa podía, sin que vieras nada:

1. `POST /config` con `{"sin_permisos": true}` → activar «Sin restricciones»;
2. `POST /mensaje` con una orden («ejecuta esto…»);
3. `POST /responder` → Gemini la ejecutaba con `--dangerously-skip-permissions`.

Se comprobó en la práctica con IAs falsas (programas que solo apuntan con qué los llamaron):
una página en otro puerto cambió `config.json` y lanzó `agy` con el texto del atacante.
Funciona porque `fetch(..., {mode: "no-cors"})` envía el cuerpo aunque el navegador
no deje leer la respuesta, y el servidor leía JSON sin mirar quién lo mandaba.

> Matiz: los navegadores Chromium recientes pueden pedir permiso de «red local» cuando una web
> de internet llama a `127.0.0.1`. No hay que contar con eso: Firefox no lo hace, una página
> local o en otro puerto no lo activa, y mucha gente acepta el aviso sin leer.

## Qué se cambió

| Cambio | Por qué |
|---|---|
| Clave aleatoria por arranque (`CLAVE`), metida en la página y exigida en la cabecera `X-Chat-Token` | Otra web no puede leer la página, así que no conoce la clave. La cabecera propia además obliga al navegador a pedir permiso (CORS), y el servidor nunca lo da. |
| Se comprueba `Host` (solo `127.0.0.1:8765` o `localhost:8765`) y `Origin` | Frena el «DNS rebinding»: un dominio ajeno que apunta a 127.0.0.1 para leer el chat. |
| El script de la página pasó a `app.js` y hay cabecera CSP estricta | Si algún día el markdown deja pasar HTML, el navegador no ejecutará scripts inyectados. `frame-ancestors 'none'` impide meter el chat en un marco invisible para hacerte pulsar «Sin restricciones». |
| `acceso_pc` es `False` por defecto | Que vean toda tu carpeta de usuario debería ser una decisión, no lo que viene puesto. Si ya tienes `config.json`, se respeta lo que tengas. |
| `/config` valida los valores | Antes se guardaba cualquier cosa; un «modelo» como `--dangerously-skip-permissions` acababa como argumento de `agy`/`claude`. |
| `/subir` mira los primeros bytes: solo PNG, JPG, GIF o WebP; la extensión sale del contenido | Antes se podía subir `trampa.html` y el servidor lo devolvía como página web desde tu propio origen. `/adjuntos/` ahora solo sirve imágenes y con `nosniff`. |
| `/adjuntos/` solo responde si el navegador dice que la petición viene de la propia página (`Sec-Fetch-Site`) | Un `<img>` no puede llevar la clave. Sin esto, otra web podía incrustar `127.0.0.1:8765/adjuntos/captura.png` y saber si existe (no ver su contenido). Navegadores muy viejos que no mandan esa cabecera siguen funcionando. |
| Límite de 30 MB por petición; JSON o base64 roto → error 400 | Antes un cuerpo enorme se cargaba entero en memoria y un JSON roto cortaba la conexión sin respuesta. |
| Dos candados: `candado` (historial y config, se suelta enseguida) y `turno` (una IA a la vez) | Antes el candado se quedaba cogido mientras la IA respondía (hasta 10 min) y bloqueaba todo el servidor, incluido `/estado` y «Nueva conversación». `config.json` tampoco tenía candado. |
| Errores visibles en la página al enviar, adjuntar, guardar ajustes, borrar y al pedir respuesta | Antes, si el servidor fallaba, los botones se quedaban desactivados o la burbuja salía vacía (p. ej. tras reiniciar el servidor con la pestaña abierta: ahora dice que recargues). Imágenes de más de 20 MB se avisan antes de subirlas. |
| `tests/`: 41 pruebas con IAs y navegador falsos | `python3 -m unittest discover -s tests -v`. Cada protección se comprobó rompiéndola a propósito: las pruebas fallan si se quita. |

## No se cambió (decisiones tuyas)

- **Las IAs siguen pudiendo editar sin preguntar dentro de la carpeta** (`*_puede_editar: True`). Es la gracia del chat.
  Pero ojo: si una IA lee un texto con instrucciones escondidas (una web, un README), puede obedecerlas, y con
  «Sin restricciones» o `acceso_pc` el daño llega a todo tu usuario. Opción más segura: un modo «solo conversar»
  (`claude --tools ""`, `agy --mode plan`) para debatir, y activar la edición solo cuando haga falta.
- **Gasto**: cada turno arranca `claude`/`agy` de cero y reenvía hasta 15 000 caracteres de historial, más todo lo
  que cargue tu Claude Code (plugins, MCP, skills). No hay tope. El evento `result` de Claude trae
  `total_cost_usd` y `usage`: se podría mostrar en cada mensaje.
- **`agy` recibe la conversación como argumento** (`-p "<todo>"`): cualquier programa de tu usuario puede leerla en
  `/proc/<pid>/cmdline` mientras responde. Con 15 000 caracteres de historial no hay riesgo de pasar el límite de
  Linux (128 KiB por argumento).
- `imagenes_de()` copia a `adjuntos/` cualquier imagen del disco que una IA mencione, con su nombre tal cual: si dos
  respuestas mencionan `out.png` de carpetas distintas, la segunda pisa a la primera. Desde fuera ya no se ve (ver
  `Sec-Fetch-Site` arriba), pero conviene saberlo.
- `/modelos?refrescar=1` pedido dos veces a la vez lanza las consultas a `claude`/`agy` por duplicado (no gasta tokens).
- `adjuntos/` no se vacía al pulsar «Nueva conversación».

## Lo que está muy bien y se mantuvo

Cero dependencias, el texto en vivo de los dos CLIs con etiquetas de herramientas y skills, la pregunta con ❓
que hace esperar a la otra IA, la consulta de modelos de Claude con `initialize` (sin gastar tokens) y la paleta `/`.
El markdown ya escapaba el HTML antes de darle formato; en la prueba, una respuesta con
`<img src=x onerror=alert(1)>` se mostró como texto.

## Adaptación a Linux

| Cambio | Por qué |
|---|---|
| Las IAs trabajan en `~/proyectos/chat-ias-trabajo` (o `CHAT_IAS_TRABAJO`), no en la carpeta del programa; los adjuntos van en `<trabajo>/adjuntos` | En el original trabajaban junto a `config.json` y `servidor.py`: una IA (o un texto que la engañe) podía editar `config.json` y darse «Sin restricciones», o romper el programa. |
| `chat-ias.sh iniciar / detener / estado` | Arranca el servidor en segundo plano y abre el navegador (Brave Origin, Brave, Firefox o el predeterminado) cuando ya responde; si ya estaba en marcha, solo abre la página. «Detener» apaga también a la IA que estuviera respondiendo (grupo de procesos propio). Comprueba que el pid guardado sea de verdad el chat, por si el equipo se reinició. Registro en `~/.local/state/chat-ias/servidor.log`. |
| `instalar.sh` (y `--desinstalar`) | Crea «Parley» y «Detener Parley» en el menú de aplicaciones, con iconos propios (`iconos/`). |
| Con Brave o Chromium se abre como app (`--app`): ventana propia sin pestañas; la entrada lleva `StartupWMClass` para que la barra muestre su icono. La página tiene favicon (`/icono.svg`). | Que parezca una aplicación y no una pestaña más. |
| `claude` y `agy` se buscan en el PATH y en `~/.local/bin` | Al abrir desde el menú, el PATH a veces no incluye `~/.local/bin`. |
| Rutas de imagen solo de Linux (`/home/...`, `file:///...`), sin trozos de URLs | La expresión original solo entendía `C:\...`. |
| Puerto configurable con `CHAT_IAS_PUERTO`; mensaje claro si está ocupado | |
| Fuera `iniciar.bat` y los textos que hablaban de CMD o de su ventana | |

## Varias ventanas a la vez sin que se mezclen las conversaciones

Con dos ventanas abiertas, las conversaciones se cruzaban: el servidor tenía **una sola «conversación actual»
para todas las ventanas**, así que lo que escribías en una (y la respuesta de la IA) acababa en la que la otra
hubiera abierto la última vez. Además, el plugin **claude-mem** (si está instalado en Claude Code) le inyectaba a
cada `claude -p` «lo último que se hizo en esta carpeta», y como todas las conversaciones trabajan en la misma
carpeta, temas de una aparecían en otra (unos 18 000 caracteres de más por mensaje).

| Cambio | Efecto |
|---|---|
| Ya no hay conversación «del servidor»: cada ventana manda el id de la suya en cada petición (`/mensaje`, `/responder`, `/parar`) y lo recuerda en `sessionStorage` | Cada ventana tiene su conversación; recargar la conserva; «Nueva conversación» afecta solo a esa ventana. |
| Un turno por conversación (antes uno para todo el servidor) | Dos ventanas pueden tener a sus IAs respondiendo a la vez. |
| ⏹ Parar corta solo a la IA de esa ventana | |
| La respuesta se guarda siempre en la conversación donde se pidió | Aunque cambies de conversación mientras la IA escribe. |
| Borrar una conversación con una IA respondiendo en ella da 409; escribir en una borrada da 404 | No se resucitan conversaciones borradas desde otra ventana. |
| `CLAUDE_MEM_EXCLUDED_PROJECTS` += `<carpeta de trabajo>/**` solo en el entorno de `claude`/`agy` (respeta lo que ya tuvieras en la variable o en `~/.claude-mem/settings.json`, que no se toca) | Las IAs no reciben recuerdos de otras sesiones. |
| `CHAT_IAS_CONVERSACIONES` cambia la carpeta del historial | Para que las pruebas no escriban en el historial real. |
| Se cierran los tubos de cada proceso de IA al terminar | El servidor pasa horas encendido; antes quedaba un descriptor abierto por respuesta. |

Probado con dos ventanas reales de Brave contra IAs falsas que repiten lo que ven en su prompt: con la versión
anterior la respuesta de una ventana veía el tema de la otra; con esta, cada una ve solo lo suyo, las encuestas 🔘
funcionan y ⏹ corta en ~0,2 s sin afectar a la otra ventana.

## Adjuntar cualquier tipo de archivo

| Cambio | Por qué |
|---|---|
| 📎, arrastrar y pegar aceptan cualquier archivo (PDF, ZIP, código, audio…), hasta 200 MB cada uno | Antes solo imágenes de hasta 20 MB. |
| El archivo viaja tal cual (`POST /subir?nombre=…`) y se escribe a disco por trozos; las descargas también salen por trozos | Antes iba en base64 dentro de JSON y entero en memoria. Una subida cortada no deja restos. |
| Las imágenes de verdad (según sus primeros bytes) se ven en el chat; el resto sale como enlace con icono, nombre y peso, y **solo se descarga** (`application/octet-stream` + `Content-Disposition: attachment`) | Un `.html` o `.svg` adjunto nunca se abre como página del chat, así que no puede ejecutar nada. Un archivo que no es imagen nunca se guarda con extensión de imagen. |
| A las IAs se les pasa la ruta de cada archivo en `<trabajo>/adjuntos/` | Pueden abrirlo con sus herramientas (Claude y Gemini leen PDF, texto, código…). |
| Arreglado: al elegir varios archivos con 📎 solo se subía el primero | La lista del `<input>` se vaciaba al limpiarlo mientras subía el primero. |
| Peticiones JSON limitadas a 5 MB | Ya no transportan archivos. |

Los nombres se guardan con espacios y símbolos cambiados por `_` (p. ej. `Informe_ñandú.pdf`), para que las IAs
puedan usar la ruta en comandos sin comillas.

## Claude y Gemini como colegas; el usuario como cliente

El prompt no decía nada de cómo se relacionan las dos IAs, y Gemini (que habla segunda) tendía a ejecutar lo que
Claude le asignaba. Ahora las dos reciben las mismas reglas:

- Son colegas del mismo nivel: lo que la otra asigna es una propuesta; si hay una forma mejor o un fallo, lo dicen
  con su motivo y proponen la alternativa. Nada de darse la razón por cortesía.
- Si no se ponen de acuerdo en algo importante, resumen las dos posturas y el usuario elige con una encuesta 🔘.
- El usuario es su cliente: le preguntan (❓, máximo 3 preguntas, opciones 🔘 con la recomendada primero) cuando su
  respuesta cambia el resultado o antes de algo difícil de deshacer; lo que pueden averiguar solas, lo averiguan.
- Si el usuario pide algo que creen mala idea, se lo dicen con una alternativa; si insiste, lo hacen.

## Proyectos e importar desde claude.ai

claude.ai no tiene una API oficial para leer tus chats, así que el puente usa la **exportación oficial**
(claude.ai → Ajustes → Privacidad → Exportar datos: llega un ZIP por correo). Se descartó leer claude.ai con la
cookie de sesión: da acceso total a la cuenta y depende de una API interna que puede cambiar.

| Cambio | Detalle |
|---|---|
| 🕘 Historial → «⬇ Importar de claude.ai» (o `python3 importar_web.py EXPORT.zip [--simular]`) | Cada chat pasa a ser una conversación con su proyecto. Solo texto; de los adjuntos queda el nombre. Repetirlo no duplica. El ZIP subido se borra al terminar (trae todos tus chats). |
| Instrucciones y documentos de cada proyecto en `<trabajo>/proyectos-claude/<proyecto>/` | Al seguir un chat de ese proyecto, el prompt le dice a las IAs dónde están para que los lean. |
| Proyectos en el historial: filtro, etiqueta en cada fila y 📁 para mover una conversación a un proyecto (o crear uno) | Sirve también para organizar las conversaciones hechas aquí. |
| Se conserva el título de claude.ai al seguir el chat aquí | |
| Arreglado: al seguir una conversación importada se perdía la marca `importada_de` y volver a importar la duplicaba | `guardar()` ahora conserva `proyecto`, `importada_de` y `titulo_fijo`. |

Los chats que sigas aquí quedan solo en Parley (no vuelven a claude.ai).

### Exportación real de claude.ai (noviembre 2026)

- Llega como **manifiesto** con varios ZIP (`conversations-000`, `projects-000`, `memories-000`, …). Se importan
  juntos `conversations-000.zip` y `projects-000.zip`; el resto no hace falta.
- **No trae a qué proyecto pertenece cada chat.** Se deduce de la instantánea de memorias que claude.ai inyecta en el
  chat: dentro de un proyecto solo aparecen rutas `/projects/<uuid-de-ese-proyecto>/…`; en un chat suelto, las de
  todos. Con exactamente un proyecto se asigna; con cero o varios queda sin proyecto (se mueve con 📁).
- Los chats con mensajes editados traen todas sus ramas mezcladas: se sigue la del último mensaje.
- Cada conversación importada guarda una huella de sus mensajes. Al reimportar, las que **no** seguiste aquí se
  actualizan con lo nuevo de claude.ai (mensajes, título, proyecto); las que seguiste aquí no se tocan (solo reciben
  proyecto si no tenían). Un proyecto puesto a mano con 📁 se respeta.
- Arreglado: pedir la lista de modelos de Claude dejaba un proceso zombi cada vez.

## Fiabilidad: OmniRoute, reintentos y recorte del historial

| Cambio | Detalle |
|---|---|
| `/estado` comprueba OmniRoute de verdad (TCP a `127.0.0.1:20128`, caché de 5 s) | Antes `deepseek` era siempre `True`. Con OmniRoute apagado el error dice cómo arrancarlo. |
| Reintentos automáticos en `correr_turno` | Hasta 2 (esperas de 2 s y 5 s) solo en 429, 5xx, saturación o timeout, y solo si la IA aún no emitió nada. Evento `reintento` hacia el cliente. |
| Botón ↻ Reintentar (`POST /ronda` con `reintentar:true`) | Solo si el último mensaje es un `⚠️` de esa IA; ese error se borra para no contaminar el contexto de las demás. |
| ⏹ entre reintentos | `parar()` marca `detenido` siempre que haya una marcha activa. |
| `recortar_historial` | Conserva los mensajes recientes completos hasta `MAX_HISTORIAL`; avisa `...(N mensajes anteriores omitidos)...` (solo si N > 0). Un último mensaje enorme conserva principio y final. |
| Clave de modelo en el log de turno | Usaba `"openrouter free_modelo"`; ahora `f"{ia}_modelo"`. |

El id interno `deepseek` se mantiene (conversaciones guardadas y API); en pantalla es «OpenRouter free».


## Revisión posterior al rediseño (agentes de revisión)
- Servidor: los errores de OpenRouter free ya no se llenan de `***` cuando no hay clave; las imágenes que genera una IA no pisan a otras con el mismo nombre; no se aceptan nombres de adjunto vacíos o `..`; borrar una conversación se rechaza si tiene una ronda en curso y el borrado va dentro del candado; ⏹ justo antes de crear el proceso ya lo corta; `config.json` se escribe de forma atómica; `/reanudar` respeta el título fijo.
- Frontend: si el envío falla, el texto vuelve al cuadro; el borrador se conserva al recargar; el tema se aplica antes del primer pintado (`tema-inicial.js`); Ajustes e Historial son diálogos accesibles; `#chat` es `role="log"`; mejor contraste del texto tenue; foco visible en el buscador del Historial; en móvil, texto de 16 px (sin zoom en iOS), barra de modelos en una fila con scroll y botones más grandes.
- Tema: aplicado y sincronizado con el selector de la cabecera y Ajustes (rediseño de Gemini).


## Límites de uso reales, diálogos accesibles y migración
- Servidor: ruta `GET /cuotas` (`?forzar=1` salta la caché de 60 s). Claude: `api.anthropic.com/api/oauth/usage` con el token de Claude Code; Gemini: tabla de `agy -p "/quota"`. Si falta la sesión o `agy`, devuelve `{"ok": false, "error": ...}` y el panel lo muestra.
- Frontend: panel «Límites de uso» (popover) y barras del encabezado con la cuota real (antes Gemini medía tokens contra un tope inventado). Colores por clase y anchos desde JS, por la CSP.
- Diálogos de Ajustes e Historial atrapan el foco (`inert` en el resto), devuelven el foco al cerrar y bloquean el atajo `/`. El streaming se pinta con `requestAnimationFrame`. Si falla `/mensaje` se restauran texto y adjuntos.
- `restaurar.sh`: instala el ZIP de migración en otro equipo (programa, adjuntos, clave, rutas de conversaciones, menú).
- Pruebas: `tests/test_cuotas.py`; 128 en total.

## Rediseño: tokens compartidos, avatares con logos y anillo de rol
- `tokens.css` (nuevo, servido en `/tokens.css`) es la fuente única de colores, radios y sombras en sus tres bloques (oscuro, claro automático, claro forzado). `estilos.css` ya no define tokens; Angular importará este mismo archivo.
- Superficies cálidas (crema en claro, marrón-grafito en oscuro). Acento de la app (botones, foco, enlaces) en verde musgo. «Tú» pasa de azul a arena/tinta para no chocar con Gemini.
- Avatares: logo oficial de cada IA sobre un tile claro fijo (`iconos/ias/`, ruta con lista blanca `LOGOS_IA` en `servidor.py`; origen en `ORIGEN.md`). Los emojis de IA desaparecen de burbujas, menú «/», pasos de la ronda y Ajustes.
- Anillo de rol que se distingue sin color: continuo grueso (Ejecuta), discontinuo (Revisa), doble (Aconseja), punteado (Resume), más la etiqueta de texto. Estados: respondiendo (latido, solo sin `prefers-reduced-motion`), error y IA inactiva (logo en gris).



## Bloque 1: aviso de capacidades por IA y shell de Claude sin permisos totales
- Interfaz: el aviso de permisos muestra qué puede hacer cada IA (lee, edita, ejecuta) según `capacidades()`; pruebas E2E en `e2e/permisos-aviso.spec.ts`.
- **Cambio de comportamiento (Claude):** sin «permisos totales», Claude ya no ejecuta comandos aunque tu `~/.claude/settings.json` tenga reglas `allow` de shell (p. ej. `Bash(git:*)`). Antes `--setting-sources user` las heredaba y Claude ejecutaba mientras `capacidades()` decía `ejecuta=False`. Ahora el argv lleva siempre `--disallowedTools Bash PowerShell`; con permisos totales todo sigue como antes.
- Pruebas: test de contrato `test_capacidades_de_claude_coinciden_con_su_argv_sobre_el_shell`; la suite ya no depende del orden de importación (`servidor.HOME` aislado en `test_servidor.py`) y `test_codex.py` refleja que `--add-dir` no se usa en solo lectura.
- Tests de contrato `capacidades()` ↔ argv para Gemini, Codex y Claude (`ContratosCapacidadesYMcp`, combinaciones de `windows`, `acceso_pc`, `windows_permitir_shell`, `sin_permisos` y `*_puede_editar`). En Codex se fija que «solo lectura» sigue ejecutando dentro del sandbox (`ejecuta=True`, `edita=False`) y que no lleva `--add-dir`. Alcance: comprueban lo que Parley **envía** al CLI; que el CLI lo aplique lo demuestra solo la prueba con el binario real de abajo.
- Aislamiento MCP: `AislamientoMcpClaudeReal` arranca el `claude` real (sin gastar tokens, `initialize` + `mcp_status`, `HOME` temporal) con servidores canarios en `~/.claude.json` y `.mcp.json`. Con las flags de `responder_claude` no se carga ninguno ni se ejecuta; sin `--strict-mcp-config` (control positivo) sí. Se omite si `claude` no está instalado.
- Corregido (Codex): con `sin_permisos` activo, `codex_puede_editar` desactivado y shell bloqueada en Windows, `capacidades()` decía `edita=True` pero el argv usaba `--sandbox read-only`. Ahora usa `workspace-write`, como `responder_claude` (nota: en ese caso, con `acceso_pc`, `--add-dir` sí da escritura en tu carpeta personal).
- Corregido (Claude): `_pedir_modelos_claude()` arrancaba los servidores MCP de `~/.claude.json` al listar modelos. Ahora lleva `--setting-sources user --strict-mcp-config --no-chrome --settings` con hooks desactivados.
- Cobertura de `agy` (Gemini) y límites conocidos: `ajustes_gemini()` pasa siempre `--settings` con `deny: ["mcp(*)"]`, `statusLine`/`title` desactivados, `allowNonWorkspaceAccess` controlado, `permissions.allow: []` fuera de permisos totales, sin `--add-dir` en modo plan y reglas `read_file`/`write_file` `deny` con `acceso_pc` (rutas normalizadas para Windows y Linux). `cuotas_gemini()` y `_pedir_modelos_gemini()` también pasan por `bwrap` (`solo_lectura=True`) y entorno limpio. `AislamientoMcpGeminiReal` comprueba contra el `agy` real la validez de `--settings` y que `bwrap` evita el arranque de un MCP global (con control positivo).
- Documentación de deuda y límites: creado `SEGURIDAD.md` («Contrato no es ejecución», cobertura Linux vs Windows, limitación empírica de `agy 1.5.20` en Windows donde `deny: ["mcp(*)"]` no impide el arranque stdio inicial de `mcp_config.json` ni desactiva `hooks.json`/plugins, y límites de Codex/reglas `deny`).
