// Idioma de la interfaz clásica (español por defecto, English opcional).
// Funciona por coincidencia exacta del texto en español: cada texto de la interfaz que esté en EN se
// traduce al vuelo; lo que no esté se queda en español. No toca la conversación (#chat), ni los
// documentos, ni los títulos del historial. En español no hace nada. Al cambiar de idioma se recarga la página.
(function (raiz) {
  "use strict";

  const EN = {
    "Mejor de N": "Best of N",
    "Carpeta del proyecto": "Project folder",
    "Ej. proyectos/mi-app": "e.g. projects/my-app",
    "Comparar propuestas para una carpeta": "Compare proposals for a folder",
    "Elige de 2 a 4 IAs. Cada una trabaja por turno en su propia copia.": "Choose 2 to 4 AIs. Each takes a turn in its own copy.",
    "Control de gasto": "Spending controls",
    "Límite de llamadas de pago": "Paid call limit",
    "Sin límite": "Unlimited",
    "¿Poner a cero las llamadas usadas y conservar el límite guardado?": "Reset used calls and keep the saved limit?",
    "Sí, reiniciar": "Yes, reset",
    "Guardar límite": "Save limit",
    "Poner contador a cero": "Reset counter",
    "Consultando cupo…": "Loading allowance…",
    "Deja el campo vacío para permitir llamadas ilimitadas. Con 0 solo responderán las IAs gratuitas.": "Leave blank to allow unlimited calls. Set to 0 to allow only free AIs to respond.",
    "El archivo del cupo está dañado. Guarda un límite para desbloquear las llamadas de pago.": "The allowance file is damaged. Save a limit to unblock paid calls.",

    // --- cabecera y paneles
    "Comprobando…": "Checking…",
    "Ver límites de uso del plan": "View plan usage limits",
    "Tema de color": "Colour theme",
    "Tema automático (según el sistema)": "Automatic theme (follows the system)",
    "Tema automático": "Automatic theme",
    "Tema claro": "Light theme",
    "Tema oscuro": "Dark theme",
    "Ver y reanudar conversaciones anteriores (/resume)": "View and resume earlier conversations (/resume)",
    "Historial": "History",
    "Empieza una conversación nueva; la actual queda en el historial": "Start a new conversation; the current one stays in the history",
    "Nueva": "New",
    "Ajustes": "Settings",
    "Límites de uso": "Usage limits",
    "Modo de porcentaje": "Percentage mode",
    "% restante": "% remaining",
    "% usado": "% used",
    "restante": "remaining",
    "usado": "used",
    "Límites del plan · porcentaje restante": "Plan limits · percentage remaining",
    "Límites del plan · porcentaje usado": "Plan limits · percentage used",
    "porcentaje restante": "percentage remaining",
    "porcentaje usado": "percentage used",
    "Proveedores por tokens": "Token-based providers",
    "Consumo acumulado en tokens (sin barra de %)": "Cumulative token usage (no % bar)",
    "Actualizar": "Refresh",
    "ID de otro modelo de Claude": "Custom Claude model ID",
    "ID de otro modelo de Gemini": "Custom Gemini model ID",
    "ID de otro modelo de Codex": "Custom Codex model ID",
    "ID de otro modelo de Gemini AI Studio": "Custom Gemini AI Studio model ID",
    "Añadir skill fija": "Add a pinned skill",
    "Buscar conversaciones por título": "Search conversations by title",
    "Filtrar por proyecto": "Filter by project",
    "Mensaje para las IAs": "Message for the AIs",
    "Reintentar (puede consumir cuota)": "Retry (may use quota)",
    "Hace una llamada nueva que puede consumir tokens o cuota. Sustituye este error.":
      "Makes a new request that may use tokens or quota. Replaces this error.",
    "Modo de trabajo": "Work mode",
    // --- ajustes: modelos
    "Consultando modelos disponibles…": "Checking available models…",
    "Cerrar sin guardar": "Close without saving",
    "Cerrar ajustes": "Close settings",
    "1. Elige el modelo": "1. Choose the model",
    "Versiones anteriores": "Earlier versions",
    "2. Elige el esfuerzo": "2. Choose the effort",
    "más esfuerzo = piensa más y responde mejor en tareas difíciles, pero tarda más y gasta más":
      "more effort = thinks longer and answers better on hard tasks, but is slower and uses more",
    "⚠️ El servidor abierto es la versión anterior y no guardará el esfuerzo. Usa «Detener Parley» en el menú de aplicaciones y vuelve a abrir «Parley».":
      "⚠️ The running server is an older version and will not save the effort. Use “Stop Parley” in the applications menu and open “Parley” again.",
    "¿Otro modelo? Escribe su ID (ej. claude-opus-5-5)": "Another model? Type its ID (e.g. claude-opus-5-5)",
    "2. Elige el nivel": "2. Choose the level",
    "igual que en Claude: más alto = más razonamiento, más lento": "same as Claude: higher = more reasoning, slower",
    "¿Otro modelo? Escribe el ID que muestra «agy models»": "Another model? Type the ID shown by “agy models”",
    "(vía OmniRoute · solo texto)": "(via OmniRoute · text only)",
    "Solo texto: opina y razona, pero no lee ni edita archivos. Tu conversación viaja a OpenRouter a través de OmniRoute; evítalo con código privado.":
      "Text only: gives opinions and reasons, but does not read or edit files. Your conversation goes to OpenRouter through OmniRoute; avoid it with private code.",
    "Privacidad": "Privacy",
    "OpenRouter free y Gemini AI Studio envían el texto de la conversación (sin adjuntos) a un proveedor externo a través de OmniRoute. Se ocultan patrones conocidos de claves, pero no todo lo sensible. El permiso dura esta sesión: al reiniciar Parley se vuelve a desactivar.":
      "OpenRouter free and Gemini AI Studio send the conversation text (without attachments) to an external provider through OmniRoute. Known key patterns are hidden, but not everything sensitive. The permission lasts for this session: restarting Parley turns it off again.",
    "Permitir enviar conversaciones a proveedores externos": "Allow sending conversations to external providers",
    "OpenRouter free y Gemini AI Studio son proveedores externos: el texto de esta conversación (sin adjuntos) se enviará a OpenRouter o a Google a través de OmniRoute.":
      "OpenRouter free and Gemini AI Studio are external providers: the text of this conversation (without attachments) will be sent to OpenRouter or Google through OmniRoute.",
    "Se ocultan patrones conocidos de claves y contraseñas, pero no todo lo sensible. No lo uses con código privado ni con datos confidenciales.":
      "Known key and password patterns are hidden, but not everything sensitive. Do not use it with private code or confidential data.",
    "¿Aceptas enviar la conversación a proveedores externos?": "Do you accept sending the conversation to external providers?",
    "🔒 No se envió nada: no aceptaste enviar la conversación a un proveedor externo (OpenRouter free / Gemini AI Studio).":
      "🔒 Nothing was sent: you did not accept sending the conversation to an external provider (OpenRouter free / Gemini AI Studio).",
    "OmniRoute no responde en": "OmniRoute is not responding at",
    ". Arranca OmniRoute para usar OpenRouter free en el chat.": ". Start OmniRoute to use OpenRouter free in the chat.",
    "1. Razonamiento": "1. Reasoning",
    "piensa paso a paso antes de responder (puedes bajarlo o desactivarlo)": "thinks step by step before answering (you can lower or turn it off)",
    "Solo texto: opina y razona, pero no lee ni edita archivos. Usa cuota gratuita de Google AI Studio vía OmniRoute.":
      "Text only: gives opinions and reasons, but does not read or edit files. Uses the free Google AI Studio quota via OmniRoute.",
    "Falta la API key gratuita de Google AI Studio en OmniRoute (": "The free Google AI Studio API key is missing in OmniRoute (",
    "2. Razonamiento": "2. Reasoning",
    "opcional: por defecto no se envía; si eliges uno, limita el pensamiento en modelos compatibles":
      "optional: not sent by default; if you pick one it limits thinking on compatible models",
    "¿Otro modelo? Escribe su ID (ej. gemini/gemini-2.5-flash)": "Another model? Type its ID (e.g. gemini/gemini-2.5-flash)",
    "Bajo": "Low", "Medio": "Medium", "Alto": "High", "Muy alto": "Very high", "Máximo": "Max",
    "Desactivado": "Off", "Por defecto": "Default", "Ninguno": "None", "Mínimo": "Minimal",
    "por defecto": "default",
    "El recomendado de tu cuenta": "The one recommended for your account",
    "Equilibrado: trabajo complejo y del día a día": "Balanced: complex and everyday work",
    "Más rápido y económico, para tareas simples": "Faster and cheaper, for simple tasks",
    "El más potente, para los retos más difíciles": "The most powerful, for the hardest challenges",
    "El más rápido, para respuestas cortas": "The fastest, for short answers",
    // --- ajustes: permisos, recursos, apariencia
    "Permisos": "Permissions",
    "Claude puede crear y editar archivos sin preguntarme": "Claude can create and edit files without asking me",
    "Gemini puede crear y editar archivos sin preguntarme": "Gemini can create and edit files without asking me",
    "Las dos IAs ven toda mi carpeta de usuario": "Both AIs can see my whole user folder",
    "⚠️ Sin restricciones: pueden ejecutar cualquier comando en mi PC": "⚠️ No restrictions: they can run any command on my PC",
    "⚠️ Windows sin sandbox: permitir ejecutar comandos (acceso al PC o edición de Gemini)": "⚠️ Windows without sandbox: allow running commands (PC access or Gemini editing)",
    "En Windows no hay sandbox del sistema. Si activas esto, las IAs podrán ejecutar comandos en tu equipo sin aislamiento (también desbloquea la edición de Gemini).":
      "Windows has no system sandbox. If you turn this on, the AIs can run commands on your computer without isolation (it also unlocks Gemini editing).",
    "🔒 Gemini sigue en modo plan porque en Windows no hay aislamiento del sistema: sin sandbox, editar también le daría comandos libres. Activa el permiso de comandos en Windows (o «Sin restricciones») solo si aceptas ese riesgo.":
      "🔒 Gemini stays in plan mode because Windows has no system isolation: without a sandbox, editing would also give it unrestricted commands. Turn on the Windows command permission (or “No restrictions”) only if you accept that risk.",
    "🔒 Gemini sigue en modo plan porque falta el aislamiento del sistema (bubblewrap): sin sandbox, editar también le daría comandos libres. Instala bubblewrap o activa «Sin restricciones» solo si aceptas ese riesgo.":
      "🔒 Gemini stays in plan mode because system isolation (bubblewrap) is missing: without a sandbox, editing would also give it unrestricted commands. Install bubblewrap or turn on “No restrictions” only if you accept that risk.",
    "Cambiar el modelo de Gemini. Modo plan (sin aislamiento del sistema): la edición está pedida pero degradada para evitar comandos sin sandbox.":
      "Change Gemini's model. Plan mode (no system isolation): editing is requested but downgraded to prevent commands without a sandbox.",
    "🛡️ Aislamiento del sistema activo: sin «acceso al PC», las IAs solo ven la carpeta de trabajo (tu carpeta personal y secretos quedan ocultos) y no pueden cambiar el programa ni los permisos de las CLI.":
      "🛡️ System isolation active: without “PC access”, the AIs only see the working folder (your personal folder and secrets stay hidden) and cannot change the app or CLI permissions.",
    "Qué puede hacer cada IA ahora": "What each AI can do right now",
    "Cambios sin guardar — pulsa Guardar para actualizar": "Unsaved changes — click Save to refresh",
    "Recursos del equipo": "System resources",
    "Cuánto cuida Parley tu RAM y tu CPU cuando las IAs trabajan.": "How much Parley protects your RAM and CPU while the AIs work.",
    "Perfil de recursos": "Resource profile",
    "Ligero": "Light", "Sin límites": "Unlimited",
    "Una IA a la vez, prioridad mínima y pocos hilos. Avisa si queda poca RAM. Para equipos justos o si trabajas con otras cosas abiertas.":
      "One AI at a time, lowest priority and few threads. Warns if RAM is low. For modest machines or when you have other things open.",
    "Poca memoria libre ({libre} GB): puede ir lento.": "Low free memory ({libre} GB): it may run slowly.",
    "Poca memoria libre: puede ir lento.": "Low free memory: it may run slowly.",
    "Hasta 3 IAs a la vez según tus núcleos y prioridad baja. Si hay más turnos, esperan en cola.":
      "Up to 3 AIs at once depending on your cores, at low priority. Extra turns wait in a queue.",
    "Sin cola ni prioridad baja ni aviso de memoria. Con varias conversaciones o tareas pesadas puede saturar tu equipo.":
      "No queue, no low priority, no memory warning. With several conversations or heavy tasks it can overload your machine.",
    "Skills fijas": "Pinned skills",
    "Se aplican a todos tus mensajes hasta que las quites. Máximo 8.": "They apply to all your messages until you remove them. Maximum 8.",
    "Añadir skill… (escribe para buscar)": "Add a skill… (type to search)",
    "Apariencia": "Appearance",
    "Se aplica al instante y se recuerda en este navegador.": "Applied instantly and remembered in this browser.",
    "Tema de la interfaz": "Interface theme",
    "Auto": "Auto", "Claro": "Light", "Oscuro": "Dark",
    "Ancho del chat": "Chat width",
    "Estrecho": "Narrow", "Ancho": "Wide", "Completo": "Full",
    "Fuente": "Font",
    "Sistema": "System", "Serif": "Serif", "Monoespaciada": "Monospace",
    "Idioma de la interfaz": "Interface language",
    "Las IAs responden en": "The AIs reply in",
    "Como les escribo": "The language I write in",
    "Asistente de instalación y diagnóstico →": "Setup and diagnostics assistant →",
    "Guardar": "Save",
    // --- ajustes (pantalla 07)
    "Volver al chat": "Back to chat",
    "Volver al chat sin guardar": "Back to chat without saving",
    "Apariencia se aplica al instante · el resto, al pulsar Guardar": "Appearance applies instantly · the rest when you press Save",
    "Tema de interfaz": "Interface theme",
    "Se recuerda en este navegador": "Remembered in this browser",
    "Cuánto ocupa el hilo en pantallas grandes": "How wide the thread is on large screens",
    "Tipografía de los mensajes": "Message typeface",
    "Mono": "Mono",
    "Menús, botones y avisos": "Menus, buttons and notices",
    "Por defecto, en el idioma en que les escribes": "By default, in the language you write in",
    "Recursos del equipo": "Machine resources",
    "Perfil de recursos": "Resource profile",
    "Cuánto cuida Parley tu RAM y tu CPU cuando las IAs trabajan": "How much Parley protects your RAM and CPU while the AIs work",
    "Privacidad": "Privacy",
    "Enviar conversaciones a proveedores externos": "Send conversations to external providers",
    "OpenRouter free y Gemini AI Studio, vía OmniRoute": "OpenRouter free and Gemini AI Studio, via OmniRoute",
    "Solo se envía el texto (sin adjuntos). Se ocultan patrones conocidos de claves, pero no todo lo sensible. El permiso dura esta sesión: al reiniciar Parley se vuelve a desactivar.":
      "Only the text is sent (no attachments). Known key patterns are hidden, but not everything sensitive. The permission lasts this session: it turns off again when Parley restarts.",
    "Asistente y actualizaciones": "Assistant and updates",
    "CLIs y proveedores": "CLIs and providers",
    "Instala, conecta o diagnostica Claude, Gemini, Codex y OmniRoute": "Install, connect or diagnose Claude, Gemini, Codex and OmniRoute",
    "Abrir asistente": "Open assistant",
    "Actualizaciones de Parley": "Parley updates",
    "Comprobar ahora": "Check now",
    "Modelos por defecto": "Default models",
    "Lo mismo que el selector de cada IA en la barra del chat, más versiones anteriores y modelos por ID.": "Same as each AI's picker in the chat bar, plus earlier versions and models by ID.",
    // --- historial
    "Conversaciones": "Conversations",
    "Buscar por título…": "Search by title…",
    "Cerrar": "Close",
    "Cerrar historial": "Close history",
    "Ver solo un proyecto": "Show only one project",
    "⬇ Importar de claude.ai": "⬇ Import from claude.ai",
    "⬇ Exportar todas": "⬇ Export all",
    "Descarga todas las conversaciones en un solo archivo": "Download all conversations in a single file",
    "Descargar todas como…": "Download all as…",
    "Formato para exportar todas las conversaciones": "Format to export all conversations",
    // --- compositor
    "Conversación": "Conversation",
    "Enviar ahora": "Send now",
    "Escribe tu mensaje… (/ skills · Enter envía · Shift+Enter nueva línea)": "Write your message… (/ skills · Enter sends · Shift+Enter new line)",
    "Adjuntar archivos (o arrástralos aquí)": "Attach files (or drag them here)",
    "Adjuntar archivos": "Attach files",
    "Quién responde": "Who replies",
    "Ninguna IA elegida": "No AI selected",
    "Elige al menos una IA para responder.": "Choose at least one AI to reply.",
    "Elige al menos una IA antes de enviar.": "Choose at least one AI before sending.",
    "elige al menos una IA para enviar": "choose at least one AI to send",
    "lista para enviar": "ready to send",
    "listas para enviar": "ready to send",
    "Responden los tres": "All three reply", "Responden los cuatro": "All four reply", "Responden los dos": "Both reply",
    "Claude y Gemini": "Claude and Gemini",
    "Solo Claude": "Claude only", "Solo Gemini": "Gemini only",
    "Solo OpenRouter free": "OpenRouter free only", "Solo Gemini AI Studio": "Gemini AI Studio only",
    "Todos": "Everyone", "Claude + Gemini": "Claude + Gemini", "Los dos": "Both",
    "Modo de trabajo: cómo se reparten el trabajo las IAs": "Work mode: how the AIs share the work",
    "Grafo de la ronda": "Round graph", "Orquestado": "Orchestrated", "Orquestado con auditoría": "Orchestrated with audit",
    "Modo libre": "Free mode", "Ejecutar y revisar": "Run and review", "Consejo (nadie edita)": "Council (nobody edits)",
    "Que conversen entre ellos": "Let them talk to each other",
    "Que cada uno opine sobre lo que dijo el otro": "Let each one comment on what the other said",
    "⏹ Parar": "⏹ Stop",
    "Cortar a la IA que está respondiendo (y que no hable la siguiente)": "Stop the AI that is replying (and don't let the next one speak)",
    "Enviar": "Send",
    "Cambiar el modelo de Claude": "Change Claude's model",
    "Cambiar el modelo de Gemini": "Change Gemini's model",
    "Ajustar razonamiento de OpenRouter free": "Adjust OpenRouter free reasoning",
    "Cambiar modelo de Gemini AI Studio": "Change Gemini AI Studio's model",
    "skills y acciones": "skills and actions",
    "Skills fijas (clic para quitar)": "Pinned skills (click to remove)",
    // --- documento
    "Documento": "Document",
    "Arrastra para cambiar el ancho": "Drag to change the width",
    "Descargar": "Download",
    "Cerrar (Esc)": "Close (Esc)",
    "Vista previa": "Preview",
    "Texto": "Text",
    "Cambios": "Changes",
    // --- frases con variables (las usan los scripts con t())
    "{ia}: llevas el {pct} % de la sesión de 5 h.": "{ia}: you have used {pct} % of the 5 h session.",
    "{ia}: ya usaste el {pct} % del límite semanal.": "{ia}: you have already used {pct} % of the weekly limit.",
    "Se restablece en {cuando}.": "It resets in {cuando}.",
    "Activar avisos del navegador": "Turn on browser notifications",
    "Parley: aviso de uso": "Parley: usage warning",
    "No se pudo guardar: {motivo}": "Could not save: {motivo}",
    "Esa skill no existe.": "That skill does not exist.",
    "Quitar {nombre}": "Remove {nombre}",
    // --- actualizaciones
    "Actualización disponible": "Update available",
    "Ver novedades": "View release notes",
    "Ocultar novedades": "Hide release notes",
    "Actualizar ahora": "Update now",
    "Recargar página": "Reload page",
    "Ocultar aviso (seguirá en Ajustes)": "Dismiss notice (stays in Settings)",
    "Ocultar aviso": "Dismiss notice",
    "Actualizaciones": "Updates",
    "Comprueba si hay una versión nueva de Parley.": "Check if a new version of Parley is available.",
    "Buscar actualizaciones": "Check for updates",
    "Ajustes — Parley {ultima} disponible": "Settings — Parley {ultima} available",
    "Parley {ultima} disponible": "Parley {ultima} available",
    "Actualización de Parley": "Parley update",
    "(tienes {actual})": "(you have {actual})",
    "Comprobando actualizaciones…": "Checking for updates…",
    "Parley {ultima} disponible (tienes {actual}).": "Parley {ultima} available (you have {actual}).",
    "Parley {ultima} disponible.": "Parley {ultima} available.",
    "Tienes la última versión (Parley {actual}).": "You are on the latest version (Parley {actual}).",
    "Parley {actual} · No se pudo comprobar: {motivo}": "Parley {actual} · Could not check: {motivo}",
    "No se pudo comprobar: {motivo}": "Could not check: {motivo}",
    "Descargando y verificando actualización…": "Downloading and verifying update…",
    "Actualizado a Parley {version}. Reiniciando el servidor…": "Updated to Parley {version}. Restarting server…",
    "El reinicio está tardando más de lo normal. Recarga la página o vuelve a abrir Parley.":
      "Restart is taking longer than expected. Reload the page or reopen Parley.",
    "No se pudo actualizar: {motivo}": "Could not update: {motivo}",
    // --- carpetas de skills
    "Carpetas de skills": "Skill folders",
    "Organiza tus skills por temas para encontrarlas rápido en el menú «/». No mueve archivos del disco.":
      "Organise your skills by topic to find them quickly in the “/” menu. Does not move files on disk.",
    "Nombre de la nueva carpeta de skills": "New skill folder name",
    "Nueva carpeta… (ej. Diseño, Código)": "New folder… (e.g. Design, Code)",
    "Crear": "Create",
    "Todavía no has creado carpetas.": "You have not created any folders yet.",
    "El nombre de la carpeta debe tener entre 1 y {max} caracteres.":
      "Folder name must be between 1 and {max} characters.",
    "El nombre de la carpeta contiene caracteres no válidos.": "The folder name contains invalid characters.",
    "Ya existe una carpeta con ese nombre.": "A folder with that name already exists.",
    "Puedes crear como máximo {max} carpetas.": "You can create at most {max} folders.",
    "Nuevo nombre de la carpeta": "New folder name",
    "Guardar nombre": "Save name",
    "Cancelar": "Cancel",
    "Renombrar carpeta {nombre}": "Rename folder {nombre}",
    "Eliminar carpeta {nombre}": "Delete folder {nombre}",
    "Añadir skill…": "Add skill…",
    "Añadir skill a {nombre}": "Add skill to {nombre}",
    // --- micrófono y dictado
    "Dictar por micrófono": "Dictate with microphone",
    "Detener dictado": "Stop dictation",
    "Elegir micrófono": "Choose microphone",
    "Selector de micrófono": "Microphone selector",
    "Micrófono": "Microphone",
    "Predeterminado del sistema": "System default",
    "Micrófono {n}": "Microphone {n}",
    "Tu navegador no permite listar micrófonos.": "Your browser does not allow listing microphones.",
    "No se detectó ningún micrófono.": "No microphone detected.",
    "Lista actualizada": "List updated",
    "No se pudieron listar los micrófonos.": "Could not list microphones.",
    "Micrófono guardado": "Microphone saved",
    "Micrófono anterior no disponible; usando predeterminado.":
      "Previous microphone unavailable; using default.",
    "Permiso de micrófono denegado.": "Microphone permission denied.",
    "No se encontró ningún micrófono disponible.": "No available microphone found.",
    "No se detectó voz.": "No speech detected.",
    "Error de red en el reconocimiento de voz.": "Speech recognition network error.",
    "No se pudo iniciar el dictado.": "Could not start dictation.",
    "Tu navegador no soporta dictado por voz (Web Speech API).":
      "Your browser does not support voice dictation (Web Speech API).",
    "Escuchando…": "Listening…",
    "Creado": "Created",
    "Copiar contenido": "Copy content",
    "Cerrar panel de documento": "Close document panel",
    "Modo del documento": "Document view",
    "Modificado": "Modified",
    "Adjunto": "Attached",
    "Archivo": "File",
    "Abierto en el panel": "Shown in the panel",
    "Abrir en el panel": "Open in the panel",
    "línea": "line",
    "líneas": "lines",
    "No hay vista previa de este tipo de archivo. Puedes descargarlo con el botón inferior.": "There is no preview for this file type. You can download it with the button below.",
    "Este archivo no es de texto.": "This file is not text.",
    "Sin cambios de texto.": "No text changes.",
    "No hay versión anterior para comparar (archivo nuevo o demasiado grande).": "There is no earlier version to compare (new or too large a file).",
    "Copiar": "Copy",
    "Copiado": "Copied",
    "No se pudo copiar al portapapeles": "Could not copy to the clipboard",
    "Cargando…": "Loading…",
    "No se pudo abrir.": "Could not open it.",
    // --- identidad agnóstica, registro dinámico de IAs y pantalla 22
    "De pago": "Paid",
    "Gratuita": "Free",
    "Sin datos de uso": "No usage data",
    "Sin datos": "No data",
    "% de cuota": "% quota",
    "Tokens": "Tokens",
    "Disponible": "Available",
    "No disponible": "Unavailable",
    "Cuota baja": "Low quota",
    "Sin tope %": "No % cap",
    "Esta IA no informa datos de uso.": "This AI does not report usage data.",
    "IAs conectadas": "Connected AIs",
    "Agregar IA": "Add AI",
    "+ Agregar IA": "+ Add AI",
    "Editar IA": "Edit AI",
    "Buscar IA o comando…": "Search AI or command…",
    "Activar {nombre}": "Enable {nombre}",
    "Desactivar {nombre}": "Disable {nombre}",
    "Editar {nombre}": "Edit {nombre}",
    "Editar": "Edit",
    "Quitar": "Remove",
    "Activa": "Enabled",
    "Inactiva": "Disabled",
    "Integrada": "Built-in",
    "Personalizada": "Custom",
    "Solo texto": "Text only",
    "{total} conectadas · {activas} activas": "{total} connected · {activas} enabled",
    "{n} de {total} IAs": "{n} of {total} AIs",
    "+{n} disponibles": "+{n} available",
    "¿Quitar «{nombre}» de Parley?": "Remove “{nombre}” from Parley?",
    "IA añadida.": "AI added.",
    "IA actualizada.": "AI updated.",
    "IA eliminada.": "AI removed.",
    "No se pudo guardar la IA: {motivo}": "Could not save the AI: {motivo}",
    "No se pudo quitar la IA: {motivo}": "Could not remove the AI: {motivo}",
    "Conecta cualquier IA que funcione desde una terminal (CLI).":
      "Connect any AI that runs from a terminal (CLI).",
    "Actualiza el nombre, el color o el comando CLI de esta IA.":
      "Update this AI's name, colour or CLI command.",
    "Nombre visible": "Display name",
    "Ej. Ollama local": "e.g. Local Ollama",
    "Editable en cualquier momento; la inicial se toma de aquí.":
      "Editable at any time; the initial is taken from here.",
    "Color": "Colour",
    "Color del monograma": "Monogram colour",
    "Comando de la terminal": "Terminal command",
    "Usa {prompt} o entrada estándar": "Use {prompt} or standard input",
    "Cómo recibe el mensaje": "How it receives the message",
    "Como argumento ({prompt})": "As an argument ({prompt})",
    "Entrada estándar (stdin)": "Standard input (stdin)",
    "Probar comando": "Test command",
    "Probando comando…": "Testing command…",
    "El mensaje se pasa como un argumento aparte, nunca se interpreta como comando.":
      "The message is passed as a separate argument and is never interpreted as a command.",
    "El comando se ejecuta con tus permisos de usuario fuera del sandbox.":
      "The command runs with your user permissions outside the sandbox.",
    "Tipo de plan": "Plan type",
    "Etiqueta informativa; ambas funcionan igual.": "Informational label; both work the same.",
    "Métricas de uso: si esta IA no informa cuota ni tokens, aparecerá como «Sin datos de uso» sin afectar al chat.":
      "Usage metrics: if this AI does not report quota or tokens, it will show as “No usage data” without affecting the chat.",
    "Guardar IA": "Save AI",
    "Guardar cambios": "Save changes",
    "Comando válido · respuesta recibida": "Valid command · reply received",
    "Falta el nombre de la IA.": "AI name is required.",
    "Falta el comando de la terminal.": "Terminal command is required.",
    "Cambiar el modelo de {nombre}": "Change {nombre}'s model",
    "ID de otro modelo de {nombre}": "Custom {nombre} model ID",
    "Solo {nombre}": "{nombre} only",
    "Responden {n} IAs": "{n} AIs reply",
    "Instala, conecta o diagnostica tus IAs y el entorno":
      "Install, connect or diagnose your AIs and environment",
    "Las IAs configuradas ven toda mi carpeta de usuario":
      "Configured AIs can see my whole user folder",
    "CLIs externas de solo texto": "External text-only CLIs",

    // --- Modo Estudiante (estudio.js)
    "Modo Estudiante": "Study Mode",
    "Rutas": "Paths",
    "Rutas guardadas": "Saved paths",
    "Aún no hay rutas. Crea la primera arriba.": "No paths yet. Create the first one above.",
    "Carpeta": "Folder",
    "Elige una carpeta…": "Choose a folder…",
    "No encuentro carpetas": "No folders found",
    "IA que arma el temario": "AI that builds the syllabus",
    "La IA lee los archivos de la carpeta (solo lectura) y gasta cupo de su plan. Las citas las copia Parley, no la IA.":
      "The AI reads the folder's files (read-only) and uses its plan's allowance. Quotes are copied by Parley, not by the AI.",
    "Crear ruta de estudio": "Create study path",
    "Preparando…": "Preparing…",
    "Parar": "Stop",
    "Leyendo la carpeta…": "Reading the folder…",
    "La IA está armando el temario ({cobertura})…": "The AI is building the syllabus ({cobertura})…",
    "No se pudo parar: {error}": "Could not stop: {error}",
    "lecciones": "lessons",
    "Leídos {leidos} de {total} archivos": "Read {leidos} of {total} files",
    "{n} recortados": "{n} truncated",
    "El temario solo se apoya en lo que la IA vio.": "The syllabus is based only on what the AI saw.",
    "Cobertura desconocida (ruta creada antes del aviso).": "Coverage unknown (path created before this notice).",
  };

  const norm = s => s.replace(/\s+/g, " ").trim();
  let idioma = "es";
  try { idioma = localStorage.getItem("idioma") === "en" ? "en" : "es"; } catch { /* sin almacenamiento: español */ }

  function plantilla(texto, vars) {
    return vars ? texto.replace(/\{(\w+)\}/g, (m, k) => (k in vars ? vars[k] : m)) : texto;
  }
  // t("frase en español {x}", { x }) → la frase en el idioma elegido.
  function t(es, vars) {
    return plantilla(idioma === "en" && EN[es] ? EN[es] : es, vars);
  }

  // --- traducción del DOM (solo en inglés)
  // contenido del usuario o de las IAs: no se traduce. El Modo Estudiante traduce su interfaz con t()
  // y muestra lecciones y nombres de carpeta, que no deben cambiar aunque coincidan con una clave.
  const ZONAS = "#chat, #doc-cuerpo, #hist-lista, #estudio-cuerpo, #estudio-titulo";
  const SIN_TEXTO = "script, style, textarea";           // su texto no es de interfaz (pero sí sus atributos)
  const ATRIBUTOS = ["title", "placeholder", "aria-label"];

  function traducirTexto(nodo) {
    const original = nodo.nodeValue;
    const clave = norm(original);
    const ingles = clave && EN[clave];
    if (!ingles) return;
    const nuevo = original.replace(original.trim(), ingles);   // conserva espacios de los bordes
    if (nuevo !== original) nodo.nodeValue = nuevo;
  }
  function traducirAtributos(el) {
    for (const a of ATRIBUTOS) {
      const v = el.getAttribute(a);
      const ingles = v && EN[norm(v)];
      if (ingles && ingles !== v) el.setAttribute(a, ingles);
    }
  }
  const textoTraducible = n => n.parentElement && !n.parentElement.closest(ZONAS + ", " + SIN_TEXTO);
  function recorrer(raizNodo) {
    if (raizNodo.nodeType === Node.TEXT_NODE) {
      if (textoTraducible(raizNodo)) traducirTexto(raizNodo);
      return;
    }
    if (raizNodo.nodeType !== Node.ELEMENT_NODE || raizNodo.closest(ZONAS)) return;
    traducirAtributos(raizNodo);
    const it = document.createTreeWalker(raizNodo, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT);
    for (let n = it.nextNode(); n; n = it.nextNode()) {
      if (n.nodeType === Node.TEXT_NODE) { if (textoTraducible(n)) traducirTexto(n); }
      else traducirAtributos(n);
    }
  }

  function activarIngles() {
    document.documentElement.lang = "en";
    recorrer(document.body);
    new MutationObserver(lista => {
      for (const m of lista) {
        if (m.type === "childList") m.addedNodes.forEach(recorrer);
        else if (m.type === "characterData") recorrer(m.target);
        else if (m.type === "attributes") recorrer(m.target);
      }
    }).observe(document.body, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ATRIBUTOS });
  }

  function fijarIdioma(nuevo) {
    nuevo = nuevo === "en" ? "en" : "es";
    if (nuevo === idioma) return;
    try { localStorage.setItem("idioma", nuevo); } catch { /* sin almacenamiento: no se podrá recordar */ }
    location.reload();
  }

  const api = { t, EN, norm, idioma: () => idioma, fijarIdioma };
  if (typeof module !== "undefined" && module.exports) { module.exports = api; return; }
  raiz.t = t;
  raiz.Idioma = api;
  if (idioma === "en") {
    if (document.body) activarIngles();
    else document.addEventListener("DOMContentLoaded", activarIngles);
  }
})(typeof window !== "undefined" ? window : globalThis);
