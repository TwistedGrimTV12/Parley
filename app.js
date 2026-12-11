const $ = id => document.getElementById(id);

// ---------- tema (Auto / Claro / Oscuro, persistido en localStorage y aplicado en <html data-tema>) ----------
const TEMAS = ["auto", "claro", "oscuro"];
let TEMA = "auto";
function leerTemaGuardado() {
  try {
    const t = localStorage.getItem("tema");
    return TEMAS.includes(t) ? t : "auto";
  } catch { return "auto"; }
}
function aplicarTema(modo, guardar = true) {
  TEMA = TEMAS.includes(modo) ? modo : "auto";
  document.documentElement.dataset.tema = TEMA;
  if (guardar) { try { localStorage.setItem("tema", TEMA); } catch {} }
  document.querySelectorAll("[data-tema-opcion]").forEach(btn => {
    const activo = btn.dataset.temaOpcion === TEMA;
    btn.classList.toggle("activo", activo);
    btn.setAttribute("aria-pressed", String(activo));
  });
}
function rotarTema() {
  aplicarTema(TEMAS[(TEMAS.indexOf(TEMA) + 1) % TEMAS.length]);
}
aplicarTema(leerTemaGuardado(), false);
document.querySelectorAll("[data-tema-opcion]").forEach(btn => {
  btn.addEventListener("click", () => aplicarTema(btn.dataset.temaOpcion));
});

// Clave de esta sesión: el servidor la pone en la página y rechaza cualquier petición sin ella.
// Así otra web abierta en el navegador no puede mandar mensajes ni cambiar los permisos.
const CLAVE = { "X-Chat-Token": document.querySelector('meta[name="chat-token"]').content };
const chat = $("chat"), texto = $("texto");
// Conversación de ESTA ventana (null = nueva: se crea con el primer mensaje). Cada ventana tiene la suya
// y la manda en cada petición; se recuerda en sessionStorage (por ventana) para que recargar no la pierda.
let CONV = null;
let navegacion = 0;   // sube con cada navegación (abrir, nueva, borrar): una operación lenta la compara para saber si sigue vigente (también A → B → A)
function fijarConv(id) {
  navegacion++;
  const cambio = CONV !== (id || null);
  CONV = id || null;
  if (cambio) {
    document.dispatchEvent(new CustomEvent("parley:conv", { detail: { skills: [] } }));
    pintarRecientes();
  }
  try { CONV ? sessionStorage.setItem("conv", CONV) : sessionStorage.removeItem("conv"); } catch {}
}
let pendientes = [];   // adjuntos subidos que aún no se enviaron: [{nombre, imagen}]
const MAX_ADJUNTO = 200 * 1024 * 1024;   // igual que en servidor.py
const nombreVisible = n => n.replace(/^\d+_/, "");   // sin el prefijo numérico que pone el servidor
function fmtBytes(b) {
  if (b < 1024) return b + " B";
  if (b < 1024 * 1024) return (b / 1024).toFixed(b < 10240 ? 1 : 0) + " KB";
  return (b / 1024 / 1024).toFixed(b < 10 * 1024 * 1024 ? 1 : 0) + " MB";
}
function iconoArchivo(n) {
  const e = (n.split(".").pop() || "").toLowerCase();
  if (e === "pdf") return "📕";
  if (["zip", "rar", "7z", "tar", "gz", "xz", "zst"].includes(e)) return "🗜️";
  if (["mp4", "mkv", "webm", "mov", "avi"].includes(e)) return "🎞️";
  if (["mp3", "wav", "ogg", "flac", "m4a", "opus"].includes(e)) return "🎵";
  if (["xls", "xlsx", "ods", "csv"].includes(e)) return "📊";
  if (["doc", "docx", "odt", "rtf", "txt", "md"].includes(e)) return "📝";
  if (["ppt", "pptx", "odp"].includes(e)) return "📽️";
  return "📄";
}
// Enlace a un adjunto que no es imagen: al hacer clic abre la vista previa en el panel; con Ctrl/clic medio descarga.
function enlaceArchivo(n) {
  const a = document.createElement("a"); a.className = "archivo";
  a.href = "/adjuntos/" + encodeURIComponent(n); a.download = nombreVisible(n);
  a.title = window.abrirDocumento ? "Abrir vista previa (clic derecho para descargar)" : "Descargar";
  const i = document.createElement("span"); i.className = "archivo-icono"; i.textContent = iconoArchivo(n);
  const t = document.createElement("span"); t.className = "archivo-nombre"; t.textContent = nombreVisible(n);
  a.append(i, t);
  a.onclick = e => {
    if (!window.abrirDocumento || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey || e.button !== 0) return;
    e.preventDefault();
    window.abrirDocumento({ ruta: "adjuntos/" + n, nombre: nombreVisible(n), estado: "adjunto" });
  };
  return a;
}

// ---------- toasts (avisos temporales que no ensucian el chat) ----------
// `accion` (opcional) = { texto, ejecutar }: añade un botón que cierra el aviso y ejecuta la acción.
function mostrarToast(mensaje, tipo = "aviso", duracion = 4500, accion = null) {
  let cont = $("toasts");
  if (!cont) {
    cont = document.createElement("div");
    cont.id = "toasts";
    cont.setAttribute("aria-live", "polite");
    cont.setAttribute("aria-atomic", "false");
    document.body.append(cont);
  }
  while (cont.children.length >= 4) cont.firstElementChild.remove();
  const el = document.createElement("div");
  el.className = `toast toast-${tipo}`;
  el.setAttribute("role", tipo === "error" ? "alert" : "status");
  const txt = document.createElement("span");
  txt.className = "toast-texto";
  txt.textContent = mensaje;
  const cerrarBtn = document.createElement("button");
  cerrarBtn.type = "button";
  cerrarBtn.className = "toast-cerrar";
  cerrarBtn.title = "Cerrar aviso";
  cerrarBtn.setAttribute("aria-label", "Cerrar aviso");
  cerrarBtn.textContent = "✕";
  el.append(txt);
  let btnAccion = null;
  if (accion && accion.texto) {
    btnAccion = document.createElement("button");
    btnAccion.type = "button";
    btnAccion.className = "toast-accion";
    btnAccion.textContent = accion.texto;
    el.append(btnAccion);
  }
  el.append(cerrarBtn);
  cont.append(el);
  let cerrado = false;
  let timer = null;
  const cerrar = () => {
    if (cerrado) return;
    cerrado = true;
    clearTimeout(timer);
    el.classList.add("saliendo");
    setTimeout(() => el.remove(), 180);
  };
  cerrarBtn.onclick = cerrar;
  if (btnAccion) btnAccion.onclick = () => { cerrar(); accion.ejecutar(); };
  if (duracion > 0) timer = setTimeout(cerrar, duracion);
  return cerrar;
}
let SKILLS = [];       // [{nombre, descripcion}] que manda el servidor
let SKILLS_CARPETAS = {};
document.addEventListener("parley:skills-carpetas", e => {
  SKILLS_CARPETAS = (e.detail && typeof e.detail === "object" && !Array.isArray(e.detail)) ? e.detail : {};
});

// ---------- markdown sencillo (escapa el HTML antes de formatear) ----------
const esc = s => s.replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
function enLinea(s) {
  return s.split(/(`[^`]+`)/).map((parte, i) => {
    if (i % 2) return `<code>${esc(parte.slice(1, -1))}</code>`;
    return esc(parte)
      .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
      .replace(/(^|[^*\w])\*([^*\s][^*]*?)\*(?!\w)/g, "$1<em>$2</em>")
      .replace(/\[([^\]]+)\]\((https?:[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>');
  }).join("");
}
const RE_LISTA = /^\s*([-*•]|\d+[.)])\s+/;
const esTabla = (l, sig) => /^\s*\|.*\|\s*$/.test(l) && sig !== undefined && /^\s*\|?\s*:?-{2,}/.test(sig);
const esBloque = (l, sig) => /^```/.test(l) || /^#{1,4}\s/.test(l) || RE_LISTA.test(l) || /^\s*>/.test(l)
  || /^\s*(-{3,}|\*{3,})\s*$/.test(l) || esTabla(l, sig);

function markdown(t) {
  const L = t.split("\n"), out = [];
  let i = 0, m;
  while (i < L.length) {
    const l = L[i];
    if (!l.trim()) { i++; continue; }
    if (/^```/.test(l)) {
      const lang = l.slice(3).trim(), buf = [];
      i++;
      while (i < L.length && !/^```/.test(L[i])) buf.push(L[i++]);
      i++;
      out.push(`<pre data-lang="${esc(lang)}"><button class="copiar-codigo" title="Copiar código">Copiar</button><code>${esc(buf.join("\n"))}</code></pre>`);
    } else if (esTabla(l, L[i + 1])) {
      const fila = x => x.trim().replace(/^\||\|$/g, "").split("|").map(c => enLinea(c.trim()));
      const cab = fila(l), filas = [];
      i += 2;
      while (i < L.length && /^\s*\|/.test(L[i])) filas.push(fila(L[i++]));
      out.push(`<div class="tabla"><table><thead><tr>${cab.map(c => `<th>${c}</th>`).join("")}</tr></thead><tbody>`
        + filas.map(f => `<tr>${f.map(c => `<td>${c}</td>`).join("")}</tr>`).join("") + "</tbody></table></div>");
    } else if ((m = l.match(/^(#{1,4})\s+(.*)/))) {
      const n = m[1].length + 2;
      out.push(`<h${n}>${enLinea(m[2])}</h${n}>`); i++;
    } else if (/^\s*(-{3,}|\*{3,})\s*$/.test(l)) {
      out.push("<hr>"); i++;
    } else if (/^\s*>/.test(l)) {
      const buf = [];
      while (i < L.length && /^\s*>/.test(L[i])) buf.push(L[i++].replace(/^\s*>\s?/, ""));
      out.push(`<blockquote>${markdown(buf.join("\n"))}</blockquote>`);
    } else if (RE_LISTA.test(l)) {
      const ordenada = /^\s*\d/.test(l), inicio = parseInt(l.trim()) || 1, items = [];
      while (i < L.length && RE_LISTA.test(L[i])) {
        let item = L[i++].replace(RE_LISTA, "");
        while (i < L.length && /^\s{2,}\S/.test(L[i]) && !RE_LISTA.test(L[i])) item += "\n" + L[i++].trim();
        items.push(enLinea(item).replace(/\n/g, "<br>"));
      }
      out.push(ordenada ? `<ol start="${inicio}">` : "<ul>");
      out.push(items.map(x => `<li>${x}</li>`).join(""), ordenada ? "</ol>" : "</ul>");
    } else {
      const buf = [];
      while (i < L.length && L[i].trim() && !esBloque(L[i], L[i + 1])) buf.push(L[i++]);
      out.push(`<p>${buf.map(enLinea).join("<br>")}</p>`);
    }
  }
  return out.join("");
}

// ---------- burbujas ----------
const cercaDelFinal = () => chat.scrollHeight - chat.scrollTop - chat.clientHeight < 140;
function bajar(forzar) { if (forzar || cercaDelFinal()) chat.scrollTop = chat.scrollHeight; }

// Todas las /skills escritas en cualquier parte del mensaje (igual que en el servidor).
function skillsInvocadas(t) {
  const corto = n => n.toLowerCase().split(":").pop(), vistas = [];
  for (const m of t.matchAll(/(?:^|\s)\/([\w:.\-]+)/g)) {
    const s = SKILLS.find(x => corto(x.nombre) === corto(m[1]));
    if (s && !vistas.includes(s.nombre)) vistas.push(s.nombre);
  }
  return vistas;
}

// Logos oficiales (iconos/ias/, con su origen en ORIGEN.md). Rutas fijas: nunca se arman con datos de fuera.
const LOGO_IA = {
  claude: "/iconos/ias/claude.svg",
  gemini: "/iconos/ias/gemini.svg",
  codex: "/iconos/ias/codex.svg",
  deepseek: "/iconos/ias/openrouter.svg",
  aistudio: "/iconos/ias/aistudio.svg",
};
const logoIA = ia => LOGO_IA[ia] ? `<img class="logo-ia" src="${LOGO_IA[ia]}" alt="" width="16" height="16">` : "";
const ETIQUETA_ROL = { planificador: "Planifica", constructor: "Ejecuta tarea", auditor: "Audita", ejecutor: "Ejecuta", revisor: "Revisa", consejero: "Aconseja", sintesis: "Resume", integrador: "Integra" };
const AVATAR_DE_AUTOR = {
  "Tú": "/iconos/ias/tu.svg",
  Claude: LOGO_IA.claude,
  Gemini: LOGO_IA.gemini,
  Codex: LOGO_IA.codex,
  "OpenRouter free": LOGO_IA.deepseek,
  "Gemini AI Studio": LOGO_IA.aistudio,
};
function crearAvatar(autor, rol) {
  const av = document.createElement("span"); av.className = "avatar";
  const img = document.createElement("img");
  img.src = Object.hasOwn(AVATAR_DE_AUTOR, autor) && AVATAR_DE_AUTOR[autor] || "/iconos/ias/sistema.svg"; img.alt = ""; img.width = 20; img.height = 20;
  av.append(img);
  if (ETIQUETA_ROL[rol]) av.dataset.rol = rol;   // el CSS dibuja el anillo; el texto del rol va aparte
  return av;
}
// El planificador de Colmena y el coordinador de Delegar responden con un array JSON; se enseña como tarjeta de tareas.
function planComoTarjeta(raw, rechazado = false) {
  const t = typeof raw === "string" ? raw.trim() : "";
  if (!t.startsWith("[")) return null;
  let plan;
  try { plan = JSON.parse(t); } catch { return t.length < 32000 ? '<p class="plan-pendiente">Preparando el plan de tareas…</p>' : null; }
  if (!Array.isArray(plan) || !plan.length || plan.some(x => !x || typeof x.tarea !== "string")) return null;
  const items = plan.map((x, i) => {
    const deps = Array.isArray(x.depende_de) ? x.depende_de.filter(Number.isInteger) : [];
    const dep = deps.length ? `<span class="plan-dep">tras ${deps.map(d => "tarea " + d).join(" y ")}</span>` : '<span class="plan-dep">sin dependencias</span>';
    const depto = typeof x.departamento === "string" && x.departamento ? `<span class="plan-depto">${esc(x.departamento)}</span>` : "";
    return `<li class="plan-tarea"><div class="plan-cab"><strong>Tarea ${i + 1}</strong>${depto}${dep}</div><div class="plan-texto">${esc(x.tarea)}</div></li>`;
  }).join("");
  return `<div class="plan-tarjeta${rechazado ? " rechazado" : ""}"><div class="plan-titulo">Plan · ${plan.length} ${plan.length === 1 ? "tarea" : "tareas"}${rechazado ? " · rechazado" : ""}</div><ol>${items}</ol></div>`;
}
function burbuja(autor, contenido = "", { modelo = "", chips = [], imagenes = [], archivos = [], razonamiento = "", segundos = null, documentos = [], rol = "", ia = null, plan_rechazado = false } = {}) {
  const esIA = autor !== "Tú";
  const div = document.createElement("div");
  div.className = `msg ${autor.replace(/\s+/g, "-")}`;
  div.dataset.autor = autor;
  const id = ia || idDeAutor(autor);
  const ficha = fichaIa(id);
  if (id && TODAS_IAS.includes(id)) div.dataset.ia = id;
  if (ficha) div.dataset.iaColor = ficha.color;
  const cab = document.createElement("div"); cab.className = "cabecera-msg";
  const avatar = crearAvatar(autor, rol);
  if (esIA && autor !== "Sistema") {
    avatar.classList.add("mono-wrap");
    avatar.replaceChildren(monograma(ficha, autor));
  }
  const a = document.createElement("span"); a.className = "autor"; a.textContent = autor;
  const m = document.createElement("span"); m.className = "modelo";
  ponerEtiqueta(m, modelo, modelo.startsWith("✓"));
  cab.append(avatar, a);
  if (ETIQUETA_ROL[rol]) {
    const r = document.createElement("span"); r.className = "rol-ia"; r.textContent = ETIQUETA_ROL[rol];
    r.title = "Rol de esta IA en el modo de trabajo"; cab.append(r);
  }
  cab.append(m);
  let dur = null;
  if (esIA) {
    dur = document.createElement("span"); dur.className = "duracion"; dur.hidden = true;
    cab.append(dur);
  }
  const ponerDuracion = seg => {
    if (!dur) return;
    if (seg !== null && seg !== undefined && seg !== "" && Number.isFinite(Number(seg))) {
      div.dataset.segundos = String(Number(seg));
    }
    const txt = fmtDuracion(seg);
    dur.hidden = !txt;
    dur.textContent = txt ? "⏱ " + txt : "";
    dur.title = txt ? `Duración de esta respuesta: ${txt}` : "";
  };
  ponerDuracion(segundos);
  let raw = contenido, acciones = null;
  if (esIA) {
    acciones = document.createElement("div"); acciones.className = "msg-acciones";
    const copiar = document.createElement("button");
    copiar.className = "msg-accion-btn copiar-msg"; copiar.type = "button";
    copiar.title = copiar.dataset.titulo = "Copiar mensaje"; copiar.setAttribute("aria-label", "Copiar mensaje");
    copiar.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15V5a2 2 0 0 1 2-2h8"/></svg>';
    copiar.onclick = () => copiarTexto(raw, copiar);
    acciones.append(copiar);
  }
  const ch = document.createElement("div"); ch.className = "chips";
  let rz = null, rzCuerpo = null, rzMeta = null, rawRazon = "", razonPensando = false;
  if (esIA) {
    rz = document.createElement("details"); rz.className = "razonamiento"; rz.hidden = true;
    const sum = document.createElement("summary");
    sum.innerHTML = '💭 Razonamiento <span class="razon-meta"></span>';
    rzMeta = sum.querySelector(".razon-meta");
    rzCuerpo = document.createElement("div"); rzCuerpo.className = "razon-cuerpo";
    rz.append(sum, rzCuerpo);
  }
  const c = document.createElement("div"); c.className = "contenido" + (esIA ? " md" : "");
  const im = document.createElement("div"); im.className = "imagenes";
  const docs = document.createElement("div"); docs.className = "documentos"; docs.hidden = true;
  div.append(cab, ch, ...(rz ? [rz] : []), c, im, docs, ...(acciones ? [acciones] : []));
  let rafId = null, sucioTexto = false, sucioRazon = false;
  const pintarRazon = () => {
    if (!rz) return;
    rz.hidden = !rawRazon;
    rz.classList.toggle("pensando", razonPensando);
    rzCuerpo.textContent = rawRazon;
    rzMeta.textContent = !rawRazon ? "" : razonPensando ? "· pensando…" : `· ${fmtTok(rawRazon.length)} car.`;
    sucioRazon = false;
  };
  const pintarTexto = () => {
    marcarPregunta(div, raw);
    const esErr = esIA && typeof raw === "string" && raw.startsWith("⚠️");
    div.dataset.esError = esErr ? "1" : "";
    div.classList.toggle("con-error", esErr);
    if (!esIA) c.textContent = raw;
    else {
      const tarjeta = (rol === "planificador" || rol === "coordinador") ? planComoTarjeta(raw, plan_rechazado) : null;
      c.innerHTML = tarjeta ?? markdown(sinOpciones(raw));
      ponerEncuesta(div, tarjeta ? "" : raw);
    }
    sucioTexto = false;
  };
  const volcar = () => {
    if (rafId) { cancelAnimationFrame(rafId); rafId = null; }
    if (!sucioRazon && !sucioTexto) return;
    const estabaAbajo = cercaDelFinal();
    if (sucioRazon) pintarRazon();
    if (sucioTexto) pintarTexto();
    if (estabaAbajo) bajar(true);
  };
  const programarPintado = () => { if (!rafId) rafId = requestAnimationFrame(volcar); };
  const ponerRazonamiento = (t, pensando = false) => {
    if (!rz) return;
    rawRazon = t || "";
    razonPensando = pensando;
    pintarRazon();
  };
  const poner = t => {
    raw = t;
    if (rafId && !sucioRazon) { cancelAnimationFrame(rafId); rafId = null; }
    pintarTexto();
  };
  ponerRazonamiento(razonamiento, false);
  poner(contenido);
  if (!esIA) skillsInvocadas(contenido).forEach(s => chip(ch, "skill", s));
  chips.forEach(x => chip(ch, x.tipo, x.v));
  const ponerImagenes = lista => (lista || []).forEach(n => {
    const src = "/adjuntos/" + encodeURIComponent(n);
    const i = document.createElement("img"); i.src = src; i.title = "Abrir en grande";
    i.alt = "Imagen adjunta: " + n.replace(/^\d+_/, ""); i.loading = "lazy";
    i.tabIndex = 0; i.setAttribute("role", "button");
    const abrir = () => window.open(src, "_blank", "noopener");
    i.onclick = abrir;
    i.onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); abrir(); } };
    if (!esIA) return im.append(i);
    const f = document.createElement("figure"); f.className = "img-ia";
    const d = document.createElement("a"); d.className = "descargar"; d.href = src;
    d.download = n.replace(/^\d+_/, ""); d.textContent = "⬇ Descargar";
    f.append(i, d); im.append(f);
  });
  ponerImagenes(imagenes);
  (archivos || []).forEach(n => im.append(enlaceArchivo(n)));
  const ponerDocumentos = lista => window.ponerDocumentosEn(docs, lista);
  ponerDocumentos(documentos);
  $("bienvenida-chat")?.remove();
  chat.append(div); actualizarReintentos(); bajar(true);
  return {
    div, chips: ch, modelo: m, poner, ponerImagenes, ponerDocumentos, ponerDuracion, volcar,
    agregar: t => { raw += t; sucioTexto = true; programarPintado(); },
    texto: () => raw,
    agregarRazonamiento: t => { if (!rz) return; rawRazon += t; razonPensando = true; sucioRazon = true; programarPintado(); },
    cerrarRazonamiento: () => { if (!rz || (!razonPensando && !sucioRazon)) return; razonPensando = false; pintarRazon(); },
  };
}

// Etiqueta del modelo en cada mensaje: con ✓ si la propia IA confirmó qué modelo usó.
function ponerEtiqueta(el, texto, real) {
  el.textContent = texto || "";
  el.classList.toggle("confirmado", !!real);
  el.title = !texto ? "" : real ? "Modelo confirmado por la propia IA al responder"
    : "Modelo que elegiste en Ajustes (esta IA no informa cuál usó)";
}

function chip(contenedor, tipo, valor) {
  const s = document.createElement("span");
  s.className = `chip ${tipo}`;
  s.textContent = (tipo === "skill" ? "🧩 " : "🔧 ") + valor;
  contenedor.append(s);
}

function marcarPregunta(div, t) { div.classList.toggle("pregunta", t.trim().startsWith("❓")); }

// ---------- preguntas con opciones (como en Claude web) ----------
// Formato que escriben las IAs: "❓ pregunta" y debajo, cada opción en su línea "🔘 Etiqueta — explicación".
// Con varias preguntas (❓ + sus 🔘, hasta 3) sale un asistente paso a paso con «Omitir» y «←»; al
// terminar se manda todo junto en un solo mensaje. Con una sola, son botones como siempre.
const RE_OPCION = /^[ \t]*(?:[-*+]|\d+[.)])?[ \t]*🔘[ \t]*(.+?)[ \t]*$/u;
const RE_PREGUNTA = /^[ \t]*(?:[-*+]|\d+[.)])?[ \t]*(?:\*\*)?❓[ \t]*(.+?)[ \t]*$/u;
function separarOpcion(s) {
  const limpio = s.replace(/\*\*/g, "").trim();
  const m = limpio.match(/^(.{1,70}?)[ \t]+[—–][ \t]+(.+)$/u);
  return m ? { etq: m[1].trim(), desc: m[2].trim() } : { etq: limpio, desc: "" };
}
function preguntasDe(t) {
  const qs = []; let actual = null;
  for (const linea of t.split("\n")) {
    const o = linea.match(RE_OPCION);
    if (o) {
      const op = separarOpcion(o[1]);
      if (!op.etq) continue;
      if (!actual) { actual = { texto: "", opciones: [], linea: null }; qs.push(actual); }
      if (actual.opciones.length < 8) actual.opciones.push(op);
      continue;
    }
    const p = linea.match(RE_PREGUNTA);
    if (p) { actual = { texto: p[1].replace(/\*\*/g, "").trim(), opciones: [], linea }; qs.push(actual); }
  }
  return qs.filter(q => q.opciones.length).slice(0, 3);
}
const opcionesDe = t => preguntasDe(t).flatMap(q => q.opciones.map(o => o.etq));
// Quita del texto las líneas 🔘 (y, con varias preguntas, también sus ❓: el asistente las muestra).
function sinOpciones(t) {
  const qs = preguntasDe(t);
  if (!qs.length) return t;
  const propias = new Set(qs.filter(q => qs.length > 1 && q.linea).map(q => q.linea));
  return t.split("\n").filter(l => !RE_OPCION.test(l) && !propias.has(l)).join("\n").replace(/\n{3,}/g, "\n\n").trimEnd();
}
function ponerEncuesta(div, t) {
  div.querySelector(".encuesta")?.remove();
  const qs = preguntasDe(t);
  if (!qs.length) return;
  const e = document.createElement("div"); e.className = "encuesta";
  Object.assign(e, { _qs: qs, _resp: [], _paso: 0, _texto: null, _cerrada: false });
  pintarPaso(e);
  div.append(e);
}
function fueElegida(e, i, etq) {
  let r = e._texto;
  if (r == null) return e._resp[i] === etq;
  const autor = e.closest(".msg")?.dataset.autor || "";
  const bloques = r.trim().split(/\n\n(?=Sobre las? preguntas? de )/);   // respuestas de varias IAs enviadas juntas
  if (autor && bloques.length > 1) {
    r = bloques.find(b => b.startsWith(`Sobre la pregunta de ${autor}: `) || b.startsWith(`Sobre las preguntas de ${autor}:\n`));
    if (r == null) return false;
  }
  const t = r.trim();
  if (autor && t.startsWith("Sobre la pregunta de ") && !t.startsWith(`Sobre la pregunta de ${autor}: `)) return false;
  if (autor && t.startsWith("Sobre las preguntas de ") && !t.startsWith(`Sobre las preguntas de ${autor}:\n`)) return false;
  if (e._qs.length > 1) return r.split("\n").some(l => l.trim() === `- ${e._qs[i].texto}: ${etq}`);
  // lo que escribiste tú a mano detrás de las respuestas guardadas va después de una línea en blanco
  const linea = t.startsWith("Sobre la pregunta de ") ? t.split("\n")[0].trim() : t;
  return t === etq || (autor && linea === `Sobre la pregunta de ${autor}: ${etq}`)
    || (!autor && t.startsWith("Sobre la pregunta de ") && linea.endsWith(": " + etq));
}
function botonOpcion(o, n) {
  const b = document.createElement("button"); b.type = "button"; b.className = "opcion";
  const num = document.createElement("span"); num.className = "enc-num"; num.textContent = n;
  const cuerpo = document.createElement("span"); cuerpo.className = "enc-cuerpo";
  const etq = document.createElement("span"); etq.className = "enc-etq"; etq.textContent = o.etq; cuerpo.append(etq);
  if (o.desc) { const d = document.createElement("span"); d.className = "enc-desc"; d.textContent = o.desc; cuerpo.append(d); }
  b.append(num, cuerpo);
  return b;
}
function pintarPaso(e) {
  const qs = e._qs, multi = qs.length > 1;
  e.innerHTML = ""; e.classList.toggle("multi", multi); e.classList.toggle("cerrada", e._cerrada);
  e.classList.toggle("guardada", !!e._guardada && !e._cerrada);
  if (e._cerrada || e._guardada) {   // solo lectura: todas las preguntas con lo que se contestó marcado
    qs.forEach((q, i) => {
      const bloque = document.createElement("div"); bloque.className = "enc-bloque";
      if (multi) { const t = document.createElement("div"); t.className = "enc-pregunta"; t.textContent = q.texto; bloque.append(t); }
      const fila = document.createElement("div"); fila.className = "enc-opciones";
      q.opciones.forEach((o, j) => {
        const b = botonOpcion(o, j + 1); b.disabled = true; b.classList.toggle("elegida", fueElegida(e, i, o.etq)); fila.append(b);
      });
      bloque.append(fila); e.append(bloque);
    });
    if (e._guardada && !e._cerrada) {
      const nota = document.createElement("div"); nota.className = "enc-nota";
      nota.textContent = "⏳ Guardada: se enviará con las demás cuando terminen las IAs";
      e.append(nota);
    }
    return;
  }
  const q = qs[e._paso];
  if (multi) {
    const cab = document.createElement("div"); cab.className = "enc-cab";
    if (e._paso > 0) {
      const atras = document.createElement("button"); atras.type = "button"; atras.className = "enc-atras";
      atras.textContent = "←"; atras.title = "Volver a la pregunta anterior";
      atras.onclick = () => { e._paso--; pintarPaso(e); };
      cab.append(atras);
    }
    const prog = document.createElement("span"); prog.className = "enc-prog"; prog.textContent = `${e._paso + 1} de ${qs.length}`;
    cab.append(prog); e.append(cab);
    const t = document.createElement("div"); t.className = "enc-pregunta"; t.textContent = q.texto; e.append(t);
  }
  const fila = document.createElement("div"); fila.className = "enc-opciones";
  q.opciones.forEach((o, j) => {
    const b = botonOpcion(o, j + 1);
    if (e._resp[e._paso] === o.etq) b.classList.add("elegida");
    b.onclick = () => responderPaso(e, o.etq);
    fila.append(b);
  });
  const otra = document.createElement("button"); otra.type = "button"; otra.className = "opcion otra"; otra.textContent = "✏️ Otra respuesta";
  otra.onclick = () => {
    const campo = document.createElement("input"); campo.type = "text"; campo.className = "enc-otra";
    campo.placeholder = "Escribe tu respuesta y pulsa Enter…"; campo.maxLength = 500;
    campo.onkeydown = ev => {
      if (ev.key === "Enter" && campo.value.trim() && !ev.isComposing) { ev.preventDefault(); responderPaso(e, campo.value.trim()); }
      else if (ev.key === "Escape") { ev.stopPropagation(); pintarPaso(e); }
    };
    otra.replaceWith(campo); campo.focus();
  };
  const extra = document.createElement("div"); extra.className = "enc-extra"; extra.append(otra);
  if (multi) {
    const omitir = document.createElement("button"); omitir.type = "button"; omitir.className = "opcion omitir"; omitir.textContent = "Omitir";
    omitir.onclick = () => responderPaso(e, null);
    extra.append(omitir);
  }
  e.append(fila, extra);
}
// Tu respuesta no sale al instante: se guarda en la encuesta y se envía, junta con las de las demás IAs,
// cuando ya no hay nadie escribiendo ni otra encuesta sin contestar (o al pulsar «Enviar ahora»).
const encuestas = () => [...chat.querySelectorAll(".encuesta")];
const guardadas = () => encuestas().filter(x => x._guardada && !x._cerrada);
const sinContestar = () => encuestas().filter(x => !x._cerrada && !x._guardada);
async function responderPaso(e, valor) {
  if (e._cerrada || e._guardada) return;
  if (subidasEnCurso) { mostrarToast("⏳ Espera a que termine de subirse el archivo y vuelve a enviar.", "aviso"); return; }
  if (!iasActivas().length) { mostrarToast("Conecta al menos una IA desde el asistente para poder enviar mensajes.", "aviso"); return; }
  e._resp[e._paso] = valor;
  if (e._paso < e._qs.length - 1) { e._paso++; return pintarPaso(e); }
  const qs = e._qs;
  const hayMas = $("enviar").disabled || sinContestar().some(x => x !== e) || guardadas().length > 0;
  const de = hayMas ? (e.closest(".msg")?.dataset.autor || "") : autorSiHablaronDespues(e);
  let envio = qs.length === 1 ? (e._resp[0] || "")
    : qs.map((q, i) => e._resp[i] ? `- ${q.texto}: ${e._resp[i]}` : "").filter(Boolean).join("\n")
      || "Prefiero no contestar estas preguntas: decide tú lo que veas mejor.";
  if (!envio) return;
  if (de) envio = qs.length === 1 ? `Sobre la pregunta de ${de}: ${envio}` : `Sobre las preguntas de ${de}:\n${envio}`;
  e._guardada = envio; pintarPaso(e); pintarGuardadas();
  if (hayMas && $("enviar").disabled) mostrarToast("✔ Respuesta guardada: se enviará cuando terminen las IAs.", "aviso");
  await intentarEnviarGuardadas();
}
async function intentarEnviarGuardadas(forzar = false) {
  if (!guardadas().length || $("enviar").disabled || subidasEnCurso) return;
  if (!forzar && sinContestar().length) return;
  await enviar(true);
}
function pintarGuardadas() {
  const g = guardadas(), caja = $("guardadas");
  caja.hidden = !g.length;
  if (!g.length) return;
  const falta = sinContestar().length, ocupado = $("enviar").disabled;
  $("guardadas-txt").textContent = `⏳ ${g.length} ${g.length === 1 ? "respuesta guardada" : "respuestas guardadas"} · ` +
    (ocupado ? "se envían cuando terminen las IAs"
      : falta ? `falta contestar ${falta} ${falta === 1 ? "encuesta" : "encuestas"}`
      : quienes().length ? (g.length === 1 ? "lista para enviar" : "listas para enviar")
        : "elige al menos una IA para enviar");
  $("guardadas-enviar").hidden = ocupado;
}
$("guardadas-enviar").addEventListener("click", () => intentarEnviarGuardadas(true));
// Una pregunta sigue abierta hasta que TÚ escribes después de ella. Que otra IA hable luego (en una
// ronda con varias) no la cierra; en las ya contestadas se marca lo que respondiste.
function actualizarEncuestas() {
  const msgs = [...chat.querySelectorAll(".msg")];
  msgs.forEach((m, i) => {
    const e = m.querySelector(".encuesta");
    if (!e) return;
    const siguiente = msgs.slice(i + 1).find(x => x.classList.contains("Tú"));
    const resp = siguiente ? siguiente.querySelector(".contenido").textContent : null;
    const cerrada = !!siguiente;
    if (cerrada) e._guardada = null;   // ya salió (o escribiste tú después): deja de estar pendiente
    if (cerrada !== e._cerrada || resp !== e._texto) {
      e._cerrada = cerrada; e._texto = resp; pintarPaso(e);
    }
  });
  pintarGuardadas();
}
// Si otra IA habló después de la que preguntó, la respuesta debe decir a quién contesta.
function autorSiHablaronDespues(e) {
  const m = e.closest(".msg"); if (!m) return "";
  const msgs = [...chat.querySelectorAll(".msg")];
  const hayDespues = msgs.slice(msgs.indexOf(m) + 1).some(x => !x.classList.contains("Sistema"));
  return hayDespues ? (m.dataset.autor || "") : "";
}
// Teclas 1-9: contestan la pregunta abierta (solo si no estás escribiendo en un campo ni hay un diálogo).
document.addEventListener("keydown", e => {
  if (e.ctrlKey || e.metaKey || e.altKey || !/^[1-9]$/.test(e.key)) return;
  if (/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName) || document.activeElement.isContentEditable) return;
  if (hayDialogo()) return;
  const abierta = [...chat.querySelectorAll(".encuesta:not(.cerrada):not(.guardada)")].pop();
  const b = abierta && abierta.querySelectorAll(".enc-opciones .opcion:not(.otra):not(.omitir)")[+e.key - 1];
  if (b) { e.preventDefault(); b.click(); }
});
const hayDialogo = () => (!panelHist.hidden && !historialEsLateral()) || !panel.hidden || !paleta.hidden || !$("cuotas").hidden || hayPopoverAbierto();
// Popovers de la barra del compositor: mientras uno está abierto, Esc/1-9 y / son suyos, no atajos globales.
const hayPopoverAbierto = () => ["modelo-popover", "permisos-popover", "skills-popover", "quien-popover", "dictar-popover"].some(id => $(id) && !$(id).hidden);

async function copiarTexto(t, boton) {
  try { await navigator.clipboard.writeText(t); } catch { return; }
  const antes = boton.innerHTML; boton.classList.add("hecho");
  if (boton.querySelector("svg")) boton.title = "✓ Copiado"; else boton.textContent = "✓ Copiado";
  setTimeout(() => { boton.innerHTML = antes; boton.title = boton.dataset.titulo || boton.title; boton.classList.remove("hecho"); }, 1400);
}
chat.addEventListener("click", e => {
  const b = e.target.closest(".copiar-codigo");
  if (b) copiarTexto(b.parentElement.querySelector("code").textContent, b);
});

// ---------- red ----------
// Si el servidor se reinició con la ventana abierta, la clave de sesión cambió: se pide la nueva y se reintenta una vez.
async function renovarClave() {
  try {
    const html = await (await fetch("/", { cache: "no-store" })).text();
    const m = html.match(/name="chat-token"\s+content="([^"]+)"/);
    if (m && m[1] !== CLAVE["X-Chat-Token"]) { CLAVE["X-Chat-Token"] = m[1]; return true; }
  } catch (e) { /* sin conexión: se deja el error original */ }
  return false;
}
// Los POST /config se mandan uno tras otro, en el orden de las llamadas: así el servidor los procesa en ese mismo orden y la
// respuesta del último es la config completa vigente. Se recuerda esa config y los guardados en vuelo, para que un /estado
// lento de la carga inicial no pise lo que se guardó mientras tanto.
let ultimaConfig = null, colaConfig = Promise.resolve();
const configEnVuelo = new Set();
function post(ruta, datos = {}) {
  if (ruta !== "/config") return enviarPost(ruta, datos);
  const p = colaConfig.then(() => enviarPost(ruta, datos)).then(d => { ultimaConfig = d; return d; });
  colaConfig = p.catch(() => {});
  configEnVuelo.add(p);
  const quitar = () => configEnVuelo.delete(p);
  p.then(quitar, quitar);
  return p;
}
async function enviarPost(ruta, datos) {
  const pedir = () => fetch(ruta, { method: "POST", headers: { "Content-Type": "application/json", ...CLAVE }, body: JSON.stringify(datos) });
  let r = await pedir();
  if (r.status === 403 && await renovarClave()) r = await pedir();
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(d.error || `El servidor respondió ${r.status}`), { status: r.status, codigo: d.codigo, conflictos: d.conflictos });
  return d;
}

// GET con la misma política que post(): renueva la clave en 403 y lanza si el servidor responde con error.
async function get(ruta) {
  const pedir = () => fetch(ruta, { headers: CLAVE });
  let r = await pedir();
  if (r.status === 403 && await renovarClave()) r = await pedir();
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(d.error || `El servidor respondió ${r.status}`), { status: r.status });
  return d;
}

const TODAS_IAS = ["claude", "gemini", "codex", "deepseek", "aistudio"];
const NOMBRES_IA = { claude: "Claude", gemini: "Gemini", codex: "Codex", deepseek: "OpenRouter free", aistudio: "Gemini AI Studio" };
let registroIAs = null;
function fichaIa(id) {
  return registroIAs?.find(ia => ia.id === id);
}
function idDeAutor(autor) {
  return Object.keys(NOMBRES_IA).find(id => NOMBRES_IA[id] === autor) ||
    (autor === "DeepSeek" ? "deepseek" : null);
}
function monograma(ia, nombre) {
  const span = document.createElement("span");
  span.className = "ia-mono ia-mono-sm" + (ia ? "" : " ia-mono-neutra");
  span.setAttribute("aria-hidden", "true");
  if (ia) span.dataset.iaColor = ia.color;
  span.textContent = ia?.inicial || Array.from(nombre)[0] || "?";
  return span;
}
const PAUSAS_RECONEXION = [800, 1500, 2500, 4000, 6000];
let rondaCtrl = null;
let relojRonda = null;
let tiemposSesion = { claude: 0, gemini: 0, codex: 0, deepseek: 0, aistudio: 0 };
let turnoActivo = null;   // { ia, inicio } mientras una IA responde en la conversación actual

function fmtSeg(s) {
  const tot = Math.max(0, Math.round(Number(s) || 0));
  if (tot >= 3600) {
    const h = Math.floor(tot / 3600), m = Math.floor((tot % 3600) / 60);
    return `${h}h ${String(m).padStart(2, "0")}m`;
  }
  return tot >= 60 ? `${Math.floor(tot / 60)}m ${String(tot % 60).padStart(2, "0")}s` : `${tot}s`;
}

function fmtDuracion(s) {
  if (s === null || s === undefined || s === "") return "";
  const n = Number(s);
  if (!Number.isFinite(n) || n < 0) return "";
  return n < 10 ? `${n.toFixed(1)}s` : fmtSeg(n);
}

function normalizarTiempos(obj, historial) {
  const res = Object.fromEntries(TODAS_IAS.map(id => [id, 0]));
  if (obj && typeof obj === "object") {
    for (const [k, v] of Object.entries(obj)) {
      const ia = idDeAutor(k) || (k in res ? k : null);
      if (ia && Number.isFinite(Number(v))) res[ia] += Number(v);
    }
    return res;
  }
  if (Array.isArray(historial)) {
    for (const m of historial) {
      const ia = m.ia || idDeAutor(m.autor);
      if (ia && m.segundos != null && Number.isFinite(Number(m.segundos))) res[ia] = (res[ia] || 0) + Number(m.segundos);
    }
  }
  return res;
}

function actualizarVisibilidadUsoExtra(ia, activo) {
  const uso = $("uso-" + ia);
  if (!uso) return;
  const conTiempo = (tiemposSesion[ia] || 0) > 0 || (turnoActivo && turnoActivo.ia === ia);
  uso.hidden = !activo && !uso.dataset.conUso && !conTiempo;
}

function actualizarVisibilidadUsosExtras() {
  actualizarVisibilidadUsoExtra("codex", codexActivo);
  actualizarVisibilidadUsoExtra("deepseek", deepseekActivo);
  actualizarVisibilidadUsoExtra("aistudio", aistudioActivo);
}

function pintarTiempos() {
  for (const ia of TODAS_IAS) {
    const el = $("tiempo-" + ia);
    if (!el) continue;
    const enVivo = turnoActivo && turnoActivo.ia === ia;
    const extra = enVivo ? Math.max(0, (Date.now() - turnoActivo.inicio) / 1000) : 0;
    const total = (tiemposSesion[ia] || 0) + extra;
    el.textContent = "⏱ " + fmtSeg(total);
    el.classList.toggle("activo", !!enVivo);
    el.classList.toggle("cero", !enVivo && total <= 0);
    el.title = enVivo
      ? `${NOMBRES_IA[ia]}: respondiendo ahora · tiempo en esta conversación (${fmtSeg(total)})`
      : `${NOMBRES_IA[ia]}: tiempo acumulado respondiendo en esta conversación (${fmtSeg(total)})`;
  }
  actualizarVisibilidadUsosExtras();
  if (typeof cuotasPanel !== "undefined" && cuotasPanel && !cuotasPanel.hidden) {
    pintarResumenCuotas(ULTIMAS_CUOTAS || {});
  }
}

function reiniciarTiempos(obj = null, historial = null) {
  turnoActivo = null;
  tiemposSesion = normalizarTiempos(obj, historial);
  pintarTiempos();
}

function pintarBarraRonda({ ias = [], actual = -1, hechos = new Set(), inicioTurno = 0, estado = "", reenganchando = false, reintentando = false, estadoTip = "" } = {}) {
  const barra = $("barra-ronda");
  if (!barra) return;
  if (!ias.length) {
    barra.hidden = true;
    clearInterval(relojRonda); relojRonda = null;
    return;
  }
  barra.hidden = false;
  const pasos = $("ronda-pasos");
  pasos.innerHTML = "";
  ias.forEach((ia, idx) => {
    if (idx > 0) {
      const sep = document.createElement("span");
      sep.className = "ronda-sep"; sep.textContent = "→";
      pasos.append(sep);
    }
    const esActual = idx === actual;
    const estaHecho = hechos.has(idx) || (actual > idx);
    const p = document.createElement("span");
    p.className = `ronda-paso ${ia}` + (esActual ? " activo" : estaHecho ? " hecho" : " pendiente");
    const marca = esActual ? "●" : estaHecho ? "✓" : "⏳";
    p.innerHTML = `<span class="rp-ico">${logoIA(ia) || "•"}</span><span class="rp-nom"></span><span class="rp-est">${marca}</span>` +
      (esActual ? '<span class="rp-crono"></span>' : "");
    if (fichaIa(ia)) {
      p.dataset.iaColor = fichaIa(ia).color;
      p.querySelector(".rp-ico").replaceChildren(monograma(fichaIa(ia), NOMBRES_IA[ia]));
    }
    p.querySelector(".rp-nom").textContent = NOMBRES_IA[ia] || ia;
    if (esActual && inicioTurno) {
      p.querySelector(".rp-crono").textContent = fmtSeg(Math.max(0, Math.floor((Date.now() - inicioTurno) / 1000)));
    }
    if (ia in tiemposSesion) {
      p.title = `${NOMBRES_IA[ia] || ia} · tiempo acumulado en esta conversación: ${fmtSeg(tiemposSesion[ia])}`;
    }
    pasos.append(p);
  });
  const est = $("ronda-estado");
  est.textContent = estado || (actual >= 0
    ? `Turno ${actual + 1} de ${ias.length}`
    : reenganchando ? "Esperando siguiente turno…" : "Iniciando ronda…");
  est.classList.toggle("reintentando", !!reintentando);
  est.title = estadoTip || "";
}

// Botón ↻: reintenta errores o regenera la última respuesta normal si no hay ronda en marcha.
function actualizarReintentos() {
  chat.querySelectorAll(".msg .reintentar").forEach(b => b.remove());
  if ($("enviar").disabled || !CONV) return;
  const msgs = [...chat.querySelectorAll(".msg")].filter(m => !m.classList.contains("Sistema"));
  const ultima = msgs[msgs.length - 1];
  if (!ultima || ultima.classList.contains("escribiendo")) return;
  const ia = ultima.dataset.ia;
  if (!ia || (registroIAs && !iasActivas().includes(ia))) return;
  const esError = ultima.dataset.esError === "1";
  const rol = ultima.querySelector(".avatar")?.dataset.rol;
  if (["planificador", "constructor", "auditor", "integrador"].includes(rol) || (!esError && rol)) return;   // regenerar: solo respuestas normales
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "reintentar";
  const etiqueta = esError ? "Reintentar (puede consumir cuota)" : "Regenerar (puede consumir cuota)";
  btn.textContent = "↻ " + (window.t ? window.t(etiqueta) : etiqueta);
  const aviso = esError ? "Hace una llamada nueva que puede consumir tokens o cuota. Sustituye este error."
    : "Hace una llamada nueva que puede consumir tokens o cuota. Sustituye esta respuesta.";
  btn.title = window.t ? window.t(aviso) : aviso;
  btn.onclick = () => reintentarUltimo(ultima, ia, !esError);
  const cab = ultima.querySelector(".msg-acciones") || ultima.querySelector(".cabecera-msg");
  (cab || ultima).append(btn);
}

async function reintentarUltimo(div, ia, regenerar = false) {
  if ($("enviar").disabled || !CONV) return;
  const convId = CONV, nav = navegacion;
  const vigente = () => navegacion === nav;
  bloquear(true);
  try {
    try {
      if (!await postRondaConConsentimiento({ ias: [ia], conv: convId, reintentar: true, regenerar }, vigente)) return;
    } catch (e) {
      if (!vigente()) return;   // el aviso sería de otro chat
      burbuja("Sistema", "⚠️ " + (e.status === 409
        ? "Ya hay una ronda en marcha en esta conversación. Espera a que termine o pulsa ⏹ Parar."
        : (regenerar ? "No se pudo regenerar: " : "No se pudo reintentar: ") + e.message));
      return;
    }
    if (!vigente()) return;   // cambiaste de chat: esta burbuja y estos tiempos ya no son los de la pantalla
    const seg = Number(div.dataset.segundos);
    if (Number.isFinite(seg) && seg > 0 && ia in tiemposSesion) {
      tiemposSesion[ia] = Math.max(0, Math.round((tiemposSesion[ia] - seg) * 10) / 10);
      pintarTiempos();
    }
    div.remove();
    await leerRonda(convId, 0, [ia]);
  } finally {
    if (vigente()) {
      bloquear(false);
      texto.focus();
    }
  }
}

// Lee el stream NDJSON de una ronda en el servidor desde el índice `desde`.
// Si la conexión se corta antes de `ronda_fin`, reintenta reenganchar desde el último evento real recibido.
async function leerRonda(convId, desde = 0, ias = []) {
  if (rondaCtrl) rondaCtrl.abort();
  const ctrl = new AbortController();
  rondaCtrl = ctrl;

  let tarjetaComparacion;
  let avisoAislamiento;
  let indice = Math.max(0, Number(desde) || 0);
  let terminada = false;
  let b = null;
  let iaActual = "";
  let reintentos = 0;
  const estadoBarra = {
    ias: [...ias], actual: -1, hechos: new Set(), inicioTurno: 0,
    estado: "", reenganchando: indice > 0, reintentando: false, estadoTip: "",
  };

  const refrescarBarra = () => pintarBarraRonda(estadoBarra);
  const limpiarReintento = () => {
    if (!estadoBarra.reintentando) return;
    estadoBarra.reintentando = false;
    estadoBarra.estado = "";
    estadoBarra.estadoTip = "";
    refrescarBarra();
  };
  clearInterval(relojRonda);
  relojRonda = setInterval(() => {
    if (rondaCtrl !== ctrl || convId !== CONV) return;
    const el = $("ronda-pasos")?.querySelector(".rp-crono");
    if (el && estadoBarra.inicioTurno) {
      el.textContent = fmtSeg(Math.max(0, Math.floor((Date.now() - estadoBarra.inicioTurno) / 1000)));
    }
    if (turnoActivo) pintarTiempos();
  }, 1000);
  refrescarBarra();

  const cerrarBurbujaActual = () => {
    if (!b) return;
    b.div.querySelector(".aviso-silencio")?.remove();
    b.volcar();
    b.cerrarRazonamiento();
    b.div.classList.remove("escribiendo");
    b = null;
  };

  const procesarEvento = ev => {
    // El servidor no guarda los latidos en `ronda.eventos`: no deben avanzar `indice`.
    if (ev.t === "latido") return;
    indice++;
    if (convId !== CONV) return;
    const abajo = ev.t === "texto" || ev.t === "razonamiento" ? false : cercaDelFinal();
    if (ev.t === "turno") {
      cerrarBurbujaActual();
      iaActual = ev.ia || "";
      b = burbuja(NOMBRES_IA[iaActual] || iaActual || "IA", "", { rol: ev.rol || "", ia: iaActual });
      b.div.classList.add("escribiendo");
      if (!estadoBarra.ias.length && ev.de) {
        estadoBarra.ias = Array.from({ length: ev.de }, (_, k) => (k === ev.n ? iaActual : ""));
      }
      estadoBarra.actual = typeof ev.n === "number" ? ev.n : estadoBarra.actual + 1;
      estadoBarra.inicioTurno = Date.now();
      estadoBarra.estado = "";
      estadoBarra.reenganchando = false;
      estadoBarra.reintentando = false;
      estadoBarra.estadoTip = "";
      turnoActivo = iaActual in tiemposSesion ? { ia: iaActual, inicio: estadoBarra.inicioTurno } : null;
      pintarTiempos();
      refrescarBarra();
    } else if (ev.t === "silencio" && b) {
      let aviso = b.div.querySelector(".aviso-silencio");
      if (ev.segundos > 0) {
        if (!aviso) {
          aviso = document.createElement("p");
          aviso.className = "aj-aviso aviso-silencio";
          aviso.setAttribute("role", "status");
          b.div.append(aviso);
        }
        aviso.textContent = `${NOMBRES_IA[iaActual] || iaActual} lleva ${ev.segundos} s sin dar señales. Puedes esperar o detener el turno.`;
      } else aviso?.remove();
    } else if (ev.t === "aviso_aislamiento") {
      const nombres = ev.ias.map(ia => NOMBRES_IA[ia] || ia).join(", ");
      avisoAislamiento = "Sin aislamiento del sistema (" + nombres + "). Estas IAs pueden escribir fuera de su copia del proyecto.";
      tarjetaComparacion = crearTarjetaPropuestas(avisoAislamiento);
    } else if (ev.t === "mejor_de_n_listo") {
      ev = { ...ev, avisoAislamiento };
      propuestasPorChat.set(convId, [...(propuestasPorChat.get(convId) || []).filter(p => p.id !== ev.id), ev]);
      pintarPropuestas(ev, convId, tarjetaComparacion);
    } else if (ev.t === "cupo_agotado") {
      mostrarToast("Cupo agotado. Puedes ampliarlo en Ajustes → Control de gasto.", "aviso");
    } else if (ev.t === "omitido") {
      mostrarToast(`${NOMBRES_IA[ev.ia] || ev.ia} omite su turno: ${ev.motivo || "sin tarea"}`, "aviso");
    } else if (ev.t === "inicio") {
      if (b) ponerEtiqueta(b.modelo, ev.modelo, false);
    } else if (ev.t === "modelo") {
      if (b) ponerEtiqueta(b.modelo, "✓ " + ev.v + (b.modelo.textContent.match(/ · esfuerzo .*/) || [""])[0], true);
    } else if (ev.t === "reintento") {
      const espera = Number(ev.espera);
      const esperaTxt = Number.isFinite(espera) && espera > 0 ? ` en ${Math.round(espera)}s` : "";
      const paso = ev.n && ev.de ? ` ${ev.n}/${ev.de}` : "";
      estadoBarra.estado = `↻ Reintentando${paso}${esperaTxt}…`;
      estadoBarra.reintentando = true;
      estadoBarra.estadoTip = ev.motivo || "";
      refrescarBarra();
    } else if (ev.t === "cola") {
      // La cola de procesos usa la barra; la memoria baja se avisa sin detener el turno.
      if (ev.motivo === "fin") {
        // La espera en cola no forma parte del tiempo de respuesta (el servidor también la descuenta).
        estadoBarra.inicioTurno = Date.now();
        if (turnoActivo) turnoActivo.inicio = estadoBarra.inicioTurno;
        pintarTiempos();
        limpiarReintento();
      }
      else if (ev.motivo === "memoria") {
        const libre = Number(ev.libre_mb);
        const clave = Number.isFinite(libre)
          ? "Poca memoria libre ({libre} GB): puede ir lento."
          : "Poca memoria libre: puede ir lento.";
        mostrarToast(window.t ? window.t(clave, { libre: (libre / 1024).toFixed(1) })
          : clave.replace("{libre}", (libre / 1024).toFixed(1)), "aviso");
      }
      else {
        estadoBarra.estado = `⏳ En cola: puesto ${ev.posicion || 1} (${ev.activos}/${ev.tope} en marcha)`;
        estadoBarra.reintentando = true;
        estadoBarra.estadoTip = "Hay otras IAs trabajando y tu perfil de recursos limita cuántas corren a la vez (Ajustes → Recursos del equipo). Pulsa ⏹ para cancelar.";
        refrescarBarra();
      }
    } else if (ev.t === "razonamiento") {
      limpiarReintento();
      if (b) b.agregarRazonamiento(ev.v);
    } else if (ev.t === "texto") {
      limpiarReintento();
      if (b) { b.cerrarRazonamiento(); b.agregar(ev.v); }
    } else if (ev.t === "uso") {
      pintarUso(ev.ia, ev.uso);
    } else if (ev.t === "chip") {
      limpiarReintento();
      if (b) chip(b.chips, ev.tipo, ev.v);
    } else if (ev.t === "fin") {
      limpiarReintento();
      if (b) {
        b.cerrarRazonamiento();
        b.div.querySelector(".aviso-silencio")?.remove();
        b.poner(ev.texto);
        b.ponerImagenes(ev.imagenes);
        b.ponerDocumentos(ev.documentos);
        if (ev.modelo) ponerEtiqueta(b.modelo, ev.modelo, ev.real);
        if (ev.segundos != null) b.ponerDuracion(ev.segundos);
        if (ev.detenido) b.div.classList.add("detenido");
        if (ev.error) b.div.classList.add("con-error");
        b.div.classList.remove("escribiendo");
        b = null;
      }
      if (ev.tiempos) {
        tiemposSesion = normalizarTiempos(ev.tiempos);
      } else if (ev.segundos != null && iaActual in tiemposSesion) {
        tiemposSesion[iaActual] = Math.round(((tiemposSesion[iaActual] || 0) + Number(ev.segundos)) * 10) / 10;
      }
      turnoActivo = null;
      iaActual = "";
      pintarTiempos();
      if (estadoBarra.actual >= 0) estadoBarra.hechos.add(estadoBarra.actual);
      actualizarEncuestas();
      actualizarReintentos();
      refrescarBarra();
    } else if (ev.t === "error") {
      limpiarReintento();
      cerrarBurbujaActual();
      turnoActivo = null;
      iaActual = "";
      pintarTiempos();
      // Si el servidor rechazó el plan y lo último en el chat es su tarjeta: que no parezca válido.
      const tarjetaPrevia = ev.plan_rechazado ? [...document.querySelectorAll("#chat .msg")].at(-1)?.querySelector(".plan-tarjeta") : null;
      if (tarjetaPrevia && !tarjetaPrevia.classList.contains("rechazado")) {
        tarjetaPrevia.classList.add("rechazado");
        tarjetaPrevia.querySelector(".plan-titulo")?.append(" · rechazado");
      }
      burbuja("Sistema", "⚠️ " + (ev.v || "La ronda falló."));
    } else if (ev.t === "ronda_fin") {
      terminada = true;
      document.dispatchEvent(new CustomEvent("parley:ronda-fin", { detail: { conv: convId } }));
      cerrarBurbujaActual();
      turnoActivo = null;
      iaActual = "";
      pintarTiempos();
      actualizarEncuestas();
      actualizarReintentos();
    }
    if (abajo) bajar(true);
  };

  try {
    while (!terminada && !ctrl.signal.aborted && convId === CONV) {
      const indiceAntes = indice;
      try {
        const r = await fetch(`/ronda/eventos?conv=${encodeURIComponent(convId)}&desde=${indice}`, {
          headers: CLAVE,
          signal: ctrl.signal,
        });
        if (!r.ok) {
          const d = await r.json().catch(() => ({}));
          const msg = d.error || (r.status === 404
            ? "La ronda ya no está en el servidor (¿se reinició?). Recarga la página."
            : r.status === 403
              ? "La sesión caducó (el servidor se reinició). Recarga la página."
              : `El servidor respondió ${r.status}.`);
          if (convId === CONV) burbuja("Sistema", "⚠️ " + msg);
          break;
        }
        const lector = r.body.getReader(), dec = new TextDecoder();
        let resto = "";
        while (true) {
          const { value, done } = await lector.read();
          if (done) break;
          resto += dec.decode(value, { stream: true });
          const lineas = resto.split("\n"); resto = lineas.pop();
          for (const l of lineas) {
            if (!l.trim()) continue;
            procesarEvento(JSON.parse(l));
          }
        }
        if (resto.trim()) procesarEvento(JSON.parse(resto));
        if (terminada || ctrl.signal.aborted || convId !== CONV) break;
        if (indice > indiceAntes) reintentos = 0;
      } catch (e) {
        if (ctrl.signal.aborted || convId !== CONV) break;
        if (indice > indiceAntes) reintentos = 0;
      }
      if (reintentos >= PAUSAS_RECONEXION.length) {
        if (convId === CONV) {
          burbuja("Sistema", "⚠️ Se cortó la conexión con el servidor. ¿Sigue en marcha? Ábrelo otra vez con «Parley» en el menú de aplicaciones.");
        }
        break;
      }
      const espera = PAUSAS_RECONEXION[reintentos++];
      estadoBarra.reintentando = false;
      estadoBarra.estadoTip = "";
      estadoBarra.estado = `Reconectando… (intento ${reintentos}/${PAUSAS_RECONEXION.length})`;
      refrescarBarra();
      await new Promise(res => {
        const t = setTimeout(res, espera);
        ctrl.signal.addEventListener("abort", () => { clearTimeout(t); res(); }, { once: true });
      });
    }
  } finally {
    cerrarBurbujaActual();
    actualizarEncuestas();
    actualizarReintentos();
    if (rondaCtrl === ctrl) {
      rondaCtrl = null;
      turnoActivo = null;
      pintarTiempos();
      pintarBarraRonda();
    }
  }
}

// Aviso previo a enviar la conversación a OpenRouter/Google (M-2). Pasa por i18n para el modo inglés.
const TEXTO_CONSENTIMIENTO = () => {
  const tr = window.t || (x => x);
  return [
    tr("OpenRouter free y Gemini AI Studio son proveedores externos: el texto de esta conversación (sin adjuntos) se enviará a OpenRouter o a Google a través de OmniRoute."),
    tr("Se ocultan patrones conocidos de claves y contraseñas, pero no todo lo sensible. No lo uses con código privado ni con datos confidenciales."),
    tr("¿Aceptas enviar la conversación a proveedores externos?"),
  ].join("\n\n");
};

// POST /ronda con el manejo del 428 (M-2): pide permiso, lo concede en la sesión y reintenta UNA sola vez.
// Devuelve true si la ronda se creó, false si el usuario no aceptó (ya se avisó); cualquier otro error se propaga.
async function postRondaConConsentimiento(cuerpo, vigente = () => true) {
  try {
    await post("/ronda", cuerpo);
    return true;
  } catch (e) {
    if (e.status !== 428 || e.codigo !== "consentimiento_terceros") throw e;
  }
  if (!vigente()) return false;   // cambiaste de chat mientras tanto: ni aviso ni ronda aquí
  if (!confirm(TEXTO_CONSENTIMIENTO())) {
    burbuja("Sistema", (window.t || (x => x))("🔒 No se envió nada: no aceptaste enviar la conversación a un proveedor externo (OpenRouter free / Gemini AI Studio)."));
    return false;
  }
  await post("/config", { consentimiento_terceros: true });
  guardado.consentimiento = true;
  if (!vigente()) return false;
  await post("/ronda", cuerpo);
  return true;
}

const propuestasPorChat = new Map();
const ESTADO_CAMBIO = { nuevo: ["N", "Nuevo"], modificado: ["M", "Modificado"], borrado: ["B", "Borrado"] };
// Fila de archivo cambiado (Mejor de N y Espacios Git): botón que abre su diff debajo.
function filaArchivoCambio(ruta, estado, cargar, vista) {
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "archivo-cambio";
  btn.setAttribute("aria-expanded", "false");
  const [letra, nombre] = ESTADO_CAMBIO[estado] || ["?", estado];
  const insignia = document.createElement("span");
  insignia.className = "estado-cambio";
  insignia.dataset.estado = estado;
  insignia.textContent = letra;
  insignia.title = nombre;
  const texto = document.createElement("span");
  texto.className = "archivo-ruta";
  const barra = ruta.lastIndexOf("/");
  if (barra >= 0) {
    const dir = document.createElement("span");
    dir.className = "archivo-dir";
    dir.textContent = ruta.slice(0, barra + 1);
    texto.append(dir);
  }
  texto.append(ruta.slice(barra + 1));
  const oculto = document.createElement("span");
  oculto.className = "solo-lector";
  oculto.textContent = " · " + nombre;
  btn.append(insignia, texto, oculto);
  btn.onclick = async () => {
    const abierto = btn.getAttribute("aria-expanded") === "true";
    vista.parentElement?.querySelectorAll(".archivo-cambio[aria-expanded=true]").forEach(b => b.setAttribute("aria-expanded", "false"));
    if (abierto) { vista.classList.remove("abierta"); return; }
    btn.setAttribute("aria-busy", "true");
    try {
      const d = await cargar();
      const interior = document.createElement("div");
      const cab = document.createElement("p");
      cab.className = "dv-titulo";
      cab.textContent = ruta;
      interior.append(cab, window.vistaDiff(d));
      vista.replaceChildren(interior);
      btn.setAttribute("aria-expanded", "true");
      vista.classList.add("abierta");
    } catch (e) {
      mostrarToast(e.message, "error");
    } finally {
      btn.removeAttribute("aria-busy");
    }
  };
  return btn;
}
function contenedorDiff() {
  const vista = document.createElement("div");
  vista.className = "diff-plegable";
  vista.setAttribute("aria-live", "polite");
  return vista;
}
function resumenCambios(cambios) {
  if (!cambios.length) return "Sin cambios";
  const n = k => cambios.filter(c => c.estado === k).length;
  const partes = [cambios.length === 1 ? "1 archivo" : cambios.length + " archivos"];
  if (n("nuevo")) partes.push(n("nuevo") + (n("nuevo") === 1 ? " nuevo" : " nuevos"));
  if (n("borrado")) partes.push(n("borrado") + (n("borrado") === 1 ? " borrado" : " borrados"));
  return partes.join(" · ");
}
function crearTarjetaPropuestas(aviso) {
  const tarjeta = document.createElement("section");
  tarjeta.className = "tarjeta-propuestas";
  tarjeta.setAttribute("aria-label", "Comparar propuestas de Mejor de N");
  const cab = document.createElement("header");
  cab.className = "tp-cab";
  cab.innerHTML = '<span class="tp-icono" aria-hidden="true">⑂</span><h3>Comparar propuestas</h3><span class="tp-sub">Cada IA trabajó en su propia copia. Revisa y aplica una.</span>';
  tarjeta.append(cab);
  if (aviso) {
    const texto = document.createElement("p");
    texto.className = "aj-aviso tp-aviso";
    texto.setAttribute("role", "status");
    texto.textContent = aviso;
    tarjeta.append(texto);
  }
  const pendiente = document.createElement("p");
  pendiente.className = "tp-pendiente";
  pendiente.textContent = "Las IAs están trabajando…";
  tarjeta.append(pendiente);
  chat.append(tarjeta);
  return tarjeta;
}
function pintarPropuestas(ev, conv, tarjeta = crearTarjetaPropuestas(ev.avisoAislamiento)) {
  tarjeta.querySelector(".tp-pendiente")?.remove();
  const columnas = document.createElement("div");
  columnas.className = "propuestas-n";
  const estado = document.createElement("p");
  estado.className = "tp-estado";
  estado.setAttribute("role", "status");
  const acciones = document.createElement("fieldset");
  acciones.className = "acciones-propuestas";
  const leyenda = document.createElement("legend");
  leyenda.className = "solo-lector";
  leyenda.textContent = "Propuestas";
  acciones.append(leyenda, columnas);
  const pie = document.createElement("div");
  pie.className = "tp-pie";
  acciones.append(pie);
  tarjeta.append(acciones, estado);
  async function ocupado(btn, texto, hacer) {
    const antes = btn.textContent;
    acciones.disabled = true;
    btn.setAttribute("aria-busy", "true");
    btn.textContent = texto;
    estado.textContent = "";
    try { await hacer(); } catch (e) { estado.textContent = e.message; estado.dataset.tipo = "error"; }
    finally { acciones.disabled = false; btn.removeAttribute("aria-busy"); if (btn.isConnected) btn.textContent = antes; }
  }
  function terminar(mensaje, tipo) {
    propuestasPorChat.set(conv, (propuestasPorChat.get(conv) || []).filter(p => p.id !== ev.id));
    tarjeta.classList.add("tp-cerrada", tipo === "ok" ? "tp-aplicada" : "tp-descartada");
    acciones.classList.add("saliendo");
    const quitar = () => acciones.remove();
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) quitar();
    else { acciones.addEventListener("animationend", quitar, { once: true }); setTimeout(quitar, 400); }
    estado.dataset.tipo = tipo;
    estado.textContent = mensaje;
  }
  for (const { ia, cambios } of ev.propuestas) {
    const col = document.createElement("section");
    col.className = "propuesta";
    const ficha = fichaIa(ia);
    if (ficha?.color) col.dataset.iaColor = ficha.color;
    const titulo = document.createElement("h4");
    titulo.append(monograma(ficha, NOMBRES_IA[ia] || ia), " ", NOMBRES_IA[ia] || ficha?.nombre || ia);
    const nombre = NOMBRES_IA[ia] || ficha?.nombre || ia;
    const sub = document.createElement("p");
    sub.className = "propuesta-resumen";
    sub.textContent = resumenCambios(cambios);
    col.append(titulo, sub);
    columnas.append(col);
    const lista = document.createElement("div");
    lista.className = "archivos-cambio";
    const vista = contenedorDiff();
    for (const { ruta, estado: cambio } of cambios) {
      lista.append(filaArchivoCambio(ruta, cambio,
        () => get("/mejor-de-n/diff?" + new URLSearchParams({ id: ev.id, ia, ruta })), vista));
    }
    col.append(lista, vista);
    if (!cambios.length) { col.classList.add("sin-cambios"); continue; }
    let confirmar;
    async function aplicar(forzar, btn) {
      await ocupado(btn, "Aplicando…", async () => {
        try {
          await post("/mejor-de-n/aplicar", { id: ev.id, ia, forzar });
          col.classList.add("elegida");
          terminar("✓ Propuesta de " + nombre + " aplicada a la carpeta del proyecto. Puedes deshacerla con «revertir ronda».", "ok");
        } catch (e) {
          if (e.status !== 409 || !Array.isArray(e.conflictos)) throw e;
          estado.dataset.tipo = "aviso";
          estado.textContent = "Cambiaste en el proyecto: " + e.conflictos.join(", ") + ". Si sobrescribes, se pierden esos cambios.";
          confirmar?.remove();
          confirmar = document.createElement("button");
          confirmar.type = "button";
          confirmar.className = "btn-peligro";
          confirmar.textContent = "Sobrescribir con " + nombre;
          confirmar.onclick = () => aplicar(true, confirmar);
          col.append(confirmar);
          confirmar.focus();
        }
      });
    }
    const aplicarBtn = document.createElement("button");
    aplicarBtn.type = "button";
    aplicarBtn.className = "btn-primario";
    aplicarBtn.textContent = "Aplicar esta";
    aplicarBtn.onclick = () => aplicar(false, aplicarBtn);
    col.append(aplicarBtn);
  }
  const descartar = document.createElement("button");
  descartar.type = "button";
  descartar.className = "btn-secundario";
  descartar.textContent = "Descartar todas";
  descartar.onclick = () => ocupado(descartar, "Descartando…", async () => {
    await post("/mejor-de-n/descartar", { id: ev.id });
    terminar("Propuestas descartadas. El proyecto no cambió.", "neutro");
  });
  pie.append(descartar);
}

// Lanza una ronda en el servidor y sigue sus eventos en vivo.
async function turnos(lista, modo = $("modo").value, tarea = null) {
  if (!CONV) {
    burbuja("Sistema", "⚠️ Escribe un mensaje primero para iniciar la conversación.");
    return;
  }
  const conv = CONV, nav = navegacion;
  const vigente = () => navegacion === nav;
  try {
    if (modo === "mejor-de-n") {
      if (!tarea) { mostrarToast("Escribe la tarea que quieres comparar.", "aviso"); return; }
      await post("/mejor-de-n", { conv, ias: lista, ...tarea });
    } else if (!await postRondaConConsentimiento({ ias: lista, conv, ...(modo === "colmena-auditada" ? { modo: "colmena", auditor: true } : { modo }) }, vigente)) return;
  } catch (e) {
    if (!vigente()) return;   // el aviso sería de otro chat
    if (e.status === 409 && modo !== "mejor-de-n") {
      burbuja("Sistema", "⚠️ Ya hay una ronda en marcha en esta conversación. Espera a que termine o pulsa ⏹ Parar.");
    } else {
      burbuja("Sistema", "⚠️ No se pudo iniciar la ronda: " + e.message);
    }
    return;
  }
  if (!vigente()) return;
  // En Delegar el servidor añade al coordinador al final (integra los resultados): la barra debe contar ese turno.
  await leerRonda(conv, 0, modo === "delegado" && lista.length ? [...lista, lista[0]] : lista);
}

// ⏹ Parar: corta a la IA que está escribiendo y cancela el resto de la ronda en el servidor.
async function parar() {
  $("parar").disabled = true;
  try { await post("/parar", { conv: CONV }); } catch (e) { burbuja("Sistema", "⚠️ No se pudo parar: " + e.message); }
  $("parar").disabled = false;
  if (!$("enviar").disabled) $("parar").hidden = true;   // venía de una respuesta de antes de recargar
}

let claudeActivo = true, geminiActivo = true, codexActivo = false, deepseekActivo = false, aistudioActivo = false, quienTocado = false;
let rondaEnCurso = false;
$("quien").addEventListener("change", () => { quienTocado = true; pintarGuardadas(); });
try { const m = localStorage.getItem("modo"); if (m && [...$("modo").options].some(o => o.value === m)) $("modo").value = m; } catch {}
$("modo").addEventListener("change", () => { try { localStorage.setItem("modo", $("modo").value); } catch {} });
function actualizarCampoProyecto() {
  const comparar = $("modo").value === "mejor-de-n";
  $("proyecto-n-campo").hidden = !comparar;
  $("debatir").hidden = comparar;
}
actualizarCampoProyecto();
$("modo").addEventListener("change", actualizarCampoProyecto);
function activarMejorDeN() {
  $("modo").value = "mejor-de-n";
  $("modo").dispatchEvent(new Event("change", { bubbles: true }));
  if ($("quien-popover").hidden) $("quien-pastilla").click();
  $("proyecto-n").focus();
}
function pintarBotonesExtras() {
  const botones = [
    {
      ia: "codex",
      activo: codexActivo,
      span: "mr-codex",
      tituloActivo: "Cambiar el modelo de Codex",
      tituloInactivo: "Codex CLI no encontrado en el equipo · instala codex y haz clic para volver a comprobar",
      textoActivo: () => `Codex · ${resumen("codex", guardado)}`,
      textoInactivo: "Codex · sin instalar",
    },
    {
      ia: "deepseek",
      activo: deepseekActivo,
      span: "mr-deepseek",
      tituloActivo: "Ajustar razonamiento de OpenRouter free",
      tituloInactivo: "OmniRoute no responde en http://127.0.0.1:20128 · arráncalo y haz clic para volver a comprobar",
      textoActivo: () => resumen("deepseek", guardado),
      textoInactivo: "OpenRouter free · sin conexión",
    },
    {
      ia: "aistudio",
      activo: aistudioActivo,
      span: "mr-aistudio",
      tituloActivo: "Cambiar modelo de Gemini AI Studio",
      tituloInactivo: deepseekActivo
        ? "Falta la API key de Google AI Studio en OmniRoute · haz clic para ver cómo conectarla"
        : "OmniRoute no responde en http://127.0.0.1:20128 · arráncalo y haz clic para volver a comprobar",
      textoActivo: () => resumen("aistudio", guardado),
      textoInactivo: deepseekActivo ? "AI Studio · sin clave" : "AI Studio · sin conexión",
    },
  ];
  for (const cfg of botones) {
    const mr = document.querySelector(`.modelo-rapido[data-ia="${cfg.ia}"]`);
    if (!mr) continue;
    mr.hidden = false;
    mr.classList.toggle("inactivo", !cfg.activo);
    mr.title = cfg.activo ? cfg.tituloActivo : cfg.tituloInactivo;
    const sp = $(cfg.span);
    if (sp) sp.textContent = cfg.activo ? cfg.textoActivo() : cfg.textoInactivo;
  }
}
function aplicarEstadoIAs(codex, ds, as, claude = true, gemini = true) {
  claudeActivo = !!claude;
  geminiActivo = !!gemini;
  codexActivo = !!codex;
  deepseekActivo = !!ds;
  aistudioActivo = !!as;
  const sub = $("subtitulo");
  if (sub) {
    const nombres = ["Tú", ...iasActivas().map(id => NOMBRES_IA[id])];
    sub.textContent = nombres.length === 1 ? "Tú · Sin IAs conectadas" : nombres.join(" + ");
  }
  const q = $("quien");
  const opTodos = q.querySelector('option[value="todos"]');
  const opAmbos = q.querySelector('option[value="ambos"]');
  const opClaude = q.querySelector('option[value="claude"]');
  const opGemini = q.querySelector('option[value="gemini"]');
  const opCodex = q.querySelector('option[value="codex"]');
  const opDs = q.querySelector('option[value="deepseek"]');
  const opAs = q.querySelector('option[value="aistudio"]');
  const activas = iasActivas();
  const extras = (codexActivo ? 1 : 0) + (deepseekActivo ? 1 : 0) + (aistudioActivo ? 1 : 0);
  opTodos.hidden = activas.length < 3 || activas.length > 10; opTodos.disabled = opTodos.hidden;
  opTodos.textContent = activas.length > 5 ? "Responden todas" : activas.length === 5 ? "Responden los cinco" : activas.length === 4 ? "Responden los cuatro" : "Responden los tres";
  if (opClaude) { opClaude.hidden = !claudeActivo; opClaude.disabled = !claudeActivo; }
  if (opGemini) { opGemini.hidden = !geminiActivo; opGemini.disabled = !geminiActivo; }
  if (opAmbos) {
    opAmbos.hidden = !(claudeActivo && geminiActivo);
    opAmbos.disabled = !(claudeActivo && geminiActivo);
    opAmbos.textContent = extras > 0 ? "Claude y Gemini" : "Responden los dos";
  }
  if (opCodex) { opCodex.hidden = !codexActivo; opCodex.disabled = !codexActivo; }
  opDs.hidden = !deepseekActivo; opDs.disabled = !deepseekActivo;
  if (opAs) { opAs.hidden = !aistudioActivo; opAs.disabled = !aistudioActivo; }
  const opActual = [...q.options].find(o => o.value === q.value);
  if (q.value && q.value !== "seleccion" && (!opActual || opActual.disabled)) {
    if (q.value === "ambos" && (claudeActivo || geminiActivo)) {
      q.value = claudeActivo ? "claude" : "gemini";
    } else {
      q.value = "";
    }
  }
  document.dispatchEvent(new Event("parley:quien"));   // quien-chips.js vuelve a dibujar los botones
  for (const [ia, activo, msg] of [
    ["claude", claudeActivo, "Claude Code no encontrado en el equipo · instálalo desde el asistente"],
    ["gemini", geminiActivo, "Antigravity (Gemini) no encontrado en el equipo · instálalo desde el asistente"],
  ]) {
    const mr = document.querySelector(`.modelo-rapido[data-ia="${ia}"]`);
    if (!mr) continue;
    mr.classList.toggle("inactivo", !activo);
    mr.title = activo ? (ia === "claude" ? "Cambiar el modelo de Claude" : "Cambiar el modelo de Gemini") : msg;
  }
  pintarBotonesExtras();
  const avisoCodex = $("codex-sin-bin");
  if (avisoCodex) avisoCodex.hidden = codexActivo;
  const avisoDs = $("ds-sin-clave");
  if (avisoDs) avisoDs.hidden = deepseekActivo;
  const avisoAs = $("aistudio-sin-clave");
  if (avisoAs) {
    avisoAs.hidden = aistudioActivo;
    avisoAs.innerHTML = deepseekActivo
      ? 'Falta la API key gratuita de Google AI Studio en OmniRoute (<code>omniroute providers add gemini --credential-stdin</code>).'
      : 'OmniRoute no responde en <code>http://127.0.0.1:20128</code>. Arranca OmniRoute para usar Gemini AI Studio.';
  }
  actualizarVisibilidadUsosExtras();
  actualizarEstadoSinIAs();
  if (!paleta.hidden) filtrarPaleta();
  pintarBienvenidaChat();
}

// ---------- acciones ----------
const botones = ["enviar", "debatir", "reiniciar", "adjuntar", "historial-btn"].map($);
function actualizarEstadoSinIAs() {
  const sinIAs = iasActivas().length === 0;
  if (!rondaEnCurso) {
    $("enviar").disabled = sinIAs;
    $("debatir").disabled = sinIAs;
    $("adjuntar").disabled = sinIAs;
    texto.disabled = sinIAs;
    texto.placeholder = sinIAs
      ? "Conecta al menos una IA en el asistente para empezar a chatear…"
      : "Escribe tu mensaje…  (/ skills · Enter envía · Shift+Enter nueva línea)";
  }
}
const PROMPTS_BIENVENIDA = [
  {
    titulo: "Comparar opciones",
    texto: "Ayúdenme a decidir: quiero organizar un viaje de 4 días con presupuesto ajustado. Denme pros, contras y un plan concreto.",
  },
  {
    titulo: "Plan paso a paso",
    texto: "Necesito un plan paso a paso para lanzar un proyecto personal este mes. Una IA propone el plan y la otra señala riesgos o mejoras.",
  },
  {
    titulo: "Mejorar un texto",
    texto: "Quiero mejorar un correo importante para un cliente. Les voy a pegar mi borrador y quiero dos propuestas claras.",
  },
];
function pintarBienvenidaChat() {
  if (CONV || chat.querySelector(".msg")) {
    $("bienvenida-chat")?.remove();
    return;
  }
  $("bienvenida-chat")?.remove();
  const sec = document.createElement("section");
  sec.id = "bienvenida-chat";
  sec.className = "bienvenida-chat";
  sec.setAttribute("aria-label", "Bienvenida");
  const sinIAs = iasActivas().length === 0;
  const h2 = document.createElement("h2");
  const sub = document.createElement("p");
  sub.className = "bienv-sub";
  sec.append(h2, sub);
  if (sinIAs) {
    h2.textContent = "Bienvenido a Parley";
    sub.textContent = "Parley junta tus IAs (Claude, Gemini, ChatGPT/Codex) en un mismo chat para que opinen, revisen y trabajen juntas.";
    const demo = document.createElement("div");
    demo.className = "bienv-demo";
    const etq = document.createElement("div");
    etq.className = "bienv-demo-etq";
    etq.textContent = "Ejemplo de cómo trabajan juntas";
    demo.append(etq);
    for (const [quien, clase, msg] of [
      ["Tú", "tu", "¿Lanzarías mi tienda en Shopify o en WooCommerce?"],
      ["Claude", "claude", "Shopify te ahorra mantenimiento si quieres vender esta semana; WooCommerce te da más control si ya usas WordPress."],
      ["Gemini", "gemini", "Coincido con Claude, y añado algo clave: si pasas de 100 pedidos al mes, compara las comisiones por venta antes de elegir."],
    ]) {
      const item = document.createElement("div");
      item.className = `bienv-demo-msg ${clase}`;
      const autor = document.createElement("strong");
      autor.textContent = quien;
      const cuerpo = document.createElement("span");
      cuerpo.textContent = msg;
      item.append(autor, cuerpo);
      demo.append(item);
    }
    const cta = document.createElement("a");
    cta.className = "bienv-cta";
    cta.href = "/app/";
    cta.textContent = "Conectar mi primera IA →";
    sec.append(demo, cta);
  } else {
    h2.textContent = "¿En qué trabajamos hoy?";
    sub.textContent = "Activa abajo las IAs que quieres en esta ronda, elige cómo colaboran (Libre, Ejecutar y revisar, o Consejo) y escribe tu mensaje.";
    const lista = document.createElement("div");
    lista.className = "bienv-prompts";
    for (const p of PROMPTS_BIENVENIDA) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "bienv-prompt";
      const t = document.createElement("strong");
      t.textContent = p.titulo;
      const d = document.createElement("span");
      d.textContent = p.texto;
      btn.append(t, d);
      btn.onclick = () => {
        texto.value = p.texto;
        ajustarAltura();
        guardarBorrador();
        texto.focus();
      };
      lista.append(btn);
    }
    sec.append(lista);
  }
  chat.append(sec);
}
function bloquear(si, reenviar = true) {
  rondaEnCurso = !!si;
  botones.forEach(b => b.disabled = si); $("parar").hidden = !si; $("enviar").hidden = si; actualizarReintentos(); pintarGuardadas();
  if (!si) actualizarEstadoSinIAs();
  // terminó la ronda: salen las respuestas guardadas (salvo si el envío acaba de fallar: no reintentar en bucle)
  if (!si && reenviar) setTimeout(() => intentarEnviarGuardadas(), 0);
}
function iasActivas() {
  if (registroIAs) return registroIAs.filter(ia => ia.activa && ia.disponible).map(ia => ia.id);
  return [
    ...(claudeActivo ? ["claude"] : []),
    ...(geminiActivo ? ["gemini"] : []),
    ...(codexActivo ? ["codex"] : []),
    ...(deepseekActivo ? ["deepseek"] : []),
    ...(aistudioActivo ? ["aistudio"] : []),
  ];
}
function quienes() {
  const activas = iasActivas();
  if (!activas.length) return [];
  const v = $("quien").value;
  if (!v) return [];
  if (v === "seleccion") {   // combinación elegida con los botones (quien-chips.js), en orden de turno
    return (window.parleyEquipo?.() || []).filter(x => activas.includes(x));
  }
  if (v === "todos") return activas;
  if (v === "ambos") return ["claude", "gemini"].filter(x => activas.includes(x));
  return activas.includes(v) ? [v] : [];
}

function ajustarAltura() { texto.style.height = "auto"; texto.style.height = Math.min(texto.scrollHeight, 220) + "px"; }

// Respuesta a «¿Quieres que X siga…?», que llega cuando una IA agota sus continuaciones automáticas.
// «Parar aquí» guarda tu respuesta sin abrir otra ronda (no gasta tokens). «Sí, continuar» u otra respuesta
// retoma SOLO con la IA que se cortó y con su rol; si era la ejecutora, el resto del equipo vuelve a revisar.
const esPreguntaDeLimite = e => e._qs.length === 1 && !!e.closest(".msg")?.dataset.ia
  && /^¿Quieres que .+ siga desde donde se quedó\?$/.test(e._qs[0].texto);
function rondaTrasLimite(encs) {
  if (!encs.length || !encs.every(esPreguntaDeLimite)) return null;   // null: ronda normal con el equipo elegido
  const siguen = encs.filter(e => e._resp[0] !== "Parar aquí").map(e => e.closest(".msg"));
  const ias = [...new Set(siguen.map(m => m.dataset.ia))].filter(ia => iasActivas().includes(ia));
  if (ias.length !== 1) return { ias, modo: "libre" };
  const rol = siguen[0].querySelector(".avatar")?.dataset.rol || "";
  if (rol === "ejecutor") return { ias: [ias[0], ...quienes().filter(x => x !== ias[0])], modo: "revisar" };
  return { ias, modo: ["revisor", "consejero", "sintesis"].includes(rol) ? "consejo" : "libre" };
}

let subidasEnCurso = 0;   // subidas aún en vuelo: «Enviar» espera a que terminen
async function enviar(soloGuardadas = false) {   // soloGuardadas: salen solo las respuestas a encuestas, sin tocar lo que escribes
  soloGuardadas = soloGuardadas === true;          // (el botón le pasa el evento)
  const consulta = texto.value.trim().slice(1);
  if (!soloGuardadas && texto.value.trim() === "/mejor-de-n") {
    texto.value = ""; guardarBorrador(); ajustarAltura(); cerrarPaleta();
    activarMejorDeN();
    return;
  }
  if (!soloGuardadas && texto.value.trim().startsWith("/") && Object.hasOwn(consultasLocales, consulta)) {
    texto.value = ""; guardarBorrador(); ajustarAltura(); cerrarPaleta();
    return consultarTurnos(consulta);
  }
  if (subidasEnCurso) { mostrarToast("⏳ Espera a que termine de subirse el archivo y vuelve a enviar.", "aviso"); return; }
  if (!iasActivas().length) { mostrarToast("Conecta al menos una IA desde el asistente para poder enviar mensajes.", "aviso"); return; }
  const propio = soloGuardadas ? "" : texto.value.trim();
  const msg = [...guardadas().map(x => x._guardada), propio].filter(Boolean).join("\n\n");
  const adj = soloGuardadas ? [] : pendientes;
  if (!msg && !adj.length) return;
  if ($("enviar").disabled) return;
  const imagenes = adj.filter(p => p.imagen).map(p => p.nombre);
  const archivos = adj.filter(p => !p.imagen).map(p => p.nombre);
  const adjuntosEnviados = adj;
  const salientes = guardadas().map(x => [x, x._guardada]);   // actualizarEncuestas() las suelta al cerrarse: se restauran si el envío falla
  const tras = propio || adj.length ? null : rondaTrasLimite(salientes.map(([x]) => x));
  const elegidas = tras ? tras.ias : quienes();
  if (!tras && !elegidas.length) {
    mostrarToast("Elige al menos una IA antes de enviar.", "aviso");
    document.querySelector("#quien-chips button")?.focus({ preventScroll: true });
    return;
  }
  const modo = $("modo").value;
  if (!tras && modo === "auditado" && (elegidas.length < 3 || !["codex", "claude"].includes(elegidas.at(-1)))) {
    mostrarToast("Elige quién planifica, quién construye y, al final, Claude o Codex para auditar.", "aviso");
    return;
  }
  if (!tras && ["orquestado", "auditado"].includes(modo) && (elegidas.length < 2 || elegidas[0].startsWith("p-") ||
      elegidas.slice(1).some(ia => !["claude", "gemini", "codex"].includes(ia)))) {
    mostrarToast("Elige una IA integrada para planificar y después al menos una IA con herramientas.", "aviso");
    return;
  }
  if (!tras && modo.startsWith("colmena")) {   // el servidor vuelve a validar; aquí solo se explica antes de enviar
    const auditada = modo === "colmena-auditada";
    const constructores = elegidas.slice(1, auditada ? -1 : undefined);
    const aviso = elegidas[0]?.startsWith("p-") || !["claude", "gemini", "codex", "deepseek", "aistudio"].includes(elegidas[0])
      ? "Elige una IA integrada para planificar, la primera de la lista."
      : constructores.length < 2 ? "Colmena necesita al menos 2 constructores que trabajen a la vez."
      : constructores.length > 3 ? "Máximo 3 a la vez, para cuidar la RAM."
      : constructores.some(ia => !["claude", "gemini", "codex"].includes(ia)) ? "Los constructores necesitan herramientas: Claude, Gemini o Codex."
      : auditada && !["claude", "codex"].includes(elegidas.at(-1)) ? "Para auditar, la última IA tiene que ser Claude o Codex."
      : "";
    if (aviso) { mostrarToast(aviso, "aviso"); return; }
  }
  if (!tras && modo === "delegado") {
    const ayudantes = elegidas.slice(1);
    const aviso = elegidas[0]?.startsWith("p-") || !["claude", "gemini", "codex", "deepseek", "aistudio"].includes(elegidas[0])
      ? "Elige una IA integrada para coordinar, la primera de la lista."
      : elegidas[0] === "gemini" ? "Gemini no puede coordinar: pon a Claude o Codex en el primer puesto. Gemini puede ir de ayudante."
      : !["claude", "codex"].includes(elegidas[0]) ? "Las IAs de solo texto no pueden coordinar: pon a Claude o Codex en el primer puesto."
      : !ayudantes.length ? "Delegar necesita al menos un ayudante además del coordinador."
      : ayudantes.length > 3 ? "Máximo 3 ayudantes a la vez, para cuidar la RAM."
      : ayudantes.some(ia => !["claude", "gemini", "codex"].includes(ia)) ? "Los ayudantes necesitan herramientas: Claude, Gemini o Codex."
      : "";
    if (aviso) { mostrarToast(aviso, "aviso"); return; }
  }
  const tarea = { texto: msg, proyecto: $("proyecto-n").value.trim() };
  if (!tras && modo === "mejor-de-n" && (!tarea.proyecto || elegidas.length < 2 || elegidas.length > 4 || adj.length || !msg)) {
    mostrarToast("Elige una carpeta, de 2 a 4 IAs y escribe una tarea sin adjuntos.", "aviso");
    activarMejorDeN();
    return;
  }
  if (!soloGuardadas) { pendientes = []; $("previas").innerHTML = ""; texto.value = ""; guardarBorrador(); ajustarAltura(); cerrarPaleta(); }
  bloquear(true);
  const nodo = burbuja("Tú", msg, { imagenes, archivos });
  actualizarEncuestas();
  let guardado = false;
  const origen = CONV;
  let nav = navegacion;   // si cambia (otro chat, nueva, borrar, A → B → A), esta ronda ya no es de la pantalla actual
  try {
    const r = await post("/mensaje", { texto: msg, imagenes, archivos, conv: origen });
    guardado = true;
    if (navegacion !== nav) { cargarRecientes(); return; }
    if ((r.conv || null) !== CONV) { fijarConv(r.conv); nav = navegacion; }
    cargarRecientes();
    if (!tras) await turnos(elegidas, modo, tarea);
    else if (tras.ias.length) await turnos(tras.ias, tras.modo);
  } catch (e) {
    if (navegacion !== nav) return;   // ya estás en otro chat: no pintar errores ni devolver texto/adjuntos aquí
    if (e.status === 404) { fijarConv(null); nav = navegacion; }   // se borró desde otra ventana: el próximo mensaje empieza una nueva
    if (!guardado) {   // no llegó al servidor: devolver lo escrito y los adjuntos para no perderlos
      if (nodo && nodo.div) {
        nodo.div.remove();
        salientes.forEach(([x, g]) => { x._guardada = g; });   // las respuestas siguen guardadas
        actualizarEncuestas(); actualizarReintentos();
      }
      if (!soloGuardadas) { texto.value = propio; ajustarAltura(); guardarBorrador(); }   // las respuestas siguen guardadas
      adjuntosEnviados.forEach(a => { pendientes.push(a); pintarPrevia(a); });
    }
    burbuja("Sistema", "⚠️ No se pudo enviar: " + e.message +
      (guardado ? "" : adjuntosEnviados.length
        ? (msg ? " Tu texto y tus adjuntos siguen listos para reenviar." : " Tus adjuntos siguen listos para reenviar.")
        : " Tu texto sigue en el cuadro."));
  }
  if (navegacion === nav) { bloquear(false, guardado); texto.focus(); }
}

// Sube un archivo tal cual al servidor. Devuelve {nombre, imagen, tamano}.
async function subirUno(f, signal = null) {
  const pedir = () => fetch("/subir?nombre=" + encodeURIComponent(f.name || "captura.png"),
    { method: "POST", headers: { "Content-Type": "application/octet-stream", ...CLAVE }, body: f, signal });
  let r = await pedir();
  if (r.status === 403 && !signal?.aborted && await renovarClave()) r = await pedir();
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.error || `El servidor respondió ${r.status}`);
  return d;
}

function pintarPrevia(adjunto, caja = null) {
  if (!caja) {
    caja = document.createElement("div"); caja.className = "previa";
    $("previas").append(caja);
  }
  caja.classList.remove("subiendo"); caja.innerHTML = ""; caja.title = "Clic para quitar";
  if (adjunto.imagen) {
    const i = document.createElement("img"); i.src = "/adjuntos/" + encodeURIComponent(adjunto.nombre); i.alt = "Vista previa: " + nombreVisible(adjunto.nombre); i.loading = "lazy"; caja.append(i);
  } else {
    const etiqueta = document.createElement("span"); etiqueta.className = "archivo";
    const ico = document.createElement("span"); ico.className = "archivo-icono"; ico.textContent = iconoArchivo(adjunto.nombre);
    const nom = document.createElement("span"); nom.className = "archivo-nombre"; nom.textContent = nombreVisible(adjunto.nombre);
    etiqueta.append(ico, nom);
    if (adjunto.tamano != null) {
      const peso = document.createElement("span"); peso.className = "archivo-peso"; peso.textContent = fmtBytes(adjunto.tamano);
      etiqueta.append(peso);
    }
    const x = document.createElement("span"); x.className = "archivo-quitar"; x.textContent = "✕";
    etiqueta.append(x); caja.append(etiqueta);
  }
  caja.onclick = async () => {
    pendientes = pendientes.filter(p => p !== adjunto); caja.remove();
    if (/^[0-9]+_contexto_[\p{L}\p{N}_-]+\.md$/u.test(adjunto.nombre)) {
      try { await post("/borrar-contexto", { nombre: adjunto.nombre }); }
      catch (e) { mostrarToast("No se pudo borrar el contexto descartado: " + e.message, "error"); }
    }
  };
  return caja;
}

// Sube cualquier tipo de archivo tal cual (sin base64). Las imágenes se ven en el chat; el resto, como enlace.
async function subir(archivos) {
  // Copia: el FileList del <input> es «vivo» y se vacía al limpiar el input mientras aún se sube el primero.
  for (const f of [...archivos]) {
    const nombre = f.name || "archivo";
    if (f.size > MAX_ADJUNTO) {
      mostrarToast(`⚠️ «${nombre}» pesa más de ${fmtBytes(MAX_ADJUNTO)}.`, "error", 6000);
      continue;
    }
    const ctrl = new AbortController();
    const caja = document.createElement("div"); caja.className = "previa subiendo"; caja.title = "Subiendo… pulsa ✕ para cancelar";
    const etiqueta = document.createElement("span"); etiqueta.className = "archivo";
    const ico = document.createElement("span"); ico.className = "archivo-icono"; ico.textContent = "⏳";
    const nom = document.createElement("span"); nom.className = "archivo-nombre"; nom.textContent = nombre;
    const cancelar = document.createElement("button");
    cancelar.type = "button"; cancelar.className = "archivo-quitar archivo-cancelar";
    cancelar.title = "Cancelar subida"; cancelar.setAttribute("aria-label", `Cancelar subida de ${nombre}`);
    cancelar.textContent = "✕";
    cancelar.onclick = e => { e.stopPropagation(); ctrl.abort(); };
    etiqueta.append(ico, nom, cancelar);
    caja.append(etiqueta); $("previas").append(caja);
    let d;
    subidasEnCurso++;
    try { d = await subirUno(f, ctrl.signal); }
    catch (e) {
      caja.remove();
      if (ctrl.signal.aborted || e.name === "AbortError") {
        mostrarToast(`Subida cancelada: «${nombre}».`, "info", 3000);
      } else {
        mostrarToast(`⚠️ No se pudo adjuntar «${nombre}»: ${e.message}`, "error", 6000);
      }
      continue;
    } finally { subidasEnCurso--; }
    const adjunto = { nombre: d.nombre, imagen: d.imagen, tamano: d.tamano };
    pendientes.push(adjunto);
    pintarPrevia(adjunto, caja);
  }
}

// ---------- menú "/" (skills y acciones, como en Claude) ----------
const paleta = $("paleta");
const elegirQuien = v => () => { $("quien").value = v; $("quien").dispatchEvent(new Event("change", { bubbles: true })); };
const consultasLocales = {
  costo: "Ver el cupo de llamadas de pago",
  contexto: "Ver cuánto historial cabe en el próximo turno",
  tareas: "Ver los turnos en curso y en espera",
  doctor: "Comprobar el equipo y las IAs conectadas",
};
async function consultarTurnos(comando) {
  const conv = CONV;
  let resultado;
  try {
    if (comando === "contexto" && !conv) resultado = "La conversación aún no tiene mensajes.";
    else {
      const d = await get(comando === "contexto" ? "/contexto?conv=" + encodeURIComponent(conv) : "/" + comando);
      if (comando === "costo") {
        const uso = Object.entries(d.uso).filter(([, u]) => u.turnos || u.tokens || u.coste);
        resultado = [resumenCupo(d.cupo), ...uso.map(([ia, u]) => {
          const coste = u.coste > 0 ? ` · ≈ $${u.coste.toFixed(4)}` : "";
          return `${NOMBRES_IA[ia] || ia} · ${fmtTok(u.tokens)} tokens · ${u.turnos} turnos${coste}`;
        })].join("\n");
      }
      if (comando === "contexto") resultado = `${d.mensajes} mensajes · ${d.tokens_aprox} tokens aprox.
${d.caracteres_enviados} de ${d.limite_caracteres} caracteres (${d.porcentaje} %). Mensajes omitidos: ${d.omitidos}.`;
      if (comando === "tareas") resultado = d.tareas.map(t => `${t.nombre} · ${t.titulo} · ${t.detenida ? "deteniéndose" : t.lanzada ? "en curso" : "en espera"} · ${t.segundos} s`).join("\n") || "No hay turnos activos.";
      if (comando === "doctor") resultado = [d.resumen, ...d.comprobaciones.map(c => `${c.estado} · ${c.nombre}: ${c.detalle}`)].join("\n");
    }
  } catch (err) {
    resultado = comando === "contexto" && err.status === 404 ? "La conversación aún no tiene mensajes." : err.message;
  }
  if (CONV === conv) burbuja("Sistema", "/" + comando + "\n" + resultado);
}
const ACCIONES = [
  { icono: "⑂", nombre: "/mejor-de-n", desc: "Comparar propuestas para una carpeta", hacer: activarMejorDeN },
  { icono: "⎇", nombre: "/rama", desc: "Trabajar en una rama Git aparte y entregar con commit y PR", hacer: () => window.espacioGit?.abrirCrear() },
  ...Object.entries(consultasLocales).map(([cmd, desc]) => ({ icono: "ⓘ", nombre: "/" + cmd, desc, hacer: () => consultarTurnos(cmd) })),
  { icono: "📎", nombre: "Adjuntar archivo", desc: "Imágenes, PDF, ZIP, código… (hasta 200 MB cada uno)", hacer: () => $("archivo").click() },
  { icono: "🔁", nombre: "Que conversen entre ellos", desc: "Cada IA opina sobre lo que dijo la otra", visible: () => iasActivas().length >= 2 && !$("debatir").disabled, hacer: () => $("debatir").click() },
  { icono: "👥", nombre: "Responden los dos", desc: "Claude y Gemini", visible: () => claudeActivo && geminiActivo, hacer: elegirQuien("ambos") },
  {
    icono: "👥",
    nombre: () => {
      const n = iasActivas().length;
      return n > 5 ? "Responden todas" : n === 5 ? "Responden los cinco" : n === 4 ? "Responden los cuatro" : "Responden los tres";
    },
    desc: () => iasActivas().map(id => NOMBRES_IA[id]).join(", "),
    visible: () => iasActivas().length >= 3 && iasActivas().length <= 10,
    hacer: elegirQuien("todos"),
  },
  { icono: "⚙️", nombre: "Ajustes", desc: "Modelos, tema y permisos", hacer: () => $("ajustes").click() },
  { icono: "🌓", nombre: "Cambiar tema (Auto / Claro / Oscuro)", desc: "Alterna entre modo automático, claro y oscuro", hacer: rotarTema },
  { icono: "🕘", nombre: "Reanudar conversación (resume)", desc: "Elige una conversación anterior y sigue donde la dejaste", visible: () => !$("historial-btn").disabled, hacer: () => { if (!$("historial-btn").disabled) abrirHistorial(); } },
  { icono: "🧹", nombre: "Nueva conversación", desc: "Empieza de cero; la actual queda en el historial", visible: () => !$("reiniciar").disabled, hacer: () => $("reiniciar").click() },
];
let opciones = [], sel = 0, token = null;   // token = {inicio, fin, q} del "/algo" que se está escribiendo
const info = $("paleta-info");

// Busca un "/algo" justo antes del cursor, al inicio o después de un espacio (ej. "hola /op").
function tokenEnCursor() {
  const fin = texto.selectionStart;
  if (fin !== texto.selectionEnd) return null;
  const m = texto.value.slice(0, fin).match(/(^|\s)\/([^\s\/]*)$/);
  return m ? { inicio: fin - m[2].length - 1, fin, q: m[2].toLowerCase() } : null;
}

function carpetaDeSkill(nombre) {
  for (const [carpeta, lista] of Object.entries(SKILLS_CARPETAS || {})) {
    if (Array.isArray(lista) && lista.includes(nombre)) return carpeta;
  }
  return "";
}

function filtrarPaleta() {
  token = tokenEnCursor();
  if (!token) return cerrarPaleta();
  const q = token.q, tiene = s => (s || "").toLowerCase().includes(q);
  const empieza = s => s.toLowerCase().split(":").pop().startsWith(q);
  const porNombre = SKILLS.filter(s => tiene(s.nombre)).sort((a, b) => empieza(b.nombre) - empieza(a.nombre));
  const porCarpeta = q ? SKILLS.filter(s => !tiene(s.nombre) && tiene(carpetaDeSkill(s.nombre))) : [];
  const porDesc = q ? SKILLS.filter(s => !tiene(s.nombre) && !tiene(carpetaDeSkill(s.nombre)) && tiene(s.descripcion)) : [];
  let skillsCoincidentes = [...porNombre, ...porCarpeta, ...porDesc].map(s => ({
    tipo: "skill", icono: "🧩", nombre: s.nombre, desc: s.descripcion, origen: s.origen, carpeta: carpetaDeSkill(s.nombre),
  }));
  if (skillsCoincidentes.some(s => s.carpeta)) {
    const ordenCarpetas = Object.keys(SKILLS_CARPETAS || {});
    const ordenadas = [];
    for (const c of ordenCarpetas) {
      ordenadas.push(...skillsCoincidentes.filter(s => s.carpeta === c));
    }
    ordenadas.push(...skillsCoincidentes.filter(s => !s.carpeta));
    skillsCoincidentes = ordenadas;
  }
  // Las acciones solo tienen sentido si el "/" está al inicio del mensaje.
  const acciones = texto.value.slice(0, token.inicio).trim() ? []
    : [...iasActivas().map(id => ({
        icono: monograma(fichaIa(id), NOMBRES_IA[id]).outerHTML,
        nombre: "Responde solo " + NOMBRES_IA[id], desc: "", hacer: elegirQuien(id),
      })), ...ACCIONES]
      .filter(a => !a.visible || a.visible())
      .map(a => ({ ...a, nombre: typeof a.nombre === "function" ? a.nombre() : a.nombre, desc: typeof a.desc === "function" ? a.desc() : a.desc }))
      .filter(a => tiene(a.nombre));
  opciones = [
    ...skillsCoincidentes,
    ...acciones.map(a => ({ ...a, tipo: "accion" })),
  ];
  const exacta = opciones.findIndex(o => o.tipo === "accion" && o.nombre === "/" + q);
  sel = Math.max(0, exacta); pintarPaleta();
}

const nombresConHerramientas = () => [
  ...(claudeActivo ? ["Claude"] : []),
  ...(geminiActivo ? ["Gemini"] : []),
  ...(codexActivo ? ["Codex"] : []),
];

function pintarPaleta() {
  paleta.innerHTML = ""; paleta.hidden = false;
  if (!opciones.length) { paleta.innerHTML = '<div class="vacio">Ninguna skill coincide</div>'; info.hidden = true; return; }
  let grupo = "";
  const listaH = nombresConHerramientas();
  const conHerramientas = listaH.length > 1
    ? listaH.slice(0, -1).join(", ") + " y " + listaH[listaH.length - 1]
    : (listaH[0] || "sin IAs con herramientas");
  const hayCarpetas = opciones.some(x => x.tipo === "skill" && x.carpeta);
  opciones.forEach((o, i) => {
    const clave = o.tipo === "accion" ? "accion" : (o.carpeta ? "carpeta:" + o.carpeta : "skill");
    if (clave !== grupo) {
      grupo = clave;
      const t = document.createElement("div"); t.className = "grupo";
      if (clave === "accion") {
        t.textContent = "Acciones";
      } else if (o.carpeta) {
        const total = opciones.filter(x => x.tipo === "skill" && x.carpeta === o.carpeta).length;
        t.textContent = `📁 ${o.carpeta} (${total})`;
      } else {
        const total = opciones.filter(x => x.tipo === "skill" && !x.carpeta).length;
        t.textContent = hayCarpetas ? `Sin carpeta · ${conHerramientas} (${total})` : `Skills · ${conHerramientas} (${total})`;
      }
      paleta.append(t);
    }
    const d = document.createElement("div");
    d.className = "opcion" + (i === sel ? " activa" : ""); d.setAttribute("role", "option");
    d.innerHTML = `<span class="icono">${o.icono}</span><span class="nombre"></span>`;
    d.querySelector(".nombre").textContent = o.nombre;
    d.onmousedown = e => { e.preventDefault(); elegir(o); };
    d.onmousemove = () => { if (sel !== i) { sel = i; marcarActiva(); } };
    paleta.append(d);
  });
  marcarActiva();
}

// Panel al costado con la descripción de la opción marcada (como en Claude web).
function mostrarInfo() {
  const o = opciones[sel], fila = paleta.querySelectorAll(".opcion")[sel];
  if (!o || !fila || (!o.desc && o.tipo !== "skill")) { info.hidden = true; return; }
  info.innerHTML = "";
  const p = document.createElement("p"); p.textContent = o.desc || "Sin descripción.";
  info.append(p);
  if (o.tipo === "skill") {
    const pie = document.createElement("div"); pie.className = "pie-info";
    const listaH = nombresConHerramientas();
    const prefijo = listaH.length ? `${listaH.join(" · ")}  —  ` : "";
    pie.textContent = `${prefijo}skill ${o.origen === "plugin" ? "de plugin" : "personal"}${o.carpeta ? ` · 📁 ${o.carpeta}` : ""}`;
    info.append(pie);
  }
  info.hidden = false;
  info.style.left = paleta.offsetLeft + paleta.offsetWidth + 8 + "px";
  // Alinea el panel con la fila marcada sin salirse por arriba de la paleta.
  const arriba = paleta.offsetTop + Math.max(0, fila.offsetTop - paleta.scrollTop);
  info.style.top = Math.min(arriba, paleta.offsetTop + paleta.offsetHeight - info.offsetHeight) + "px";
}

function marcarActiva() {
  paleta.querySelectorAll(".opcion").forEach((d, i) => d.classList.toggle("activa", i === sel));
  paleta.querySelectorAll(".opcion")[sel]?.scrollIntoView({ block: "nearest" });
  mostrarInfo();
}

function elegir(o) {
  const t = token || { inicio: 0, fin: texto.value.length };
  cerrarPaleta();
  if (o.tipo === "accion") {
    texto.value = texto.value.slice(0, t.inicio) + texto.value.slice(t.fin);
    guardarBorrador(); ajustarAltura();
    o.hacer();
    if (panel.hidden && panelHist.hidden && $("quien-popover").hidden) texto.focus();
  } else {
    const antes = texto.value.slice(0, t.inicio), despues = texto.value.slice(t.fin).replace(/^\S*/, "");
    const insertado = `/${o.nombre} `;
    texto.value = antes + insertado + despues.replace(/^\s+/, "");
    const pos = antes.length + insertado.length;
    texto.setSelectionRange(pos, pos);
    guardarBorrador(); ajustarAltura(); texto.focus();
  }
}

function cerrarPaleta() { paleta.hidden = true; info.hidden = true; opciones = []; token = null; }

// Borrador: se guarda por ventana (sessionStorage) para no perder lo escrito al recargar.
function guardarBorrador() { try { texto.value ? sessionStorage.setItem("borrador", texto.value) : sessionStorage.removeItem("borrador"); } catch {} }
texto.addEventListener("input", () => { ajustarAltura(); filtrarPaleta(); guardarBorrador(); });
texto.addEventListener("click", filtrarPaleta);
texto.addEventListener("keyup", e => { if (e.key === "ArrowLeft" || e.key === "ArrowRight" || e.key === "Home" || e.key === "End") filtrarPaleta(); });
paleta.addEventListener("scroll", mostrarInfo);
texto.addEventListener("blur", () => setTimeout(() => { if (document.activeElement !== texto) cerrarPaleta(); }, 120));
texto.addEventListener("keydown", e => {
  if (!paleta.hidden && opciones.length) {
    if (e.key === "ArrowDown") { e.preventDefault(); sel = (sel + 1) % opciones.length; return marcarActiva(); }
    if (e.key === "ArrowUp") { e.preventDefault(); sel = (sel - 1 + opciones.length) % opciones.length; return marcarActiva(); }
    if (e.key === "Enter" || e.key === "Tab") { e.preventDefault(); return elegir(opciones[sel]); }
  }
  if (e.key === "Escape") { if (!paleta.hidden) e.stopPropagation(); return cerrarPaleta(); }
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); enviar(); }
});
texto.addEventListener("paste", e => { const f = [...e.clipboardData.files]; if (f.length) { e.preventDefault(); subir(f); } });

// atajo: "/" en cualquier parte abre el menú (solo si no hay diálogos abiertos)
document.addEventListener("keydown", e => {
  const act = document.activeElement;
  if (e.key === "/" && !e.isComposing && !e.ctrlKey && !e.metaKey && !e.altKey && !hayDialogo() &&
      act !== texto && !act?.isContentEditable && !/INPUT|TEXTAREA|SELECT/.test(act?.tagName || "")) {
    // Agrega el "/" al final de lo que ya escribiste, sin borrarlo.
    e.preventDefault(); texto.focus();
    texto.value += (texto.value && !/\s$/.test(texto.value) ? " " : "") + "/";
    texto.setSelectionRange(texto.value.length, texto.value.length);
    ajustarAltura(); guardarBorrador(); filtrarPaleta();
  }
});

$("enviar").onclick = enviar;
$("parar").onclick = parar;
// Atajos globales. Ctrl+N lo reserva el navegador (ventana nueva), por eso Alt+N.
document.addEventListener("keydown", e => {
  if (e.isComposing) return;
  const tecla = e.key.toLowerCase();
  if (e.altKey && !e.ctrlKey && !e.metaKey && (tecla === "n" || e.code === "KeyN")) {
    e.preventDefault(); if (!hayDialogo() && !$("reiniciar").disabled) $("reiniciar").click();
  } else if ((e.ctrlKey || e.metaKey) && !e.altKey && tecla === "k") {
    e.preventDefault();
    if (!panelHist.hidden) cerrarHistorial(); else if (panel.hidden && !$("historial-btn").disabled) abrirHistorial();
  } else if (e.key === "Escape" && !e.ctrlKey && !e.altKey && !e.metaKey && !hayDialogo() && ($("panel-doc")?.hidden ?? true) && !$("parar").hidden) {
    e.preventDefault(); parar();    // Esc corta a la IA solo si no hay ningún diálogo, panel ni la paleta / abiertos
  }
});
$("debatir").onclick = async () => {
  if ($("enviar").disabled) return;
  const elegidas = quienes();
  if (elegidas.length < 2) {
    mostrarToast("Elige al menos dos IAs para que conversen entre ellas.", "aviso");
    return;
  }
  const nav = navegacion;
  bloquear(true);
  try {
    await turnos(elegidas, $("modo").value);
  } finally {
    if (navegacion === nav) { bloquear(false); texto.focus(); }
  }
};
// Nueva conversación: solo en esta ventana. La anterior queda guardada (🕘 Historial) y se crea la nueva
// con el primer mensaje. Las otras ventanas siguen con la suya.
$("reiniciar").onclick = () => {
  aperturaConv++;   // una apertura lenta en vuelo ya no debe pisar la pantalla nueva
  if (rondaCtrl) rondaCtrl.abort();
  fijarConv(null);
  quienTocado = false;
  $("quien").value = "";
  try { localStorage.removeItem("parley-equipo"); } catch {}
  document.dispatchEvent(new Event("parley:limpiar-equipo"));
  window.cerrarPanelDocumentos?.();
  chat.innerHTML = "";
  pintarGuardadas();
  reiniciarTiempos();
  pintarBienvenidaChat();
  texto.focus();
};

// ---------- historial de conversaciones (/resume) ----------
const panelHist = $("panel-historial");
let CONVERSACIONES = [];
const chatsSeleccionados = new Set();
const historialEsLateral = () => matchMedia("(min-width: 1000px)").matches;
function actualizarSeleccionChats() {
  const b = $("hist-combinar");
  b.disabled = chatsSeleccionados.size < 2;
  b.textContent = `Combinar seleccionados (${chatsSeleccionados.size})`;
}
$("hist-combinar").onclick = async () => {
  const b = $("hist-combinar"); b.disabled = true;
  try {
    const d = await post("/combinar-conversaciones", { ids: [...chatsSeleccionados] });
    chatsSeleccionados.clear();
    await abrirConversacion(d.conv);
    await abrirHistorial();
    if (!historialEsLateral()) cerrarHistorial(true);
    mostrarToast("Chat combinado creado. Los originales se conservan.", "info", 5000);
  } catch (e) { alert("No se pudo combinar: " + e.message); }
  finally { actualizarSeleccionChats(); }
};
function cuando(ts) {
  const d = new Date(ts * 1000), hoy = new Date();
  const hora = d.toLocaleTimeString("es", { hour: "2-digit", minute: "2-digit" });
  if (d.toDateString() === hoy.toDateString()) return "hoy " + hora;
  const ayer = new Date(hoy); ayer.setDate(hoy.getDate() - 1);
  if (d.toDateString() === ayer.toDateString()) return "ayer " + hora;
  return d.toLocaleDateString("es", { day: "numeric", month: "short", year: d.getFullYear() === hoy.getFullYear() ? undefined : "numeric" }) + " " + hora;
}
// Proyectos: "" = todos, SIN = solo las que no tienen proyecto. Se recuerda en esta ventana.
const SIN = "\u0000sin";
let FILTRO = "";
try { FILTRO = sessionStorage.getItem("proyecto") || ""; } catch {}
const proyectos = () => [...new Set(CONVERSACIONES.map(c => c.proyecto).filter(Boolean))].sort((a, b) => a.localeCompare(b, "es"));
function pintarFiltro() {
  const sel = $("hist-proyecto"), lista = proyectos();
  if (FILTRO && FILTRO !== SIN && !lista.includes(FILTRO)) FILTRO = "";
  const cuenta = p => CONVERSACIONES.filter(c => p === SIN ? !c.proyecto : c.proyecto === p).length;
  sel.innerHTML = "";
  const op = (v, t) => { const o = document.createElement("option"); o.value = v; o.textContent = t; sel.append(o); };
  op("", `📁 Todos los proyectos (${CONVERSACIONES.length})`);
  lista.forEach(p => op(p, `📁 ${p} (${cuenta(p)})`));
  if (lista.length && (cuenta(SIN) || FILTRO === SIN)) op(SIN, `Sin proyecto (${cuenta(SIN)})`);
  sel.value = FILTRO;
}
// Mueve una conversación a un proyecto (o la saca). Muestra un selector en la propia fila.
function elegirProyecto(c, fila) {
  const sel = document.createElement("select"); sel.className = "hist-elegir";
  const op = (v, t) => { const o = document.createElement("option"); o.value = v; o.textContent = t; sel.append(o); };
  op("\u0000", "Mover a…"); op("", "— Sin proyecto —");
  proyectos().forEach(p => op(p, "📁 " + p));
  op("\u0000nuevo", "＋ Nuevo proyecto…");
  sel.onclick = e => e.stopPropagation();
  sel.onchange = async () => {
    let p = sel.value;
    if (p === "\u0000") return;
    if (p === "\u0000nuevo") { p = (prompt("Nombre del proyecto nuevo:") || "").trim(); if (!p) return pintarHistorial(); }
    try { c.proyecto = (await post("/mover-conversacion", { id: c.id, proyecto: p })).proyecto; }
    catch (e) { alert("No se pudo mover: " + e.message); }
    pintarFiltro(); pintarHistorial();
  };
  sel.onblur = () => setTimeout(() => sel.isConnected && pintarHistorial(), 150);
  fila.querySelector(".hist-mover").replaceWith(sel); sel.focus();
}
// Cambia el nombre en la propia fila: Enter guarda, Esc o salir del campo cancela. Vacío = el automático.
function renombrar(c, fila) {
  const t = fila.querySelector(".hist-titulo"), campo = document.createElement("input");
  campo.className = "hist-renombrando"; campo.value = c.titulo; campo.maxLength = 120;
  campo.setAttribute("aria-label", "Nuevo nombre de la conversación");
  campo.onclick = e => e.stopPropagation();
  let hecho = false;
  const cerrar = () => { if (!hecho) { hecho = true; pintarHistorial(); } };
  campo.onkeydown = async e => {
    if (e.key === "Escape") { e.stopPropagation(); return cerrar(); }
    if (e.key !== "Enter" || e.isComposing) return;
    e.preventDefault(); hecho = true;
    try { c.titulo = (await post("/renombrar-conversacion", { id: c.id, titulo: campo.value })).titulo; cargaConvs++; }
    catch (err) { alert("No se pudo cambiar el nombre: " + err.message); }
    pintarHistorial(); pintarRecientes();
  };
  campo.onblur = () => setTimeout(cerrar, 150);
  t.replaceChildren(campo); campo.focus(); campo.select();
}
// Descarga la conversación (el servidor la arma; aquí solo se guarda el archivo).
async function exportarConversacion(c, formato) {
  try {
    const d = await post("/exportar-conversacion", { id: c.id, formato });
    const url = URL.createObjectURL(new Blob([d.contenido], { type: formato === "json" ? "application/json" : "text/markdown" }));
    const a = document.createElement("a"); a.href = url; a.download = d.nombre;
    document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
  } catch (e) { alert("No se pudo exportar: " + e.message); }
}
async function exportarTodas(formato) {
  const btn = $("hist-exportar-todas");
  if (btn) btn.disabled = true;
  try {
    const d = await post("/exportar-todas", { formato });
    const url = URL.createObjectURL(new Blob([d.contenido], { type: formato === "json" ? "application/json" : "text/markdown" }));
    const a = document.createElement("a"); a.href = url; a.download = d.nombre;
    document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
    mostrarToast(`Exportadas ${d.total} conversaciones.`, "info", 4000);
  } catch (e) { alert("No se pudo exportar: " + e.message); }
  finally { if (btn) btn.disabled = false; }
}
function elegirFormatoTodas() {
  const btn = $("hist-exportar-todas");
  if (!btn || btn.disabled) return;
  const sel = document.createElement("select");
  sel.id = "hist-exportar-todas-formato";
  sel.className = "hist-elegir";
  sel.setAttribute("aria-label", "Formato para exportar todas las conversaciones");
  [["\u0000", "Descargar todas como…"], ["md", "Markdown (.md)"], ["json", "JSON (.json)"]].forEach(([v, t]) => {
    const o = document.createElement("option"); o.value = v; o.textContent = t; sel.append(o);
  });
  let hecho = false;
  const restaurar = (enfocar = false) => {
    if (hecho) return;
    hecho = true;
    if (sel.isConnected) sel.replaceWith(btn);
    if (enfocar) btn.focus();
  };
  sel.onkeydown = e => { if (e.key === "Escape") { e.stopPropagation(); restaurar(true); } };
  sel.onchange = async () => {
    const formato = sel.value;
    restaurar(false);
    if (formato !== "\u0000") await exportarTodas(formato);
  };
  sel.onblur = () => setTimeout(() => restaurar(false), 150);
  btn.replaceWith(sel);
  sel.focus();
}
$("hist-exportar-todas")?.addEventListener("click", elegirFormatoTodas);
function elegirFormato(c, fila) {
  const sel = document.createElement("select"); sel.className = "hist-elegir";
  [["\u0000", "Descargar como…"], ["md", "Markdown (.md)"], ["json", "JSON (.json)"]].forEach(([v, t]) => {
    const o = document.createElement("option"); o.value = v; o.textContent = t; sel.append(o);
  });
  sel.onclick = e => e.stopPropagation();
  sel.onchange = async () => { if (sel.value !== "\u0000") await exportarConversacion(c, sel.value); pintarHistorial(); };
  sel.onblur = () => setTimeout(() => sel.isConnected && pintarHistorial(), 150);
  fila.querySelector(".hist-exportar").replaceWith(sel); sel.focus();
}
// «Llevar a otra IA»: el servidor guarda la transcripción completa como adjunto y devuelve el primer mensaje;
// aquí se abre un chat nuevo con ese texto y el adjunto listos (no se envía nada solo).
async function llevarContexto(c, ia) {
  try {
    const d = await post("/llevar-contexto", { id: c.id, ia });
    fijarConv(null); chat.innerHTML = ""; reiniciarTiempos();
    const selector = $("quien");
    if (ia === "todos" || [...selector.options].some(o => o.value === ia && !o.disabled && !o.hidden)) {
      selector.value = ia;
      selector.dispatchEvent(new Event("change", { bubbles: true }));
    }
    pendientes = [{ nombre: d.adjunto, imagen: false, tamano: d.tamano }];
    $("previas").innerHTML = ""; pintarPrevia(pendientes[0]);
    texto.value = d.texto; ajustarAltura(); guardarBorrador();
    cerrarHistorial(true); texto.focus();
    mostrarToast(d.recortado ? "Chat nuevo listo: va el tramo reciente y la transcripción completa adjunta." : "Chat nuevo listo con el contexto. Revisa y envía.", "info", 6000);
  } catch (e) { alert("No se pudo llevar el contexto: " + e.message); }
}
function elegirIADestino(c, fila) {
  const sel = document.createElement("select"); sel.className = "hist-elegir";
  const nombres = NOMBRES_IA;
  const activas = [...$("quien").options].filter(o => nombres[o.value] && !o.disabled && !o.hidden);
  const destinos = [["\u0000", "Llevar a…"], ...activas.map(o => [o.value, nombres[o.value]])];
  if (activas.length > 1 && activas.length <= 10) destinos.push(["todos", "Todas las activas"]);
  destinos.forEach(([v, t]) => {
    const o = document.createElement("option"); o.value = v; o.textContent = t; sel.append(o);
  });
  sel.onclick = e => e.stopPropagation();
  sel.onchange = async () => { if (sel.value !== "\u0000") await llevarContexto(c, sel.value); else pintarHistorial(); };
  sel.onblur = () => setTimeout(() => sel.isConnected && pintarHistorial(), 150);
  fila.querySelector(".hist-llevar").replaceWith(sel); sel.focus();
}
function pintarHistorial() {
  const q = $("hist-buscar").value.trim().toLowerCase(), lista = $("hist-lista");
  const vistas = CONVERSACIONES.filter(c => c.titulo.toLowerCase().includes(q) &&
    (!FILTRO || (FILTRO === SIN ? !c.proyecto : c.proyecto === FILTRO)));
  actualizarSeleccionChats();
  lista.innerHTML = "";
  if (!vistas.length) {
    lista.innerHTML = `<div class="hist-vacio">${CONVERSACIONES.length ? "Ninguna coincide." : "Aún no hay conversaciones guardadas. Se guardan solas desde tu próximo mensaje."}</div>`;
    return;
  }
  vistas.forEach(c => {
    const actual = c.id === CONV;
    const f = document.createElement("div"); f.className = "hist-fila" + (actual ? " actual" : "");
    f.innerHTML = '<div class="hist-info"><div class="hist-titulo"></div><div class="hist-meta"></div></div>' +
      '<button class="hist-renombrar" title="Cambiar el nombre">✏️</button><button class="hist-exportar" title="Descargar esta conversación">⬇</button>' +
      '<button class="hist-llevar" title="Llevar este contexto a otra IA (chat nuevo)">↪</button><button class="hist-mover" title="Mover a un proyecto">📁</button><button class="hist-borrar" title="Borrar esta conversación">🗑</button>';
    const elegir = document.createElement("input");
    elegir.type = "checkbox"; elegir.className = "hist-seleccionar";
    elegir.setAttribute("aria-label", `Seleccionar ${c.titulo} para combinar`);
    elegir.checked = chatsSeleccionados.has(c.id);
    elegir.disabled = !!c.respondiendo;
    elegir.onchange = () => {
      if (elegir.checked) chatsSeleccionados.add(c.id); else chatsSeleccionados.delete(c.id);
      actualizarSeleccionChats();
    };
    f.prepend(elegir);
    f.querySelector(".hist-titulo").textContent = c.titulo;
    if (c.proyecto && !FILTRO) {
      const etiqueta = document.createElement("span"); etiqueta.className = "hist-etiqueta"; etiqueta.textContent = c.proyecto;
      f.querySelector(".hist-titulo").prepend(etiqueta);
    }
    f.querySelector(".hist-mover").onclick = e => { e.stopPropagation(); elegirProyecto(c, f); };
    f.querySelector(".hist-renombrar").onclick = e => { e.stopPropagation(); renombrar(c, f); };
    f.querySelector(".hist-exportar").onclick = e => { e.stopPropagation(); elegirFormato(c, f); };
    f.querySelector(".hist-llevar").onclick = e => { e.stopPropagation(); elegirIADestino(c, f); };
    f.querySelector(".hist-meta").textContent = `${cuando(c.actualizada)} · ${c.mensajes} mensaje${c.mensajes === 1 ? "" : "s"}` + (actual ? " · en esta ventana" : "") + (c.respondiendo ? " · respondiendo…" : "");
    const info = f.querySelector(".hist-info");
    info.tabIndex = 0; info.setAttribute("role", "button");
    info.onclick = () => reanudar(c);
    info.onkeydown = e => {
      if (e.target === info && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); reanudar(c); }
    };
    f.querySelector(".hist-borrar").onclick = e => { e.stopPropagation(); borrarConversacion(c); };
    lista.append(f);
  });
}
let focoAntesDialogo = null;
function actualizarInertDialogos() {
  const lateral = historialEsLateral();
  const modalAbierto = (!panelHist.hidden && !lateral) || !panel.hidden;
  document.body.classList.toggle("historial-lateral", !panelHist.hidden && lateral);
  panelHist.setAttribute("role", lateral ? "complementary" : "dialog");
  if (lateral) panelHist.removeAttribute("aria-modal"); else panelHist.setAttribute("aria-modal", "true");
  panelHist.inert = !panel.hidden;
  [$("barra-lateral"), document.querySelector("header"), $("banner-actualizacion"), chat, $("barra-ronda"), document.querySelector("footer"), $("panel-doc"), $("cuotas")]
    .forEach(el => { if (el) el.inert = modalAbierto; });
}
function devolverFocoDialogo(forzarTexto = false) {
  const prev = focoAntesDialogo;
  focoAntesDialogo = null;
  if (!forzarTexto && prev && prev.isConnected && !prev.disabled && !prev.closest("[hidden]")) prev.focus();
  else texto.focus();
}
async function abrirHistorial() {
  if (typeof cuotasPanel !== "undefined" && cuotasPanel && !cuotasPanel.hidden && !historialEsLateral()) alternarCuotas(false);
  if (panelHist.hidden && panel.hidden) focoAntesDialogo = document.activeElement;
  panel.hidden = true;
  cerrarPaleta();
  panelHist.hidden = false;
  actualizarInertDialogos();
  $("hist-buscar").value = "";
  $("hist-buscar").focus();
  $("hist-lista").innerHTML = '<div class="hist-vacio">Cargando…</div>';
  const carga = ++cargaConvs;
  try {
    const lista = (await get("/conversaciones")).conversaciones || [];
    if (carga !== cargaConvs) return;
    CONVERSACIONES = lista;
    for (const id of chatsSeleccionados) if (!CONVERSACIONES.some(c => c.id === id)) chatsSeleccionados.delete(id);
    pintarFiltro(); pintarHistorial(); pintarRecientes();
    if (!panelHist.hidden) $("hist-buscar").focus();
  } catch (e) { if (carga === cargaConvs) $("hist-lista").innerHTML = '<div class="hist-vacio">No pude leer el historial. ¿Reiniciaste el servidor?</div>'; }
}
const cerrarHistorial = (forzarTexto = false) => {
  if (panelHist.hidden) return;
  panelHist.hidden = true;
  actualizarInertDialogos();
  devolverFocoDialogo(forzarTexto);
};
// Pinta una conversación guardada en esta ventana (al elegirla en el historial o al recargar).
let aperturaConv = 0;
// Devuelve false si la apertura quedó descartada (pulsaste otro chat, nueva o borraste): quien llama no debe tocar la pantalla.
async function abrirConversacion(id) {
  const turno = ++aperturaConv;
  const d = await post("/reanudar", { id });
  if (turno !== aperturaConv) return false;   // pulsaste otro chat mientras cargaba este: gana el último
  if (rondaCtrl) rondaCtrl.abort();
  fijarConv(d.conv);
  const nav = navegacion;
  document.dispatchEvent(new CustomEvent("parley:conv", { detail: { skills: d.skills_fijas || [] } }));
  window.cerrarPanelDocumentos?.(); chat.innerHTML = ""; d.historial.forEach(m => burbuja(m.autor, m.texto, m));
  for (const propuesta of propuestasPorChat.get(d.conv) || []) pintarPropuestas(propuesta, d.conv);
  actualizarEncuestas();
  reiniciarTiempos(d.tiempos, d.historial);
  chat.scrollTop = chat.scrollHeight;
  if (d.ronda && d.ronda.activa) {
    bloquear(true);
    leerRonda(d.conv, d.ronda.desde, d.ronda.ias).finally(() => {
      if (navegacion === nav) { bloquear(false); texto.focus(); }
    });
  } else if (d.respondiendo) {   // respaldo por si una IA se lanzó con /responder directamente
    $("parar").hidden = false;
    burbuja("Sistema", "ℹ️ Una IA sigue respondiendo en esta conversación. Su respuesta se guardará aquí; vuelve a abrirla en 🕘 Historial cuando termine, o pulsa ⏹ Parar.");
  } else {
    bloquear(false);
  }
  return true;
}
async function reanudar(c) {
  if (typeof cuotasPanel !== "undefined" && cuotasPanel && !cuotasPanel.hidden) alternarCuotas(false);
  if (c.id === CONV) { aperturaConv++; if (!historialEsLateral()) cerrarHistorial(true); return; }   // volver a pulsar el actual descarta una apertura lenta
  const turno = aperturaConv + 1;   // la que lanza abrirConversacion a continuación
  try {
    if (!await abrirConversacion(c.id)) return;
    if (historialEsLateral()) { pintarHistorial(); texto.focus(); } else cerrarHistorial(true);
  }
  catch (e) { if (turno === aperturaConv) alert("No se pudo reanudar: " + e.message); }
}
async function borrarConversacion(c) {
  if (!confirm(`¿Borrar «${c.titulo}»? No se puede deshacer.`)) return;
  try {
    try { await post("/borrar-conversacion", { id: c.id }); }
    catch (e) {
      if (e.codigo !== "cambios_sin_commit") throw e;
      if (!confirm(e.message + "\n\n¿Borrarla igualmente y perder esos cambios? La rama se conserva.")) return;
      await post("/borrar-conversacion", { id: c.id, descartar_cambios: true });
    }
    if (c.id === CONV) { aperturaConv++; fijarConv(null); chat.innerHTML = ""; reiniciarTiempos(); pintarBienvenidaChat(); }
    chatsSeleccionados.delete(c.id);
    cargaConvs++;
    CONVERSACIONES = CONVERSACIONES.filter(x => x.id !== c.id); pintarHistorial(); pintarRecientes();
  } catch (e) { alert("No se pudo borrar: " + e.message); }
}
matchMedia("(min-width: 1000px)").addEventListener("change", actualizarInertDialogos);
// ---------- barra lateral (pantalla 01): atajos que reutilizan los botones y el historial existentes ----------
const barraLateral = $("barra-lateral"), fondoBarra = $("barra-lateral-fondo");
const barraEsCajon = () => matchMedia("(max-width: 900px)").matches;
function ponerBarra(abierta, recordar = true) {
  barraLateral.classList.toggle("colapsada", !abierta);
  fondoBarra.classList.toggle("abierta", abierta && barraEsCajon());
  $("bl-abrir").hidden = abierta;
  if (recordar && !barraEsCajon()) try { localStorage.setItem("barra-lateral", abierta ? "1" : "0"); } catch {}
}
let cargaConvs = 0;
function pintarRecientes() {
  const caja = $("bl-recientes");
  if (!caja) return;
  caja.innerHTML = "";
  CONVERSACIONES.slice(0, 8).forEach(c => {
    const b = document.createElement("button"); b.type = "button"; b.className = "bl-item bl-item-conv";
    const actual = c.id === CONV; if (actual) b.classList.add("activo");
    if (actual) { const i = document.createElement("span"); i.className = "bl-indicador"; b.append(i); }
    const t = document.createElement("span"); t.className = "bl-texto"; t.textContent = c.titulo; t.title = c.titulo;
    b.append(t);
    b.onclick = async () => {
      if (typeof cuotasPanel !== "undefined" && cuotasPanel && !cuotasPanel.hidden) alternarCuotas(false);
      await reanudar(c);
      pintarRecientes();
      if (barraEsCajon()) ponerBarra(false);
    };
    caja.append(b);
  });
}
async function cargarRecientes() {
  const carga = ++cargaConvs;
  try {
    const lista = (await get("/conversaciones")).conversaciones || [];
    if (carga !== cargaConvs) return;
    CONVERSACIONES = lista;
    pintarRecientes();
    if (!panelHist.hidden) { pintarFiltro(); pintarHistorial(); }
  } catch {}
}
$("bl-nuevo").onclick = () => {
  if (typeof cuotasPanel !== "undefined" && cuotasPanel && !cuotasPanel.hidden) alternarCuotas(false);
  $("reiniciar").click();
  if (barraEsCajon()) ponerBarra(false);
};
$("grafo-btn").onclick = () => {
  if (!CONV) return mostrarToast("Abre una conversación para ver su ronda.");
  window.open(`/grafo?conv=${encodeURIComponent(CONV)}`, "_blank", "noopener");
};
$("bl-historial").onclick = () => { if (barraEsCajon()) ponerBarra(false, false); $("historial-btn").click(); };
$("bl-permisos").onclick = () => {
  if (barraEsCajon()) ponerBarra(false);
  if (!panel.hidden) cerrarAjustes();
  if (typeof cuotasPanel !== "undefined" && cuotasPanel && !cuotasPanel.hidden) alternarCuotas(false);
  abrirPermisosPopover(true);
};
$("bl-uso").addEventListener("click", () => { if (barraEsCajon()) ponerBarra(false); });
$("bl-ajustes").onclick = () => { $("ajustes").click(); if (barraEsCajon()) ponerBarra(false); };
$("bl-cerrar").onclick = () => ponerBarra(false);
$("bl-abrir").onclick = () => ponerBarra(true);
fondoBarra.onclick = () => ponerBarra(false);
{
  let guardado = null; try { guardado = localStorage.getItem("barra-lateral"); } catch {}
  ponerBarra(barraEsCajon() ? false : guardado !== "0", false);
  cargarRecientes();
}
// Al cruzar los 900 px sin recargar: cajón cerrado en estrecho; en ancho se recupera la preferencia guardada.
matchMedia("(max-width: 900px)").addEventListener("change", () => {
  let guardado = null; try { guardado = localStorage.getItem("barra-lateral"); } catch {}
  ponerBarra(barraEsCajon() ? false : guardado !== "0", false);
});
$("historial-btn").onclick = () => panelHist.hidden ? abrirHistorial() : cerrarHistorial();
$("cerrar-historial").onclick = cerrarHistorial;
$("hist-buscar").oninput = pintarHistorial;
$("hist-proyecto").onchange = e => {
  FILTRO = e.target.value; pintarHistorial();
  try { sessionStorage.setItem("proyecto", FILTRO); } catch {}
};
// Importar la exportación oficial de claude.ai (Ajustes → Privacidad → Exportar datos).
$("hist-importar").onclick = () => $("hist-zip").click();
$("hist-zip").onchange = async e => {
  const lista = [...e.target.files]; e.target.value = "";   // puede ser un ZIP o varios (exportación por partes)
  if (!lista.length) return;
  const boton = $("hist-importar"); boton.disabled = true; boton.textContent = "⏳ Importando…";
  try {
    const nombres = [];
    for (const f of lista) nombres.push((await subirUno(f)).nombre);
    const r = await post("/importar-claude-web", { nombres });
    let aviso = `Importadas ${r.importadas} conversaciones de claude.ai` +
      (r.con_proyecto ? ` (${r.con_proyecto} con su proyecto)` : "") + ".";
    if (r.ya_estaban) aviso += ` ${r.ya_estaban} ya estaban` + (r.actualizadas ? ` (${r.actualizadas} actualizadas con lo nuevo de claude.ai)` : "") + ".";
    if (r.sin_conversaciones) aviso = `Se leyeron ${r.proyectos} proyectos, pero no venían conversaciones: falta conversations-000.zip (puedes subirlo luego; no se duplica nada).`;
    if (r.importadas && !r.con_proyecto) aviso += " La exportación no dice a qué proyecto pertenece cada chat: puedes moverlos con 📁.";
    if (r.proyectos_guardados) aviso += `\n\nLas instrucciones y documentos de ${r.proyectos_guardados} proyecto(s) quedaron en ${r.carpeta_proyectos}: las IAs los leen cuando sigues uno de esos chats aquí.`;
    alert(aviso);
    await abrirHistorial();
  } catch (err) { alert("No se pudo importar: " + err.message); }
  boton.disabled = false; boton.textContent = "⬇ Importar de claude.ai";
};
document.addEventListener("keydown", e => { if (e.key === "Escape" && !panelHist.hidden) cerrarHistorial(); });
$("adjuntar").onclick = () => $("archivo").click();
$("archivo").onchange = e => { subir(e.target.files); e.target.value = ""; };

// arrastrar y soltar imágenes
document.addEventListener("dragover", e => { e.preventDefault(); document.body.classList.add("zona-soltar"); });
document.addEventListener("dragleave", e => { if (!e.relatedTarget) document.body.classList.remove("zona-soltar"); });
document.addEventListener("drop", e => {
  e.preventDefault(); document.body.classList.remove("zona-soltar");
  const dt = e.dataTransfer;
  let archivos = [...(dt.files || [])];
  // Algunos gestores de archivos (Linux/Wayland) dejan `files` vacío: probar con `items`.
  if (!archivos.length && dt.items) archivos = [...dt.items].filter(i => i.kind === "file").map(i => i.getAsFile()).filter(Boolean);
  if (archivos.length) { subir(archivos); return; }
  mostrarToast("⚠️ El navegador no entregó el archivo al soltarlo (pasa con algunos gestores de archivos en Linux). Usa el botón 📎 o pega con Ctrl+V.", "aviso", 6500);
});

// ajustes
const CASILLAS = ["claude_puede_editar", "gemini_puede_editar", "codex_puede_editar", "acceso_pc", "sin_permisos", "windows_permitir_shell"];
const panel = $("panel-ajustes");
let mcpsGuardados = [];
let mcpsElegidos = new Set();
let mcpsCargados = false;
let cargaMcps = 0;
async function cargarMcps() {
  const carga = ++cargaMcps;
  mcpsCargados = false;
  mcpsElegidos = new Set(mcpsGuardados);
  const lista = $("mcp-lista"), estado = $("mcp-estado");
  lista.replaceChildren();
  estado.textContent = "Cargando servidores MCP…";
  try {
    const r = await fetch("/mcps", { headers: CLAVE });
    if (!r.ok) throw new Error();
    const d = await r.json();
    if (!Array.isArray(d.servidores) || typeof d.bwrap !== "boolean") throw new Error();
    if (carga !== cargaMcps) return;
    const disponibles = new Map(d.servidores
      .filter(m => m && typeof m.nombre === "string" && /^[A-Za-z0-9._-]{1,64}$/.test(m.nombre))
      .map(m => [m.nombre, m]));
    const nombres = [...new Set([...disponibles.keys(), ...mcpsElegidos])].sort();
    for (const nombre of nombres) {
      const m = disponibles.get(nombre);
      const fila = document.createElement("label");
      fila.className = "interruptor";
      const casilla = document.createElement("input");
      casilla.type = "checkbox";
      casilla.checked = mcpsElegidos.has(nombre);
      casilla.onchange = () => {
        if (casilla.checked && mcpsElegidos.size >= 10) {
          casilla.checked = false;
          estado.textContent = "Puedes permitir como máximo 10 servidores MCP.";
          return;
        }
        if (casilla.checked) mcpsElegidos.add(nombre);
        else mcpsElegidos.delete(nombre);
        estado.textContent = "Cambios sin guardar — pulsa Guardar para aplicar.";
      };
      const clis = Array.isArray(m?.clis) ? m.clis.filter(c => ["claude", "gemini"].includes(c)).join(", ") : "";
      const detalle = m ? `${clis}${["http", "stdio"].includes(m.transporte) ? " · " + m.transporte : ""}` : "No disponible; puedes desactivarlo";
      fila.append(casilla, document.createElement("span"), document.createTextNode(`${nombre} — ${detalle}`));
      lista.append(fila);
    }
    mcpsCargados = true;
    estado.textContent = (nombres.length ? "Solo se muestran nombres y tipos de conexión." : "No hay servidores MCP configurados en tu cuenta.")
      + (d.bwrap ? "" : " Sin bwrap ninguna IA usa MCP.");
  } catch {
    if (carga !== cargaMcps) return;
    estado.textContent = "No se pudo cargar la lista MCP. El servidor puede no admitirla todavía. Tu selección guardada se conserva.";
  }
}
let versionCupo = 0;
let limiteGuardado;
function resumenCupo(c) {
  if (c.danado) return "El archivo del cupo está dañado. Guarda un límite para desbloquear las llamadas de pago.";
  return c.autorizadas === null ? `${c.usadas} llamadas usadas · sin límite`
    : `${c.usadas} de ${c.autorizadas} llamadas usadas · ${c.restantes} restantes`;
}
async function actualizarCupo(accion) {
  const campo = $("cupo-limite");
  const estado = $("cupo-estado");
  const controles = $("cupo-controles");
  if (accion === "guardar" && !campo.reportValidity()) return;
  const reiniciar = accion === "reiniciar";
  $("cupo-confirmacion").hidden = true;
  const version = ++versionCupo;
  controles.disabled = true;
  estado.textContent = "Consultando cupo…";
  try {
    const c = accion === "leer" ? (await get("/costo")).cupo : await post("/cupo", {
      autorizadas: reiniciar ? limiteGuardado : campo.value === "" ? null : campo.valueAsNumber, reiniciar
    });
    if (version !== versionCupo) return;
    limiteGuardado = c.autorizadas;
    campo.value = limiteGuardado ?? "";
    estado.textContent = resumenCupo(c);
    $("cupo-reiniciar").disabled = !!c.danado || !c.usadas;
    controles.disabled = false;
  } catch (err) {
    if (version !== versionCupo) return;
    estado.textContent = err.message;
    controles.disabled = accion === "leer";
  }
}
$("cupo-guardar").onclick = () => actualizarCupo("guardar");
$("cupo-reiniciar").onclick = () => {
  $("cupo-confirmacion").hidden = false;
  $("cupo-cancelar").focus();
};
$("cupo-cancelar").onclick = () => {
  $("cupo-confirmacion").hidden = true;
  $("cupo-reiniciar").focus();
};
$("cupo-confirmar").onclick = () => actualizarCupo("reiniciar");

function abrirAjustes(ia) {   // `ia`: si viene de un botón de modelo, resalta la columna de esa IA
  if (typeof cuotasPanel !== "undefined" && cuotasPanel && !cuotasPanel.hidden) alternarCuotas(false);
  if (panel.hidden && panelHist.hidden) focoAntesDialogo = document.activeElement;
  panelHist.hidden = true;
  cerrarPaleta();
  elegido = structuredClone(guardado);
  // Un «Otro modelo» escrito y descartado en una apertura anterior no debe colarse al guardar: pintarModelos() rellena lo guardado.
  ["claude_modelo_otro", "gemini_modelo_otro", "codex_modelo_otro", "aistudio_modelo_otro"].forEach(id => { if ($(id)) $(id).value = ""; });
  actualizarCupo("leer");
  cargarMcps();
  if (PERMISOS_GUARDADOS) {
    CASILLAS.forEach(id => { if ($(id)) $(id).checked = !!PERMISOS_GUARDADOS[id]; });
    pintarAvisosPermisos();
  }
  $("consentimiento_terceros").checked = !!guardado.consentimiento;
  panel.hidden = false;
  $("bl-ajustes")?.classList.add("activo");
  actualizarInertDialogos();
  pintarModelos(); pintarRecursos(); cargarModelos(true); refrescarEstado(); pintarActualizacion();
  $("cerrar-ajustes").focus();
  if (typeof ia === "string") resaltarIA(ia);
}
// Marca un momento la columna de la IA cuyo botón de modelo se pulsó, para ver dónde cambiarlo.
function resaltarIA(ia) {
  const col = document.querySelector(`.aj-ia.${CSS.escape(ia)}`);
  if (!col) return;
  col.scrollIntoView({ block: "nearest", inline: "center" });
  col.classList.add("enfocada");
  setTimeout(() => col.classList.remove("enfocada"), 1800);
}
function cerrarAjustes() {
  if (panel.hidden) return;
  panel.hidden = true;
  $("bl-ajustes")?.classList.remove("activo");
  actualizarInertDialogos();
  devolverFocoDialogo();
}
$("ajustes").onclick = () => panel.hidden ? abrirAjustes() : cerrarAjustes();
$("cerrar-ajustes").onclick = cerrarAjustes;
// ---- Selector rápido de modelo (pantalla 03): popover anclado a la pastilla; guarda al momento ----
const NOMBRE_IA_MODELO = { claude: "Claude", gemini: "Gemini", codex: "Codex", deepseek: "OpenRouter free", aistudio: "Gemini AI Studio" };
const SUB_IA_MODELO = { claude: "Claude Code · CLI local", gemini: "Antigravity · CLI local", codex: "Codex CLI · local",
  deepseek: "Vía OmniRoute · modelo fijo", aistudio: "Vía OmniRoute · API gratuita" };
const AYUDA_ESFUERZO = {
  "": "Lo decide la propia herramienta según la tarea.",
  none: "Responde directo, sin pensar antes.", minimal: "Piensa lo mínimo antes de responder.",
  low: "Piensa poco: más rápido y con menos consumo.", medium: "Piensa lo necesario sin alargar la espera ni el consumo.",
  high: "Piensa más a fondo: mejor en tareas difíciles, tarda más.", xhigh: "Razona muy a fondo; tarda y gasta bastante más.",
  max: "Lo máximo posible: para los problemas más duros.", ultra: "El nivel más alto de Codex; el más lento.",
};
let mpBoton = null;
const mpPop = document.createElement("div");
mpPop.id = "modelo-popover"; mpPop.className = "modelo-popover"; mpPop.hidden = true;
mpPop.setAttribute("role", "dialog");
document.body.append(mpPop);

// Opciones de modelo y de esfuerzo de una IA, a partir de lo que mandó /modelos y de lo guardado.
function opcionesModelo(ia) {
  const c = guardado;
  if (ia === "claude") {
    const alias = LISTA.claude.filter(m => !m.id.startsWith("claude-"));
    const lista = [{ id: "", nombre: "Por defecto", desc: DESC_ES.default }, ...alias.filter(m => m.id !== "default").map(m => ({ id: m.id, nombre: m.nombre, desc: DESC_ES[m.id] || m.desc }))];
    const info = claudeInfo(c.claude);
    const niv = info && Array.isArray(info.niveles) && info.niveles.length ? info.niveles : ORDEN_NIVEL;
    return { lista, actual: c.claude === "default" ? "" : c.claude, campo: "claude_modelo",
      esfuerzos: [["", "Auto"], ...niv.map(n => [n, NIVELES[n] || n])], esfuerzo: c.esfuerzo, campoEsf: "claude_esfuerzo" };
  }
  if (ia === "gemini") {
    const sel = separarGemini(c.gemini || "");
    const lista = [{ id: "", nombre: "Por defecto", desc: "El que use Antigravity" },
      ...familiasGemini().filter(f => f.base.startsWith("gemini-")).map(f => ({ id: f.base, nombre: f.nombre, desc: f.niveles.length > 1 ? `${f.niveles.length} niveles de razonamiento` : f.base, niveles: f.niveles }))];
    const fam = lista.find(f => f.id && f.id === sel.base);
    return { lista, actual: c.gemini ? sel.base : "", campo: "gemini_modelo",
      esfuerzos: fam && fam.niveles.length ? fam.niveles.map(n => [n, NIVELES[n] || n]) : null, esfuerzo: sel.nivel, campoEsf: null };
  }
  if (ia === "codex") {
    const info = codexInfo(c.codex);
    const niv = info && Array.isArray(info.niveles) && info.niveles.length ? info.niveles : ORDEN_NIVEL_CODEX;
    return { lista: [{ id: "", nombre: "Por defecto", desc: "El de tu cuenta (~/.codex/config.toml)" }, ...LISTA.codex.map(m => ({ id: m.id, nombre: m.nombre, desc: m.desc }))],
      actual: c.codex, campo: "codex_modelo",
      esfuerzos: [["", "Auto"], ...niv.map(n => [n, NIVELES[n] || n])], esfuerzo: c.codex_esfuerzo, campoEsf: "codex_esfuerzo" };
  }
  if (ia === "deepseek") {
    return { lista: [], actual: "", campo: null, esfuerzos: ESFUERZOS_DS, esfuerzo: c.deepseek_esfuerzo || "high", campoEsf: "deepseek_esfuerzo" };
  }
  return { lista: [{ id: "", nombre: "Gemini 3.1 Flash-Lite", desc: "Por defecto · 500 al día gratis" }, ...LISTA.aistudio.map(m => ({ id: m.id, nombre: m.nombre, desc: m.desc }))],
    actual: c.aistudio, campo: "aistudio_modelo", esfuerzos: ESFUERZOS_AS, esfuerzo: c.aistudio_esfuerzo, campoEsf: "aistudio_esfuerzo" };
}

async function guardarModeloRapido(cambios) {
  try {
    const c = await post("/config", cambios);
    aplicarGuardado(c);
    if (!panel.hidden) { elegido = structuredClone(guardado); pintarModelos(); }
  } catch (err) {
    burbuja("Sistema", "⚠️ No se guardó el modelo: " + err.message);
  }
  if (!mpPop.hidden && mpBoton) pintarModeloPopover(mpBoton.dataset.ia);
}

function pintarModeloPopover(ia) {
  const o = opcionesModelo(ia);
  mpPop.setAttribute("aria-label", `Modelo de ${NOMBRE_IA_MODELO[ia]}`);
  mpPop.innerHTML = `<div class="mp-cab"><img src="" alt="" width="16" height="16"><div><strong></strong><span></span></div></div>
    <div class="mp-lista" role="listbox"></div>
    <div class="mp-esfuerzo" hidden><div class="mp-esf-cab"><span>Esfuerzo de razonamiento</span><b></b></div><div class="segmentos mp-segmentos"></div><p class="mp-esf-ayuda"></p></div>
    <button type="button" class="mp-mas">Versiones anteriores o ID personalizado <svg viewBox="0 0 24 24" aria-hidden="true"><line x1="5" y1="12" x2="19" y2="12"/><polyline points="12 5 19 12 12 19"/></svg></button>`;
  mpPop.querySelector(".mp-cab img").src = mpBoton.querySelector("img")?.getAttribute("src") || "";
  mpPop.querySelector(".mp-cab strong").textContent = `Modelo de ${NOMBRE_IA_MODELO[ia]}`;
  mpPop.querySelector(".mp-cab span").textContent = SUB_IA_MODELO[ia];
  const lista = mpPop.querySelector(".mp-lista");
  const conocido = !o.actual || o.lista.some(m => m.id === o.actual);
  if (!conocido) o.lista.push({ id: o.actual, nombre: o.actual, desc: "ID personalizado" });
  lista.hidden = !o.lista.length;
  o.lista.forEach(m => {
    const b = document.createElement("button");
    const activo = (m.id || "") === (o.actual || "");
    b.type = "button"; b.className = "mp-opcion" + (activo ? " activa" : "");
    b.setAttribute("role", "option"); b.setAttribute("aria-selected", String(activo));
    b.dataset.modelo = m.id;
    b.innerHTML = `<span class="mp-txt"><span class="mp-nombre"></span><span class="mp-desc"></span></span><svg class="mp-check" viewBox="0 0 24 24" aria-hidden="true"><polyline points="20 6 9 17 4 12"/></svg>`;
    b.querySelector(".mp-nombre").textContent = m.nombre;
    b.querySelector(".mp-desc").textContent = m.desc || "";
    b.onclick = () => {
      if (activo) return;
      if (ia === "gemini") {
        const sel = separarGemini(guardado.gemini || "");
        const n = !m.id ? "" : m.niveles.includes(sel.nivel) ? sel.nivel : m.niveles[Math.floor((m.niveles.length - 1) / 2)] || "";
        guardarModeloRapido({ gemini_modelo: m.id && n ? `${m.id}-${n}` : m.id });
      } else {
        guardarModeloRapido({ [o.campo]: m.id });
      }
    };
    lista.append(b);
  });
  const esf = mpPop.querySelector(".mp-esfuerzo");
  if (o.esfuerzos) {
    esf.hidden = false;
    const nombre = (o.esfuerzos.find(([v]) => v === (o.esfuerzo || "")) || [, "Auto"])[1];
    esf.querySelector(".mp-esf-cab b").textContent = nombre;
    esf.querySelector(".mp-esf-ayuda").textContent = AYUDA_ESFUERZO[o.esfuerzo || ""] || "";
    segmentos(esf.querySelector(".mp-segmentos"), o.esfuerzos, o.esfuerzo || "", v => {
      if (v === (o.esfuerzo || "")) return;
      if (ia === "gemini") guardarModeloRapido({ gemini_modelo: `${separarGemini(guardado.gemini).base}-${v}` });
      else guardarModeloRapido({ [o.campoEsf]: v });
    });
  }
  mpPop.querySelector(".mp-mas").onclick = () => { const i = ia; cerrarModeloPopover(false); abrirAjustes(i); };
  colocarModeloPopover();
}

function colocarModeloPopover() {
  if (mpPop.hidden || !mpBoton) return;
  const r = mpBoton.getBoundingClientRect();
  const ancho = Math.min(380, window.innerWidth - 24);
  mpPop.style.width = ancho + "px";
  mpPop.style.left = Math.max(12, Math.min(r.left + r.width / 2 - ancho / 2, window.innerWidth - ancho - 12)) + "px";
  mpPop.style.bottom = (window.innerHeight - r.top + 8) + "px";
  mpPop.style.maxHeight = Math.max(200, r.top - 20) + "px";
}

function abrirModeloPopover(b) {
  if (mpBoton === b && !mpPop.hidden) { cerrarModeloPopover(true); return; }
  cerrarModeloPopover(false);
  mpBoton = b;
  b.setAttribute("aria-expanded", "true");
  mpPop.hidden = false;
  pintarModeloPopover(b.dataset.ia);
  (mpPop.querySelector(".mp-opcion.activa") || mpPop.querySelector("button"))?.focus({ preventScroll: true });
  if (!LISTA.claude.length && !LISTA.gemini.length) cargarModelos();
}
function cerrarModeloPopover(devolverFoco) {
  if (mpPop.hidden) return;
  mpPop.hidden = true;
  mpBoton?.setAttribute("aria-expanded", "false");
  if (devolverFoco) mpBoton?.focus({ preventScroll: true });
  mpBoton = null;
}
document.querySelectorAll(".modelo-rapido").forEach(b => {
  b.setAttribute("aria-haspopup", "dialog"); b.setAttribute("aria-expanded", "false");
  // Si la IA no está instalada o conectada, se abre Ajustes como antes (allí está el aviso y cómo arreglarlo).
  b.onclick = () => b.classList.contains("inactivo") ? abrirAjustes(b.dataset.ia) : abrirModeloPopover(b);
});
document.addEventListener("click", e => {
  if (!mpPop.hidden && !e.composedPath().some(n => n === mpPop || n === mpBoton)) cerrarModeloPopover(false);
});
document.addEventListener("keydown", e => {
  if (e.key === "Escape" && !mpPop.hidden) { e.stopPropagation(); cerrarModeloPopover(true); }
}, true);
window.addEventListener("resize", colocarModeloPopover);
document.addEventListener("keydown", e => { if (e.key === "Escape" && !editorIa.open && !$("quitar-ia").open && !panel.hidden) cerrarAjustes(); });

// ---------- modelos: tarjetas + esfuerzo/nivel ----------
const NIVELES = { low: "Bajo", medium: "Medio", high: "Alto", xhigh: "Muy alto", max: "Máximo", ultra: "Ultra" };
const ORDEN_NIVEL = ["low", "medium", "high", "xhigh", "max"];
const ORDEN_NIVEL_CODEX = ["low", "medium", "high", "xhigh", "max", "ultra"];
const RE_NIVEL = /-(low|medium|high|xhigh|max)$/;
const ESFUERZOS_DS = [["none", "Desactivado"], ["low", "Bajo"], ["high", "Alto"], ["max", "Máximo"]];
const NIVELES_DS = { none: "sin razonamiento", low: "bajo", high: "alto", max: "máximo" };
const ESFUERZOS_AS = [["", "Por defecto"], ["none", "Ninguno"], ["minimal", "Mínimo"], ["low", "Bajo"]];
const NIVELES_AS = { none: "ninguno", minimal: "mínimo", low: "bajo" };
// Descripciones en español para los alias de Claude (si aparece uno nuevo, se usa la de Claude Code).
const DESC_ES = {
  default: "El recomendado de tu cuenta",
  opus: "Equilibrado: trabajo complejo y del día a día",
  sonnet: "Más rápido y económico, para tareas simples",
  fable: "El más potente, para los retos más difíciles",
  haiku: "El más rápido, para respuestas cortas",
};
let LISTA = { claude: [], gemini: [], codex: [], deepseek: [], aistudio: [] };               // lo que manda /modelos
let guardado = { claude: "", esfuerzo: "", gemini: "", codex: "", codex_esfuerzo: "", deepseek: "", deepseek_esfuerzo: "", aistudio: "", aistudio_esfuerzo: "", recursos: "normal", consentimiento: false };  // lo que hay en config.json
let servidorNuevo = true;   // false si servidor.py es la versión vieja (no conoce el esfuerzo)
let elegido = { ...guardado };                                    // lo marcado en el panel (aún sin guardar)

// Claude: los alias (opus, sonnet…) siempre apuntan a la versión más nueva; los IDs largos son versiones fijas.
const claudeInfo = id => LISTA.claude.find(m => m.id === (id || "default"));
const codexInfo = id => LISTA.codex.find(m => m.id === id);
// Gemini: los IDs vienen como "familia-nivel"; los agrupamos para elegir familia y nivel por separado.
function familiasGemini() {
  const fam = new Map();
  for (const m of LISTA.gemini) {
    const nivel = (m.id.match(RE_NIVEL) || [])[1] || "";
    const base = nivel ? m.id.replace(RE_NIVEL, "") : m.id;
    // `agy models` da el nombre legible en la segunda columna (desc), p. ej. "Gemini 4 Argon (Medium)".
    let legible = (m.desc && m.desc !== m.id ? m.desc : m.nombre).replace(/\s*\((Low|Medium|High|XHigh|Max)\)?$/i, "");
    if ((legible.match(/\(/g) || []).length > (legible.match(/\)/g) || []).length) legible += ")";
    if (!fam.has(base)) fam.set(base, { base, nombre: legible, niveles: [] });
    if (nivel) fam.get(base).niveles.push(nivel);
  }
  for (const f of fam.values()) f.niveles.sort((a, b) => ORDEN_NIVEL.indexOf(a) - ORDEN_NIVEL.indexOf(b));
  return [...fam.values()];
}
const separarGemini = id => { const n = (id.match(RE_NIVEL) || [])[1] || ""; return { base: n ? id.replace(RE_NIVEL, "") : id, nivel: n }; };

function tarjeta(cont, { activo, titulo, sub, real, alHacerClic }) {
  const b = document.createElement("button");
  b.type = "button"; b.className = "tarjeta" + (activo ? " activa" : "");
  b.setAttribute("aria-pressed", String(!!activo));
  b.innerHTML = `<span class="t-titulo"></span><span class="t-sub"></span>${real ? '<span class="t-real"></span>' : ""}`;
  b.querySelector(".t-titulo").textContent = titulo;
  b.querySelector(".t-sub").textContent = sub || "";
  if (real) b.querySelector(".t-real").textContent = real;
  b.onclick = alHacerClic;
  cont.append(b);
}

// Perfil de recursos: lo aplica el servidor (cola de procesos, prioridad baja, límite de hilos y aviso de poca RAM).
const PERFILES_RECURSOS = [["ligero", "Ligero"], ["normal", "Normal"], ["sin_limites", "Sin límites"]];
const AYUDA_RECURSOS = {
  ligero: "Una IA a la vez, prioridad mínima y pocos hilos. Avisa si queda poca RAM. Para equipos justos o si trabajas con otras cosas abiertas.",
  normal: "Hasta 3 IAs a la vez según tus núcleos y prioridad baja. Si hay más turnos, esperan en cola.",
  sin_limites: "Sin cola ni prioridad baja ni aviso de memoria. Con varias conversaciones o tareas pesadas puede saturar tu equipo.",
};
function pintarRecursos() {
  const actual = PERFILES_RECURSOS.some(([v]) => v === elegido.recursos) ? elegido.recursos : "normal";
  segmentos($("recursos-perfil"), PERFILES_RECURSOS, actual, v => { elegido.recursos = v; pintarRecursos(); });
  $("recursos-detalle").textContent = AYUDA_RECURSOS[actual];
}

function segmentos(cont, opciones, actual, alElegir) {
  cont.innerHTML = "";
  opciones.forEach(([valor, texto]) => {
    const b = document.createElement("button");
    b.type = "button"; b.textContent = texto; b.dataset.nivel = valor || "cuenta";
    b.className = valor === actual ? "activo" : "";
    b.setAttribute("aria-pressed", String(valor === actual));
    b.onclick = () => alElegir(valor);
    cont.append(b);
  });
}

function pintarModelos() {
  // ----- Claude -----
  const tc = $("claude-tarjetas"), ta = $("claude-antiguos");
  tc.innerHTML = ""; ta.innerHTML = "";
  const elegirClaude = id => () => { elegido.claude = id; $("claude_modelo_otro").value = ""; pintarModelos(); };
  const actualC = elegido.claude === "default" ? "" : elegido.claude;
  const alias = LISTA.claude.filter(m => !m.id.startsWith("claude-"));
  if (!alias.length) alias.push({ id: "default", nombre: "Por defecto", desc: "El modelo por defecto de tu cuenta" });
  alias.forEach(m => tarjeta(tc, {
    activo: (m.id === "default" ? "" : m.id) === actualC,
    titulo: m.id === "default" ? "⭐ Por defecto" : m.nombre,
    sub: DESC_ES[m.id] || m.desc,
    real: m.real, alHacerClic: elegirClaude(m.id === "default" ? "" : m.id),
  }));
  LISTA.claude.filter(m => m.id.startsWith("claude-")).forEach(m => tarjeta(ta, {
    activo: m.id === actualC, titulo: m.nombre, sub: m.desc, real: m.id, alHacerClic: elegirClaude(m.id),
  }));
  if (ta.querySelector(".activa")) ta.parentElement.open = true;
  // El selector de esfuerzo se muestra siempre. Solo se recorta si Claude Code dice
  // explícitamente qué niveles acepta ese modelo; si no lo dice, se ofrecen todos.
  const info = claudeInfo(actualC);
  const niveles = info && Array.isArray(info.niveles) && info.niveles.length ? info.niveles : ORDEN_NIVEL;
  if (elegido.esfuerzo && !niveles.includes(elegido.esfuerzo)) elegido.esfuerzo = "";
  $("aj-reiniciar").hidden = servidorNuevo;
  segmentos($("claude-esfuerzo"), [["", "Automático"], ...niveles.map(n => [n, NIVELES[n] || n])], elegido.esfuerzo,
    v => { elegido.esfuerzo = v; pintarModelos(); });

  // ----- Gemini -----
  const tg = $("gemini-tarjetas");
  tg.innerHTML = "";
  const fams = familiasGemini(), sel = separarGemini(elegido.gemini || "");
  tarjeta(tg, { activo: !elegido.gemini, titulo: "⭐ Por defecto", sub: "El que use Antigravity",
    alHacerClic: () => { elegido.gemini = ""; $("gemini_modelo_otro").value = ""; pintarModelos(); } });
  // Agrupadas por tipo, con un encabezado por grupo, para que no salgan todas mezcladas.
  const GRUPOS = [
    ["Gemini", f => f.base.startsWith("gemini-") && !/orchestrator/.test(f.base)],
    ["Orquestadores", f => /orchestrator/.test(f.base)],
    ["Claude (vía Antigravity)", f => f.base.startsWith("claude-")],
    ["Otros modelos", () => true],
  ];
  const restantes = new Set(fams);
  for (const [titulo, pertenece] of GRUPOS) {
    const grupo = [...restantes].filter(pertenece);
    if (!grupo.length) continue;
    grupo.forEach(f => restantes.delete(f));
    const h = document.createElement("div");
    h.className = "t-grupo"; h.textContent = titulo; tg.append(h);
    grupo.forEach(f => tarjeta(tg, {
      activo: !!elegido.gemini && f.base === sel.base, titulo: f.nombre,
      sub: f.niveles.length > 1 ? `${f.niveles.length} niveles` : "", real: f.base,
      alHacerClic: () => {
        // Al cambiar de familia se queda el mismo nivel si existe; si no, el del medio.
        const n = f.niveles.includes(sel.nivel) ? sel.nivel : f.niveles[Math.floor((f.niveles.length - 1) / 2)] || "";
        elegido.gemini = n ? `${f.base}-${n}` : f.base; $("gemini_modelo_otro").value = ""; pintarModelos();
      },
    }));
  }
  const fam = fams.find(f => f.base === sel.base);
  $("gemini-nivel-bloque").hidden = !(elegido.gemini && fam && fam.niveles.length);
  if (fam) segmentos($("gemini-nivel"), fam.niveles.map(n => [n, NIVELES[n] || n]), sel.nivel,
    v => { elegido.gemini = `${fam.base}-${v}`; pintarModelos(); });

  // ----- Codex -----
  const tcod = $("codex-tarjetas");
  if (tcod) {
    tcod.innerHTML = "";
    const elegirCodex = id => () => { elegido.codex = id; $("codex_modelo_otro").value = ""; pintarModelos(); };
    tarjeta(tcod, {
      activo: !elegido.codex,
      titulo: "⭐ Por defecto",
      sub: "El de tu cuenta (~/.codex/config.toml)",
      alHacerClic: elegirCodex(""),
    });
    LISTA.codex.forEach(m => tarjeta(tcod, {
      activo: m.id === elegido.codex,
      titulo: m.nombre,
      sub: m.desc,
      real: m.id,
      alHacerClic: elegirCodex(m.id),
    }));
    const infoCodex = codexInfo(elegido.codex);
    const nivelesCodex = infoCodex && Array.isArray(infoCodex.niveles) && infoCodex.niveles.length
      ? infoCodex.niveles
      : ORDEN_NIVEL_CODEX;
    if (elegido.codex_esfuerzo && !nivelesCodex.includes(elegido.codex_esfuerzo)) elegido.codex_esfuerzo = "";
    segmentos($("codex-esfuerzo"), [["", "Automático"], ...nivelesCodex.map(n => [n, NIVELES[n] || n])], elegido.codex_esfuerzo,
      v => { elegido.codex_esfuerzo = v; pintarModelos(); });
  }

  // ----- DeepSeek -----
  // El modelo es fijo (openrouter/free): solo se elige el razonamiento.
  segmentos($("deepseek-esfuerzo"), ESFUERZOS_DS, elegido.deepseek_esfuerzo || "high",
    v => { elegido.deepseek_esfuerzo = v; pintarModelos(); });

  // ----- Gemini AI Studio -----
  const tas = $("aistudio-tarjetas");
  tas.innerHTML = "";
  const actualA = elegido.aistudio || "";
  tarjeta(tas, {
    activo: !actualA, titulo: "⭐ Por defecto", sub: "Gemini 3.1 Flash-Lite · 500/día gratis",
    alHacerClic: () => { elegido.aistudio = ""; $("aistudio_modelo_otro").value = ""; pintarModelos(); },
  });
  LISTA.aistudio.forEach(m => tarjeta(tas, {
    activo: m.id === actualA, titulo: m.nombre, sub: m.desc, real: m.id,
    alHacerClic: () => { elegido.aistudio = m.id; $("aistudio_modelo_otro").value = ""; pintarModelos(); },
  }));
  segmentos($("aistudio-esfuerzo"), ESFUERZOS_AS, elegido.aistudio_esfuerzo || "",
    v => { elegido.aistudio_esfuerzo = v; pintarModelos(); });

  // Si el modelo guardado no está en la lista, se muestra en "Otro".
  const conocidoC = !actualC || LISTA.claude.some(m => m.id === actualC) || !LISTA.claude.length;
  const conocidoG = !elegido.gemini || LISTA.gemini.some(m => m.id === elegido.gemini) || !LISTA.gemini.length;
  const conocidoCod = !elegido.codex || LISTA.codex.some(m => m.id === elegido.codex) || !LISTA.codex.length;
  const conocidoA = !actualA || LISTA.aistudio.some(m => m.id === actualA) || !LISTA.aistudio.length;
  if (!conocidoC) $("claude_modelo_otro").value = actualC;
  if (!conocidoG) $("gemini_modelo_otro").value = elegido.gemini;
  if (!conocidoCod && $("codex_modelo_otro")) $("codex_modelo_otro").value = elegido.codex;
  if (!conocidoA) $("aistudio_modelo_otro").value = actualA;
  $("aj-resumen").textContent = textoResumen(leerElegido());
}

function textoResumen(e) {
  const con = (marca, txt) => txt.startsWith(marca) ? txt : `${marca} ${txt}`;
  return `Se usará: ${con("Claude", resumen("claude", e))}  ·  ${con("Gemini", resumen("gemini", e))}  ·  ${con("Codex", resumen("codex", e))}  ·  ${resumen("deepseek", e)}  ·  AI Studio ${resumen("aistudio", e)}`;
}

// Lo que se guardará (el campo "Otro" manda si tiene algo escrito).
function leerElegido() {
  const oc = $("claude_modelo_otro").value.trim(), og = $("gemini_modelo_otro").value.trim(), oa = $("aistudio_modelo_otro").value.trim();
  const ocod = $("codex_modelo_otro") ? $("codex_modelo_otro").value.trim() : "";
  return {
    claude: oc || (elegido.claude === "default" ? "" : elegido.claude),
    esfuerzo: elegido.esfuerzo,
    gemini: og || elegido.gemini,
    codex: ocod || elegido.codex,
    codex_esfuerzo: elegido.codex_esfuerzo,
    deepseek: "openrouter/openrouter/free",
    deepseek_esfuerzo: elegido.deepseek_esfuerzo,
    aistudio: oa || elegido.aistudio,
    aistudio_esfuerzo: elegido.aistudio_esfuerzo,
  };
}

// Texto corto y legible, p. ej. "Sonnet 5.5 · alto" o "Gemini 4 Argon · Medio".
function resumen(ia, c) {
  if (ia === "claude") {
    const m = claudeInfo(c.claude);
    const nombre = !c.claude ? "por defecto" : m ? m.nombre : c.claude;
    return nombre + (c.esfuerzo ? ` · ${(NIVELES[c.esfuerzo] || c.esfuerzo).toLowerCase()}` : "");
  }
  if (ia === "codex") {
    const m = codexInfo(c.codex);
    const nombre = !c.codex ? "por defecto" : m ? m.nombre : c.codex;
    return nombre + (c.codex_esfuerzo ? ` · ${(NIVELES[c.codex_esfuerzo] || c.codex_esfuerzo).toLowerCase()}` : "");
  }
  if (ia === "deepseek") {
    const nombre = "OpenRouter free";
    const esf = NIVELES_DS[c.deepseek_esfuerzo || "high"] || (c.deepseek_esfuerzo || "alto");
    return `${nombre} · ${esf}`;
  }
  if (ia === "aistudio") {
    const m = LISTA.aistudio.find(x => x.id === c.aistudio);
    const nombre = !c.aistudio ? "3.1 Flash-Lite" : m ? m.nombre.replace(/^Gemini\s+/i, "") : c.aistudio.replace(/^gemini\//, "");
    const esf = c.aistudio_esfuerzo ? ` · ${NIVELES_AS[c.aistudio_esfuerzo] || c.aistudio_esfuerzo}` : "";
    return `${nombre}${esf}`;
  }
  if (!c.gemini) return "por defecto";
  const { base, nivel } = separarGemini(c.gemini), f = familiasGemini().find(x => x.base === base);
  return (f ? f.nombre : base) + (nivel ? ` · ${(NIVELES[nivel] || nivel).toLowerCase()}` : "");
}

function aplicarGuardado(c, delServidor = true) {
  if (delServidor && Array.isArray(c.mcp_permitidos)) mcpsGuardados = [...c.mcp_permitidos];
  if (delServidor) servidorNuevo = "claude_esfuerzo" in c;
  guardado = {
    claude: c.claude_modelo || "", esfuerzo: c.claude_esfuerzo || "", gemini: c.gemini_modelo || "",
    codex: c.codex_modelo || "", codex_esfuerzo: c.codex_esfuerzo || "",
    deepseek: c.deepseek_modelo || "", deepseek_esfuerzo: c.deepseek_esfuerzo || "",
    recursos: c.recursos || "normal",
    aistudio: c.aistudio_modelo || "", aistudio_esfuerzo: c.aistudio_esfuerzo || "",
    consentimiento: c.consentimiento_terceros === true,
  };
  if (c && "skills_carpetas" in c) {
    SKILLS_CARPETAS = (c.skills_carpetas && typeof c.skills_carpetas === "object" && !Array.isArray(c.skills_carpetas)) ? c.skills_carpetas : {};
  }
  document.dispatchEvent(new CustomEvent("parley:config", { detail: c }));   // lo escuchan skills-fijas.js y apariencia.js
  $("mr-claude").textContent = resumen("claude", guardado);
  $("mr-gemini").textContent = resumen("gemini", guardado);
  pintarBotonesExtras();
}

["claude_modelo_otro", "gemini_modelo_otro", "codex_modelo_otro", "aistudio_modelo_otro"].forEach(id => $(id)?.addEventListener("input", () =>
  $("aj-resumen").textContent = textoResumen(leerElegido())));

$("guardar-ajustes").onclick = async () => {
  const e = leerElegido();
  let c;
  try {
    c = await post("/config", {
      claude_modelo: e.claude, claude_esfuerzo: e.esfuerzo, gemini_modelo: e.gemini,
      codex_modelo: e.codex, codex_esfuerzo: e.codex_esfuerzo,
      deepseek_modelo: e.deepseek, deepseek_esfuerzo: e.deepseek_esfuerzo, recursos: elegido.recursos,
      aistudio_modelo: e.aistudio, aistudio_esfuerzo: e.aistudio_esfuerzo,
      consentimiento_terceros: $("consentimiento_terceros").checked,
      ...(mcpsCargados ? { mcp_permitidos: [...mcpsElegidos] } : {}),
      ...Object.fromEntries(CASILLAS.map(id => [id, $(id).checked])),
    });
  } catch (err) {
    $("aj-resumen").textContent = "⚠️ No se guardó: " + err.message;
    return;
  }
  aplicarGuardado(c);
  sincronizarCasillasPermisos(c);
  await refrescarEstado();
  const b = $("guardar-ajustes"); b.textContent = "✓ Guardado";
  setTimeout(() => { b.textContent = "Guardar"; cerrarAjustes(); }, 600);
};

// Pide a claude, agy y codex los modelos que tienes disponibles AHORA (se repite al abrir Ajustes).
let cargandoModelos = false;
function cargarModelos(refrescar = false) {
  if (cargandoModelos) return;
  cargandoModelos = true; $("aj-cargando").hidden = false;
  get("/modelos" + (refrescar ? "?refrescar=1" : "")).then(d => {
    LISTA = { claude: d.claude || [], gemini: d.gemini || [], codex: d.codex || [], deepseek: d.deepseek || [], aistudio: d.aistudio || [] };
    aplicarGuardado({
      claude_modelo: guardado.claude, claude_esfuerzo: guardado.esfuerzo, gemini_modelo: guardado.gemini,
      codex_modelo: guardado.codex, codex_esfuerzo: guardado.codex_esfuerzo,
      deepseek_modelo: guardado.deepseek, deepseek_esfuerzo: guardado.deepseek_esfuerzo,
      recursos: guardado.recursos,
      aistudio_modelo: guardado.aistudio, aistudio_esfuerzo: guardado.aistudio_esfuerzo,
      consentimiento_terceros: guardado.consentimiento,
    }, false);
    if (!panel.hidden) pintarModelos();
    if (!mpPop.hidden && mpBoton) pintarModeloPopover(mpBoton.dataset.ia);
  }).catch(() => {}).finally(() => { cargandoModelos = false; $("aj-cargando").hidden = true; });
}
cargarModelos();

// ---- barras de uso (encabezado) ----
// El encabezado muestra exclusivamente la SESIÓN actual (ventana de 5 h) con la convención elegida
// (% restante por defecto, o % usado si el usuario lo cambia). OpenRouter y AI Studio solo muestran tokens.
const fmtTok = n => n >= 1e6 ? (n / 1e6).toFixed(1) + " M" : n >= 1e3 ? Math.round(n / 1e3) + " k" : String(n);
function hasta(ts) {
  const m = Math.max(0, Math.round((ts * 1000 - Date.now()) / 60000));
  return m >= 1440 ? Math.round(m / 1440) + " d" : m >= 60 ? Math.floor(m / 60) + " h " + (m % 60) + " min" : m + " min";
}
const CLAVE_MODO_CUOTAS = "parley_modo_cuotas";
const IAS_TOKENS = new Set(["deepseek", "aistudio"]);
function leerModoCuotas() {
  try { return localStorage.getItem(CLAVE_MODO_CUOTAS) === "usado" ? "usado" : "restante"; }
  catch { return "restante"; }
}
let modoCuotas = leerModoCuotas();
let ULTIMAS_CUOTAS = null;
let ULTIMO_ESTADO = null;
const trCuota = (es, vars) => (window.t ? window.t(es, vars) : es);
function valorCuota(usado, modo = modoCuotas) {
  const u = Math.max(0, Math.min(100, Number(usado) || 0));
  const pct = modo === "restante" ? Math.round((100 - u) * 10) / 10 : Math.round(u * 10) / 10;
  const etiqueta = modo === "restante" ? trCuota("restante") : trCuota("usado");
  return { pct, pctEntero: Math.round(pct), usado: u, etiqueta };
}
function actualizarBotonesModoCuotas() {
  const caja = $("cuotas-modo");
  if (!caja) return;
  caja.querySelectorAll("button[data-modo-cuotas]").forEach(b => {
    b.setAttribute("aria-pressed", String(b.dataset.modoCuotas === modoCuotas));
  });
}
function fijarModoCuotas(nuevo) {
  modoCuotas = nuevo === "usado" ? "usado" : "restante";
  try { localStorage.setItem(CLAVE_MODO_CUOTAS, modoCuotas); } catch {}
  actualizarBotonesModoCuotas();
  for (const ia of TODAS_IAS) {
    if (ULTIMO_USO[ia] || REAL[ia]) pintarUso(ia, ULTIMO_USO[ia] || { tokens: 0, turnos: 0 });
  }
  if (ULTIMAS_CUOTAS && !cuotasPanel.hidden) renderizarCuotas(ULTIMAS_CUOTAS);
}

// Cuotas reales (de /cuotas): solo la sesión actual (ventana de 5 h), nunca el límite semanal.
const REAL = {}, ULTIMO_USO = {};
const SESION_CLAUDE = "Sesión actual (5 h)", SESION_AGY = "Five Hour Limit Remaining";
const usadoAgy = restante => Math.round((100 - restante) * 100) / 100;   // Antigravity informa lo que queda; se normaliza internamente a % usado
function resumenReal(d) {
  ULTIMAS_CUOTAS = d;
  const c = d.claude, g = d.gemini;
  const cl = c && c.ok ? c.limites : [];
  REAL.claude = cl.find(l => l.nombre === SESION_CLAUDE) || null;
  const gl = g && g.ok ? g.grupos.flatMap(x => x.limites.map(l => ({ ...l, grupo: x.grupo, usado: usadoAgy(l.restante) }))) : [];
  const cincoH = gl.filter(l => l.nombre === SESION_AGY);
  const propios = cincoH.filter(l => /gemini/i.test(l.grupo));
  REAL.gemini = (propios.length ? propios : cincoH).reduce((m, l) => !m || l.usado > m.usado ? l : m, null) || null;
  const xl = d.codex && d.codex.ok ? d.codex.limites : [];
  REAL.codex = xl.find(l => l.nombre === SESION_CLAUDE) || null;
  for (const ia of ["claude", "gemini", "codex"]) {
    if (ULTIMO_USO[ia] || REAL[ia]) pintarUso(ia, ULTIMO_USO[ia] || { tokens: 0, turnos: 0 });
  }
  // Avisos al acercarse al límite de la sesión (5 h) o pasar del 50 % del semanal (ver avisos-uso.js).
  if (window.AvisosUso) window.AvisosUso.revisar(d, { nombres: NOMBRES_IA, hasta, toast: mostrarToast, almacen: localStorage, t: window.t,
    notif: { N: window.Notification, oculta: () => document.hidden } });
}
function refrescarBarrasReales() {
  return get("/cuotas").then(resumenReal).catch(() => {});
}
function pintarUso(ia, u) {
  if (!u) return;
  ULTIMO_USO[ia] = u;
  const caja = $("uso-" + ia);
  if (!caja) return;
  if ((ia === "codex" || IAS_TOKENS.has(ia)) && u.turnos) { caja.dataset.conUso = "1"; caja.hidden = false; }
  const barraCaja = caja.querySelector(".uso-barra");
  const barra = barraCaja ? barraCaja.querySelector("i") : null;
  const txt = caja.querySelector(".uso-t");
  const tipBase = `${fmtTok(u.tokens)} tokens en ${u.turnos} respuesta(s) (acumulado, se guarda entre reinicios)`;

  if (IAS_TOKENS.has(ia)) {
    txt.textContent = u.turnos ? `${fmtTok(u.tokens)} tokens` : "—";
    caja.classList.remove("alto", "lleno");
    let tip = `${tipBase} · consumo por tokens (sin porcentaje)`;
    if (ia === "deepseek" && u.coste) tip += ` · coste estimado ≈ $${u.coste.toFixed(4)}`;
    caja.title = tip;
    return;
  }

  let usadoSesion = null, reiniciaSesion = null, cualSesion = SESION_CLAUDE;
  const real = REAL[ia];
  if (real && real.usado != null) {
    if (ia === "codex") caja.hidden = false;
    usadoSesion = real.usado;
    reiniciaSesion = real.reinicia;
    cualSesion = ia !== "gemini" ? real.nombre : `${real.grupo} · ${NOMBRES_AGY[real.nombre] || real.nombre}`;
  } else if (ia === "claude" && u.cinco_h && u.cinco_h.uso != null) {
    usadoSesion = u.cinco_h.uso * 100;
    reiniciaSesion = u.cinco_h.reinicia;
  }

  if (usadoSesion != null) {
    const v = valorCuota(usadoSesion);
    if (barraCaja) barraCaja.hidden = false;
    if (barra) barra.style.width = (v.pct > 0 ? Math.max(v.pct, 3) : 0) + "%";
    txt.textContent = `${v.pctEntero} % ${v.etiqueta}`;
    caja.classList.toggle("alto", v.usado >= 75);
    caja.classList.toggle("lleno", v.usado >= 90);
    let tip = `${cualSesion}: ${v.pctEntero} % ${v.etiqueta}`
      + (reiniciaSesion ? ` (se restablece en ${hasta(reiniciaSesion)})` : "")
      + ` · pulsa para ver todos los límites · ${tipBase}`;
    if (ia === "claude" && u.coste) tip += ` · coste ≈ $${u.coste.toFixed(2)}`;
    caja.title = tip;
    return;
  }

  if (barraCaja) barraCaja.hidden = true;
  if (barra) barra.style.width = "0%";
  txt.textContent = u.turnos ? `${fmtTok(u.tokens)} tokens` : "—";
  caja.classList.remove("alto", "lleno");
  let tip = tipBase;
  if (ia === "claude" && u.coste) tip += ` · coste ≈ $${u.coste.toFixed(2)}`;
  tip += " · pulsa para consultar los límites de la sesión";
  caja.title = tip;
}

const formIa = $("form-ia");
const editorIa = $("editor-ia");
const coloresIa = Array.from({ length: 10 }, (_, i) => "c" + (i + 1));
function marcarColorIa(color) {
  formIa.elements.color.value = color;
  for (const boton of $("colores-ia").children) {
    boton.setAttribute("aria-pressed", String(boton.dataset.iaColor === color));
    boton.textContent = boton.dataset.iaColor === color ? "✓" : "";
  }
}
for (const color of coloresIa) {
  const boton = document.createElement("button");
  boton.type = "button";
  boton.className = "modal-ia-color";
  boton.dataset.iaColor = color;
  boton.setAttribute("aria-label", "Color " + color.slice(1));
  boton.onclick = () => marcarColorIa(color);
  $("colores-ia").append(boton);
}
function explicarEntrada() {
  $("entrada-ia-ayuda").textContent = formIa.elements.entrada.value === "stdin"
    ? "El programa recibe el mensaje por la entrada estándar. Omite {prompt} en el comando."
    : "El mensaje se pasa como un argumento aparte, nunca se interpreta como comando.";
}
formIa.elements.entrada.onchange = explicarEntrada;
function abrirEditorIa(ia) {
  formIa.reset();
  $("resultado-ia").prueba = null;
  formIa.dataset.id = ia?.id || "";
  $("titulo-editor-ia").textContent = ia ? "Editar IA" : "Agregar IA";
  for (const campo of ["nombre", "comando", "entrada", "plan", "color"]) {
    if (ia) formIa.elements[campo].value = ia[campo];
  }
  $("resultado-ia").textContent = "";
  marcarColorIa(ia?.color || coloresIa.find(color => !registroIAs?.some(ficha => ficha.color === color)) || coloresIa[0]);
  explicarEntrada();
  editorIa.showModal();
  formIa.elements.nombre.focus();
}
$("agregar-ia").onclick = () => abrirEditorIa(null);
$("cancelar-ia").onclick = () => editorIa.close();
$("buscar-ia").oninput = pintarRegistro;
function pintarRegistro() {
  const filtro = $("buscar-ia").value.trim().toLocaleLowerCase();
  const lista = $("registro-lista");
  lista.replaceChildren();
  for (const ia of registroIAs || []) {
    if (![ia.nombre, ia.comando].some(texto => texto.toLocaleLowerCase().includes(filtro))) continue;
    const fila = document.createElement("div");
    fila.className = "aj-ia-item" + (ia.activa ? "" : " inactiva");
    fila.dataset.iaColor = ia.color;
    fila.append(monograma(ia, ia.nombre), document.createTextNode(ia.nombre));
    for (const [clase, valor] of [["ia-plan", ia.plan === "pago" ? "De pago" : "Gratuita"], ["aj-ia-cmd", ia.comando]]) {
      const span = document.createElement("span");
      span.className = clase;
      span.textContent = valor;
      fila.append(span);
    }
    function boton(texto, accion) {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "aj-ia-btn";
      b.textContent = texto;
      b.onclick = async () => {
        b.disabled = true;
        try { await accion(); }
        catch (e) { mostrarToast(e.message, "error"); }
        finally { b.disabled = false; }
      };
      fila.append(b);
    }
    async function cambiar(ruta, datos) {
      await post("/ias/" + ruta, { id: ia.id, ...datos });
      pintarEstado(await estadoVigente());
    }
    boton(ia.activa ? "Desactivar" : "Activar", () => cambiar("activar", { activa: !ia.activa }));
    if (!ia.integrada) {
      boton("Editar", () => abrirEditorIa(ia));
      boton("Quitar", async () => {
        const dialogo = $("quitar-ia");
        $("titulo-quitar-ia").textContent = "¿Quitar «" + ia.nombre + "» de Parley?";
        dialogo.returnValue = "";
        const cerrado = new Promise(resolve => dialogo.addEventListener("close", resolve, { once: true }));
        dialogo.showModal();
        await cerrado;
        if (dialogo.returnValue === "quitar") await cambiar("quitar", {});
      });
    }
    lista.append(fila);
  }
}
$("probar-ia").onclick = async e => {
  const boton = e.currentTarget;
  const { comando, entrada } = formIa.elements;
  boton.disabled = true;
  const resultado = $("resultado-ia");
  const prueba = Symbol();
  resultado.prueba = prueba;
  resultado.textContent = "Probando comando…";
  try {
    const d = await post("/ias/probar", { comando: comando.value, entrada: entrada.value });
    if (resultado.prueba === prueba) resultado.textContent = d.ok ? d.salida || "Comando verificado" : d.error;
  } catch (err) { if (resultado.prueba === prueba) resultado.textContent = err.message; }
  finally { boton.disabled = false; }
};
formIa.onsubmit = async e => {
  e.preventDefault();
  const guardar = formIa.querySelector('[type="submit"]');
  if (guardar.disabled) return;
  guardar.disabled = true;
  const datos = Object.fromEntries(new FormData(formIa));
  if (!datos.color) delete datos.color;
  if (formIa.dataset.id) datos.id = formIa.dataset.id;
  try {
    await post(datos.id ? "/ias/editar" : "/ias/agregar", datos);
    editorIa.close();
    pintarEstado(await estadoVigente());
  } catch (err) {
    if (editorIa.open) $("resultado-ia").textContent = err.message;
    else mostrarToast(err.message, "error");
  } finally { guardar.disabled = false; }
};

function pintarEstado(d) {
  ULTIMO_ESTADO = d;
  const ok = v => v ? '<b class="ok">✔</b>' : '<b class="no">✘</b>';
  const codexTip = d.codex ? "Codex CLI disponible" : "Codex CLI no encontrado";
  const dsTip = d.deepseek ? "OmniRoute disponible" : "OmniRoute no responde en http://127.0.0.1:20128";
  const asTip = d.aistudio
    ? "Gemini AI Studio conectado vía OmniRoute"
    : d.deepseek
      ? "Falta la API key de Google AI Studio en OmniRoute"
      : "OmniRoute no responde en http://127.0.0.1:20128";
  $("estado").innerHTML = `Claude ${ok(d.claude)} · Gemini ${ok(d.gemini)} · Codex <span title="${codexTip}">${ok(d.codex)}</span> · OpenRouter free <span title="${dsTip}">${ok(d.deepseek)}</span> · AI Studio <span title="${asTip}">${ok(d.aistudio)}</span> · ${SKILLS.length} skills`;
  if (Array.isArray(d.ias)) {
    registroIAs = d.ias;
    TODAS_IAS.splice(0, TODAS_IAS.length, ...d.ias.map(ia => ia.id));
    for (const id of Object.keys(NOMBRES_IA)) delete NOMBRES_IA[id];
    const q = $("quien");
    for (const op of q.querySelectorAll("option[data-registro]")) {
      if (!fichaIa(op.value)) op.remove();
    }
    for (const ia of d.ias) {
      NOMBRES_IA[ia.id] = ia.nombre;
      tiemposSesion[ia.id] ??= 0;
      let op = [...q.options].find(o => o.value === ia.id);
      if (!op) {
        op = new Option(ia.nombre, ia.id);
        op.dataset.registro = "1";
        q.add(op);
      }
      op.textContent = ia.nombre;
      op.disabled = op.hidden = !ia.activa || !ia.disponible;
    }
    $("estado").textContent = d.ias.map(ia => ia.nombre + (ia.disponible ? " ✔" : " ✘")).join(" · ");
    const activos = iasActivas();
    aplicarEstadoIAs(...["codex", "deepseek", "aistudio", "claude", "gemini"].map(id => activos.includes(id)));
    for (const caja of $("usos").querySelectorAll("[data-personalizada]")) {
      if (!fichaIa(caja.dataset.personalizada)) caja.remove();
    }
    for (const ia of d.ias) {
      let caja = $("uso-" + ia.id);
      if (!caja) {
        caja = document.createElement("div");
        caja.id = "uso-" + ia.id;
        caja.className = "uso";
        caja.dataset.personalizada = ia.id;
        caja.innerHTML = '<span class="uso-n"></span><span class="uso-t">Sin datos de uso</span><span class="uso-tiempo cero"></span>';
        caja.querySelector(".uso-tiempo").id = "tiempo-" + ia.id;
        $("usos").append(caja);
      }
      caja.dataset.iaColor = ia.color;
      if (!ia.integrada) caja.querySelector(".uso-n").textContent = ia.nombre;
      actualizarVisibilidadUsoExtra(ia.id, ia.activa && ia.disponible);
    }
    pintarTiempos();
    pintarRegistro();
  } else {
    aplicarEstadoIAs(d.codex, d.deepseek, d.aistudio, d.claude, d.gemini);
  }
  AISLAMIENTO = d.aislamiento || null;
  CAPACIDADES = d.capacidades || null;
  if (d.config && !PERMISOS_GUARDADOS) {
    PERMISOS_GUARDADOS = Object.fromEntries(CASILLAS.map(id => [id, !!d.config[id]]));
  }
  pintarAvisosPermisos();
  pintarCapacidades();
  if (typeof pintarPermisosPopover === "function" && !ppPop.hidden) pintarPermisosPopover();
  if (typeof cuotasPanel !== "undefined" && cuotasPanel && !cuotasPanel.hidden) {
    pintarResumenCuotas(ULTIMAS_CUOTAS || {});
  }
}
// Avisos del panel de permisos: Gemini en modo plan no abre archivos, aislamiento del sistema y capacidades reales.
let AISLAMIENTO = null;
let CAPACIDADES = null;
let PERMISOS_GUARDADOS = null;
function hayPermisosSinGuardar() {
  if (!PERMISOS_GUARDADOS) return false;
  return CASILLAS.some(id => Boolean($(id)?.checked) !== Boolean(PERMISOS_GUARDADOS[id]));
}
function sincronizarCasillasPermisos(cfg) {
  if (!cfg) return;
  PERMISOS_GUARDADOS = Object.fromEntries(CASILLAS.map(id => [id, !!cfg[id]]));
  CASILLAS.forEach(id => { if ($(id)) $(id).checked = !!cfg[id]; });
}
function pintarAvisosPermisos() {
  const esWindows = Boolean(AISLAMIENTO && AISLAMIENTO.es_windows);
  const filaWin = $("fila-windows-shell");
  if (filaWin) filaWin.hidden = !esWindows;
  const sinGuardar = hayPermisosSinGuardar();
  const bloqueadaWin = esWindows && $("acceso_pc").checked && !$("windows_permitir_shell").checked;
  const sinAislamiento = Boolean(AISLAMIENTO && !AISLAMIENTO.activo && AISLAMIENTO.motor !== "desactivado");
  const degradadaSinAislamiento = sinAislamiento
    && $("gemini_puede_editar").checked
    && !$("sin_permisos").checked
    && !(esWindows && $("windows_permitir_shell").checked);
  let enPlan;
  if (!sinGuardar && CAPACIDADES && CAPACIDADES.gemini) {
    enPlan = !CAPACIDADES.gemini.lee && !CAPACIDADES.gemini.edita && !CAPACIDADES.gemini.ejecuta;
  } else {
    enPlan = bloqueadaWin || degradadaSinAislamiento || (!$("gemini_puede_editar").checked && !$("sin_permisos").checked);
  }
  const avisoBloqueoWin = bloqueadaWin && ($("gemini_puede_editar").checked || $("sin_permisos").checked);
  const avisoDegradado = !avisoBloqueoWin && degradadaSinAislamiento;
  const avisoPlan = $("aviso-gemini-plan");
  avisoPlan.hidden = !enPlan;
  avisoPlan.className = (enPlan && (avisoBloqueoWin || avisoDegradado)) ? "aj-aviso" : "aj-ayuda";
  avisoPlan.textContent = enPlan
    ? (avisoBloqueoWin
      ? "🔒 Gemini queda en modo plan en Windows con acceso al PC (sin sandbox del sistema). No puede abrir archivos ni ejecutar comandos salvo que actives el permiso de comandos en Windows."
      : avisoDegradado
        ? (esWindows
          ? "🔒 Gemini sigue en modo plan porque en Windows no hay aislamiento del sistema: sin sandbox, editar también le daría comandos libres. Activa el permiso de comandos en Windows (o «Sin restricciones») solo si aceptas ese riesgo."
          : "🔒 Gemini sigue en modo plan porque falta el aislamiento del sistema (bubblewrap): sin sandbox, editar también le daría comandos libres. Instala bubblewrap o activa «Sin restricciones» solo si aceptas ese riesgo.")
        : "🔒 Gemini está en modo plan: solo ve lo que va escrito en el chat. No puede abrir archivos de tu carpeta ni ejecutar nada, así que si le pides que revise un archivo, pégaselo en el mensaje (o activa «Gemini puede editar»).")
    : "";
  const marca = $("mr-gemini-plan");
  marca.hidden = !enPlan;
  const boton = marca.closest(".modelo-rapido");
  boton.title = enPlan
    ? ((avisoBloqueoWin || avisoDegradado)
      ? "Cambiar el modelo de Gemini. Modo plan (sin aislamiento del sistema): la edición está pedida pero degradada para evitar comandos sin sandbox."
      : "Cambiar el modelo de Gemini. Modo plan: solo ve lo que va en el chat, no abre archivos.")
    : "Cambiar el modelo de Gemini";
  const aisl = $("aviso-aislamiento");
  aisl.hidden = !AISLAMIENTO;
  if (AISLAMIENTO) {
    aisl.textContent = AISLAMIENTO.activo
      ? ($("acceso_pc").checked
        ? "🛡️ Aislamiento del sistema activo: aunque una IA ejecute comandos, no puede leer los secretos de Parley ni cambiar el programa ni los permisos de las CLI."
        : "🛡️ Aislamiento del sistema activo: sin «acceso al PC», las IAs solo ven la carpeta de trabajo (tu carpeta personal y secretos quedan ocultos) y no pueden cambiar el programa ni los permisos de las CLI.")
      : esWindows
        ? `⚠️ Sin aislamiento del sistema: ${AISLAMIENTO.motivo || "En Windows no hay sandbox del sistema."}`
        : `⚠️ Sin aislamiento del sistema (${AISLAMIENTO.motivo || "no disponible"}). Los permisos de arriba dependen solo del sandbox de cada CLI.`;
  }
  const pend = $("capacidades-pendiente");
  if (pend) pend.hidden = !sinGuardar;
}
function chipCap(texto, clase) {
  const s = document.createElement("span");
  s.className = "cap-chip " + clase;
  s.textContent = texto;
  return s;
}
function pintarCapacidades() {
  const bloque = $("bloque-capacidades"), lista = $("lista-capacidades");
  if (!bloque || !lista) return;
  if (!CAPACIDADES) { bloque.hidden = true; return; }
  bloque.hidden = false;
  lista.innerHTML = "";
  for (const [ia, nombre] of Object.entries(NOMBRES_IA)) {
    const cap = CAPACIDADES[ia];
    if (!cap) continue;
    const fila = document.createElement("div");
    fila.className = "cap-fila";
    fila.setAttribute("role", "listitem");
    fila.dataset.ia = ia;
    fila.title = cap.motivo || "";

    const cab = document.createElement("div");
    cab.className = "cap-fila-cab";

    const ident = document.createElement("span");
    ident.className = "cap-ia";
    const punto = document.createElement("span");
    punto.className = `mr-punto ${ia}`;
    const nom = document.createElement("strong");
    nom.className = "cap-nombre";
    nom.textContent = nombre;
    ident.append(punto, nom);

    const chips = document.createElement("div");
    chips.className = "cap-chips";
    if (cap.segun_programa) {
      chips.append(chipCap("Según el programa", "aviso"));
    } else {
      const degradadaCap = !cap.edita && /edición está pedida.*sin aislamiento/i.test(cap.motivo || "");
      chips.append(
        chipCap(cap.lee ? "✓ Lee" : "— Lee", cap.lee ? "ok" : "no"),
        chipCap(cap.edita ? "✓ Edita" : (degradadaCap ? "🔒 Edita" : "— Edita"), cap.edita ? "ok" : (degradadaCap ? "bloqueada" : "no")),
      );
      if (cap.ejecuta) {
        chips.append(chipCap(cap.aislado ? "✓ Comandos" : "⚠️ Comandos", cap.aislado ? "ok" : "peligro"));
      } else if (degradadaCap || /shell desactivada/i.test(cap.motivo || "")) {
        chips.append(chipCap("🔒 Comandos", "bloqueada"));
      } else {
        chips.append(chipCap("— Comandos", "no"));
      }
      if (ia === "deepseek" || ia === "aistudio") {
        chips.append(chipCap("Solo texto", "solo-texto"));
      } else if (cap.aislado) {
        chips.append(chipCap("🛡️ Aislada", "aislado"));
      } else if (cap.ejecuta || cap.edita) {
        chips.append(chipCap("⚠️ Sin sandbox", "peligro"));
      } else {
        chips.append(chipCap("Sin sandbox", "aviso"));
      }

    }
    cab.append(ident, chips);
    const motivo = document.createElement("p");
    motivo.className = "cap-motivo";
    motivo.textContent = cap.motivo || "";
    fila.append(cab, motivo);
    lista.append(fila);
  }
}
CASILLAS.forEach(id => $(id)?.addEventListener("change", pintarAvisosPermisos));

// ---------- 05 · Permisos: popover en la barra del compositor ----------
// Cada interruptor se guarda al momento con un POST /config parcial. Los de «Acciones sin aislamiento»
// piden confirmación antes de activarse. Ajustes conserva la sección completa (avisos y detalle por IA).
const PP_FILAS = [
  { id: "claude_puede_editar", icono: "/iconos/ias/claude.svg", titulo: "Claude crea y edita archivos", desc: "Dentro de la carpeta de trabajo sin pedir confirmación" },
  { id: "codex_puede_editar", icono: "/iconos/ias/codex.svg", titulo: "Codex crea y edita archivos", desc: "Dentro de la carpeta de trabajo en su sandbox" },
  { id: "acceso_pc", svg: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>', titulo: "Ver toda la carpeta de usuario", desc: "Amplía la lectura fuera del proyecto actual (~/)" },
  { id: "gemini_puede_editar", peligro: true, icono: "/iconos/ias/gemini.svg", titulo: "Gemini edita y ejecuta sin sandbox", desc: "Desactiva el modo plan de solo lectura en esta sesión",
    confirmar: "¿Dejar que Gemini edite archivos y ejecute comandos sin sandbox durante esta sesión?" },
  { id: "sin_permisos", peligro: true, svg: '<rect x="3" y="4" width="18" height="16" rx="2"/><polyline points="7 9 10 12 7 15"/><line x1="12" y1="15" x2="17" y2="15"/>', titulo: "Sin restricciones en el equipo", desc: "Permite ejecutar cualquier comando sin confirmación",
    confirmar: "¿Quitar las restricciones? Las IAs podrán ejecutar cualquier comando en tu PC sin preguntar hasta que reinicies Parley." },
  { id: "windows_permitir_shell", peligro: true, soloWindows: true, svg: '<rect x="3" y="4" width="18" height="16" rx="2"/><polyline points="7 9 10 12 7 15"/>', titulo: "Windows: permitir comandos", desc: "En Windows no hay sandbox del sistema",
    confirmar: "En Windows no hay sandbox del sistema. ¿Permitir que las IAs ejecuten comandos en tu equipo?" },
];
const ppBoton = $("permisos-pastilla"), ppPop = $("permisos-popover");
let ppGuardando = false;
let ppPendiente = null;   // id del permiso peligroso que espera confirmación dentro del popover

function filaPermiso(f) {
  const b = document.createElement("button");
  b.type = "button"; b.setAttribute("role", "switch");
  b.className = "pp-fila" + (f.peligro ? " peligro" : "");
  b.dataset.permiso = f.id;
  const ico = f.icono
    ? Object.assign(document.createElement("img"), { src: f.icono, alt: "", width: 14, height: 14 })
    : Object.assign(document.createElement("span"), { className: "pp-ico" });
  if (!f.icono) ico.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true">${f.svg}</svg>`;
  const txt = document.createElement("span"); txt.className = "pp-txt";
  const t = document.createElement("strong"); t.textContent = f.titulo;
  const d = document.createElement("small"); d.textContent = f.desc;
  txt.append(t, d);
  const sw = document.createElement("span"); sw.className = "pp-sw"; sw.setAttribute("aria-hidden", "true");
  b.append(ico, txt, sw);
  b.onclick = () => {
    const valor = b.getAttribute("aria-checked") !== "true";
    if (valor && f.confirmar) { ppPendiente = ppPendiente === f.id ? null : f.id; pintarPermisosPopover(); ppConfirmar.scrollIntoView({ block: "nearest" }); ppConfirmar.querySelector(".pp-si")?.focus({ preventScroll: true }); return; }
    cambiarPermisoRapido(f, valor);
  };
  return b;
}
// Franja de confirmación para los permisos peligrosos (sin confirm() nativo).
const ppConfirmar = document.createElement("div");
ppConfirmar.className = "pp-confirmar"; ppConfirmar.setAttribute("role", "alert"); ppConfirmar.hidden = true;
ppConfirmar.innerHTML = '<p></p><div><button type="button" class="pp-no">Cancelar</button><button type="button" class="pp-si">Activar</button></div>';
ppConfirmar.querySelector(".pp-no").onclick = () => {
  const id = ppPendiente; ppPendiente = null; pintarPermisosPopover();
  ppPop.querySelector(`[data-permiso="${id}"]`)?.focus({ preventScroll: true });
};
ppConfirmar.querySelector(".pp-si").onclick = () => {
  const f = PP_FILAS.find(x => x.id === ppPendiente); ppPendiente = null;
  if (f) cambiarPermisoRapido(f, true);
};
$("pp-normales").append(...PP_FILAS.filter(f => !f.peligro).map(filaPermiso));
$("pp-peligrosos").append(...PP_FILAS.filter(f => f.peligro).map(filaPermiso));

function etiquetaCapacidad(ia, cap) {
  if (cap.segun_programa) return ["Según el programa", ""];
  if (ia === "deepseek" || ia === "aistudio") return ["Solo texto", ""];
  if (cap.ejecuta && !cap.aislado) return ["Sin sandbox", "peligro"];
  if (cap.edita) return ["Edita", "ok"];
  if (cap.lee) return ["Solo lectura", ""];
  return ["Solo chat", ""];
}
function pintarPermisosPopover() {
  if (!ppPop) return;
  const p = PERMISOS_GUARDADOS || {};
  const esWindows = Boolean(AISLAMIENTO && AISLAMIENTO.es_windows);
  ppPop.querySelectorAll(".pp-fila").forEach(b => {
    const f = PP_FILAS.find(x => x.id === b.dataset.permiso);
    b.hidden = Boolean(f.soloWindows && !esWindows);
    b.setAttribute("aria-checked", String(!!p[f.id]));
    b.disabled = ppGuardando || !PERMISOS_GUARDADOS;
  });
  const pend = PP_FILAS.find(x => x.id === ppPendiente);
  ppConfirmar.hidden = !pend;
  if (pend) {
    ppConfirmar.querySelector("p").textContent = pend.confirmar;
    ppPop.querySelector(`[data-permiso="${pend.id}"]`).after(ppConfirmar);
  }
  const nivel = $("pp-nivel");
  const [texto, clase] = p.sin_permisos ? ["Sin restricciones", "peligro"]
    : (p.gemini_puede_editar || p.windows_permitir_shell) ? ["Ampliado", "peligro"]
    : p.acceso_pc ? ["Ampliado", "aviso"] : ["Estándar", "ok"];
  nivel.textContent = texto; nivel.className = "pp-nivel " + clase;
  ppBoton.classList.toggle("peligro", clase === "peligro");
  // Aviso: el de Gemini degradado (si lo hay) o la falta de aislamiento del sistema.
  const avisoGem = $("aviso-gemini-plan"), avisoAisl = $("aviso-aislamiento");
  let aviso = "";
  if (avisoGem && !avisoGem.hidden && avisoGem.className === "aj-aviso") aviso = avisoGem.textContent;
  else if (AISLAMIENTO && !AISLAMIENTO.activo && AISLAMIENTO.motor !== "desactivado" && avisoAisl) aviso = avisoAisl.textContent;
  $("pp-aviso").hidden = !aviso; $("pp-aviso").textContent = aviso;
  // Resumen por IA (solo las que están conectadas).
  const lista = $("pp-resumen"); lista.replaceChildren();
  for (const [ia, nombre] of Object.entries(NOMBRES_IA)) {
    const cap = CAPACIDADES && CAPACIDADES[ia];
    if (!cap || document.querySelector(`.modelo-rapido[data-ia="${ia}"]`)?.classList.contains("inactivo")) continue;
    const [etq, cls] = etiquetaCapacidad(ia, cap);
    const fila = document.createElement("span"); fila.className = "pp-cap"; fila.title = cap.motivo || "";
    const img = monograma(fichaIa(ia), nombre);
    const n = document.createElement("strong"); n.textContent = nombre === "OpenRouter free" ? "OpenRouter" : nombre === "Gemini AI Studio" ? "AI Studio" : nombre;
    const e = document.createElement("span"); e.className = "pp-cap-etq " + cls; e.textContent = "· " + etq;
    fila.append(img, n, e); lista.append(fila);
  }
  $("pp-resumen-bloque").hidden = !lista.children.length;
}
async function cambiarPermisoRapido(f, valor) {
  if (ppGuardando || !PERMISOS_GUARDADOS) return;
  ppGuardando = true; pintarPermisosPopover();
  try {
    const c = await post("/config", { [f.id]: valor });
    PERMISOS_GUARDADOS = Object.fromEntries(CASILLAS.map(id => [id, !!c[id]]));
    if ($(f.id)) $(f.id).checked = !!c[f.id];   // en Ajustes solo se toca esta casilla (no pisa otros cambios sin guardar)
    await refrescarEstado();
  } catch (err) {
    mostrarToast("⚠️ No se guardó el permiso: " + err.message, "aviso", 5000);
  } finally {
    ppGuardando = false;
    pintarAvisosPermisos();
    pintarPermisosPopover();
    ppPop.querySelector(`[data-permiso="${f.id}"]`)?.focus({ preventScroll: true });
  }
}
function colocarPermisosPopover() {
  if (ppPop.hidden) return;
  const r = ppBoton.getBoundingClientRect();
  const ancho = Math.min(444, window.innerWidth - 24);
  ppPop.style.width = ancho + "px";
  ppPop.style.left = Math.max(12, Math.min(r.right - ancho, window.innerWidth - ancho - 12)) + "px";
  ppPop.style.bottom = Math.max(12, window.innerHeight - r.top + 8) + "px";
  ppPop.style.maxHeight = Math.max(240, r.top - 20) + "px";
}
function abrirPermisosPopover(abrir = ppPop.hidden, devolverFoco = false) {
  if (abrir === !ppPop.hidden) return;
  ppPop.hidden = !abrir;
  ppPendiente = null;
  ppBoton.setAttribute("aria-expanded", String(abrir));
  if (abrir) {
    pintarPermisosPopover();
    colocarPermisosPopover();
    ppPop.querySelector(".pp-fila:not([hidden])")?.focus({ preventScroll: true });
  } else if (devolverFoco) ppBoton.focus({ preventScroll: true });
}
ppBoton.onclick = () => abrirPermisosPopover();
$("pp-ir-ajustes").onclick = () => {
  abrirPermisosPopover(false);
  if (panel.hidden) abrirAjustes();
  document.querySelector(".aj-permisos")?.scrollIntoView({ block: "start" });
};
document.addEventListener("click", e => {
  if (!ppPop.hidden && !e.composedPath().some(n => n === ppPop || n === ppBoton || n === $("bl-permisos"))) abrirPermisosPopover(false);
});
document.addEventListener("keydown", e => {
  if (e.key === "Escape" && !ppPop.hidden) { e.stopPropagation(); abrirPermisosPopover(false, true); }
}, true);
window.addEventListener("resize", colocarPermisosPopover);
function refrescarEstado() {
  return get("/estado").then(d => { pintarEstado(d); return d; }).catch(() => null);
}

// /estado puede tardar y traer una config anterior a un guardado hecho mientras esperaba: manda la última guardada aquí
async function estadoVigente() {
  const d = await get("/estado");
  while (configEnVuelo.size) await Promise.allSettled([...configEnVuelo]);
  if (ultimaConfig) d.config = ultimaConfig;
  return d;
}

// estado inicial (primero las skills, para marcar las /skill del historial)
fetch("/skills", { headers: CLAVE }).then(r => r.json()).then(d => {
  SKILLS = d.skills || [];
  document.dispatchEvent(new Event("parley:skills"));
}).catch(() => {})
  .then(() => estadoVigente()).then(d => {
    pintarEstado(d);
    let omitirInstalador = false;
    try {
      if (new URLSearchParams(location.search).get("chat") === "1") {
        sessionStorage.setItem("parley_omitir_instalador", "1");
      }
      omitirInstalador = sessionStorage.getItem("parley_omitir_instalador") === "1";
    } catch {}
    if (!omitirInstalador) {
      // Solo mandamos al asistente si no hay NINGUNA IA instalada (quien tiene una sola puede chatear).
      if (!iasActivas().length) {
        location.replace("/app/");
        return;
      }
      fetch("/diagnostico", { headers: CLAVE })
        .then(r => r.ok ? r.json() : null)
        .then(diag => {
          if (!registroIAs?.some(ia => !ia.integrada && ia.activa && ia.disponible) && diag && diag.listo_para_chatear === false) location.replace("/app/");
        })
        .catch(() => {});
    }
    aplicarGuardado(d.config);
    if (d.uso) TODAS_IAS.forEach(ia => pintarUso(ia, d.uso[ia]));
    pintarTiempos();
    sincronizarCasillasPermisos(d.config);
    pintarAvisosPermisos();
    // Ventana nueva: chat vacío. Recarga: vuelve la conversación que tenía esta ventana.
    let guardada = null;
    try { guardada = sessionStorage.getItem("conv"); } catch {}
    if (guardada) abrirConversacion(guardada).catch(() => { fijarConv(null); pintarBienvenidaChat(); });
    else pintarBienvenidaChat();
    try { const b = sessionStorage.getItem("borrador"); if (b && !texto.value) { texto.value = b; ajustarAltura(); } } catch {}
    texto.focus();
    refrescarBarrasReales();
    comprobarActualizacion({ manual: false });
  })
  .catch(() => {});   // /estado con error: se queda el chat como está en vez de lanzar un rechazo sin capturar


// ---- panel «Uso y límites» (pantalla 06): vista completa en el espacio principal ----
const cuotasPanel = $("cuotas"), cuotasBoton = $("bl-uso");
const NOMBRES_AGY = { "Weekly Limit Remaining": "Límite semanal", "Five Hour Limit Remaining": "Sesión actual (5 h)" };
const ICONOS_CUOTA = {
  claude: "/iconos/ias/claude.svg",
  gemini: "/iconos/ias/gemini.svg",
  codex: "/iconos/ias/codex.svg",
  deepseek: "/iconos/ias/openrouter.svg",
  aistudio: "/iconos/ias/aistudio.svg",
};

function totalTiempoConversacion() {
  let total = 0;
  let activas = 0;
  for (const ia of TODAS_IAS) {
    const enVivo = turnoActivo && turnoActivo.ia === ia ? Math.max(0, (Date.now() - turnoActivo.inicio) / 1000) : 0;
    const t = (tiemposSesion[ia] || 0) + enVivo;
    if (t > 0) activas += 1;
    total += t;
  }
  return { total, activas };
}

function pintarResumenCuotas(d = {}) {
  const cont = $("cuotas-resumen");
  if (!cont) return;
  const { total, activas } = totalTiempoConversacion();
  const tiempoTxt = total > 0 ? fmtSeg(total) : "0s";
  const tiempoSub = activas > 0
    ? `${activas} IA${activas === 1 ? "" : "s"} con actividad en este chat`
    : "Sin turnos registrados en este chat";

  let totTok = 0;
  let totTurnos = 0;
  for (const ia of TODAS_IAS) {
    const u = ULTIMO_USO[ia];
    if (!u) continue;
    totTok += Number(u.tokens) || 0;
    totTurnos += Number(u.turnos) || 0;
  }
  const tokTxt = totTok > 0 ? `${fmtTok(totTok)} tokens` : "0 tokens";
  const tokSub = totTurnos > 0 ? `${totTurnos} respuesta${totTurnos === 1 ? "" : "s"} guardada${totTurnos === 1 ? "" : "s"}` : "Guardado en local entre reinicios";

  const st = ULTIMO_ESTADO;
  const disponibles = st
    ? iasActivas().length
    : null;
  const dispTxt = disponibles !== null ? `${disponibles} de ${TODAS_IAS.length}` : "—";

  let cuotasBajas = 0;
  let proximoReinicio = null;
  const considerar = (usado, reinicia) => {
    if (Number(usado) >= 85) cuotasBajas += 1;
    if (reinicia && (!proximoReinicio || reinicia < proximoReinicio)) proximoReinicio = reinicia;
  };
  if (d.claude && d.claude.ok && Array.isArray(d.claude.limites)) {
    d.claude.limites.forEach(l => considerar(l.usado, l.reinicia));
  }
  if (d.gemini && d.gemini.ok && Array.isArray(d.gemini.grupos)) {
    d.gemini.grupos.forEach(g => (g.limites || []).forEach(l => considerar(usadoAgy(l.restante), l.reinicia)));
  }
  if (d.codex && d.codex.ok && Array.isArray(d.codex.limites)) {
    if (d.codex.agotado) cuotasBajas += 1;
    d.codex.limites.forEach(l => considerar(l.usado, l.reinicia));
  }

  const badgeHtml = cuotasBajas > 0
    ? `<span class="cuota-kpi-badge peligro">${cuotasBajas === 1 ? "1 cuota baja" : `${cuotasBajas} cuotas bajas`}</span>`
    : (disponibles !== null ? `<span class="cuota-kpi-badge ok">Disponibles</span>` : "");
  const dispSub = proximoReinicio
    ? `Próximo reinicio en ${hasta(proximoReinicio)}`
    : "Lectura local de las herramientas";

  cont.innerHTML =
    `<article class="cuota-kpi">` +
      `<span class="cuota-kpi-etq">Tiempo en este chat</span>` +
      `<div class="cuota-kpi-val"><strong>${esc(tiempoTxt)}</strong></div>` +
      `<span class="cuota-kpi-sub">${esc(tiempoSub)}</span>` +
    `</article>` +
    `<article class="cuota-kpi">` +
      `<span class="cuota-kpi-etq">Consumo acumulado</span>` +
      `<div class="cuota-kpi-val"><strong>${esc(tokTxt)}</strong></div>` +
      `<span class="cuota-kpi-sub">${esc(tokSub)}</span>` +
    `</article>` +
    `<article class="cuota-kpi">` +
      `<span class="cuota-kpi-etq">Disponibilidad actual</span>` +
      `<div class="cuota-kpi-val"><strong>${esc(dispTxt)}</strong>${badgeHtml}</div>` +
      `<span class="cuota-kpi-sub">${esc(dispSub)}</span>` +
    `</article>`;
}

function filaCuota(nombre, usado, reinicia) {
  const v = valorCuota(usado);
  const texto = `${v.pct}% ${v.etiqueta}`;
  const clase = v.usado >= 85 ? " lleno" : v.usado >= 70 ? " alto" : "";
  const cuando = reinicia ? `Se restablece en ${hasta(reinicia)}` : "";
  return `<div class="cuota${clase}"><div class="cuota-fila"><span>${esc(nombre)}</span><span>${esc(texto)}</span></div>` +
    `<div class="cuota-barra"><i data-pct="${v.pct}"></i></div>` +
    (cuando ? `<div class="cuota-reinicio">${cuando}</div>` : "") + `</div>`;
}

function anilloUso(id) {
  const ia = fichaIa(id);
  if (!ia) return `<img src="${esc(ICONOS_CUOTA[id])}" alt="" width="18" height="18">`;
  const real = REAL[id];
  const tipo = ia.metrica === "cuota" && !real ? "sin-datos" : ia.metrica.replace("_", "-");
  const arco = tipo === "cuota"
    ? `<circle class="ring-arco" cx="22" cy="22" r="19" pathLength="100" stroke-dasharray="${valorCuota(real.usado).pct} 100"/>` : "";
  return `<span class="cuota-anillo cuota-anillo--${tipo}${real?.usado >= 85 ? " cuota-baja" : ""}" data-ia-color="${esc(ia.color)}" aria-hidden="true">
    <svg viewBox="0 0 44 44"><circle class="ring-pista" cx="22" cy="22" r="19"/>${arco}</svg>${monograma(ia, ia.nombre).outerHTML}</span>`;
}

function tarjetaCabecera(ia, nombre, subtitulo, estadoTxt, estadoClase) {
  const ico = anilloUso(ia);
  return `<div class="cuota-card-cab">` +
    `<div class="cuota-card-id">` +
      `${ico}` +
      `<div class="cuota-card-titulos"><h3>${esc(nombre)}</h3><span class="cuota-sub">${esc(subtitulo)}</span></div>` +
    `</div>` +
    `<span class="cuota-badge ${esc(estadoClase)}">${esc(estadoTxt)}</span>` +
  `</div>`;
}

function tarjetaPie(ia) {
  const u = ULTIMO_USO[ia];
  const seg = (tiemposSesion[ia] || 0) + (turnoActivo && turnoActivo.ia === ia ? Math.max(0, (Date.now() - turnoActivo.inicio) / 1000) : 0);
  const izq = `En este chat: ${fmtSeg(seg)}`;
  const der = u && u.turnos ? `${fmtTok(u.tokens)} tokens · ${u.turnos} resp.` : "Sin turnos acumulados";
  return `<div class="cuota-card-pie"><span>${esc(izq)}</span><span>${esc(der)}</span></div>`;
}

function estadoCuotaIa(limites, agotado = false) {
  if (agotado) return { txt: "Límite alcanzado", cls: "peligro" };
  const maxUsado = (limites || []).reduce((m, l) => Math.max(m, Number(l.usado) || 0), 0);
  if (maxUsado >= 85) return { txt: "Cuota baja", cls: "peligro" };
  return { txt: "Disponible", cls: "ok" };
}

function renderizarCuotas(d) {
  const subModo = modoCuotas === "restante"
    ? trCuota("Límites del plan · porcentaje restante")
    : trCuota("Límites del plan · porcentaje usado");
  const sufijoModo = modoCuotas === "restante" ? trCuota("porcentaje restante") : trCuota("porcentaje usado");
  let h = "";

  const c = d.claude || {};
  const cEst = c.ok ? estadoCuotaIa(c.limites) : { txt: "Sin datos", cls: "neutro" };
  h += `<section class="cuotas-sec claude">` +
    tarjetaCabecera("claude", "Claude", `Suscripción local · ${resumen("claude", guardado)}`, cEst.txt, cEst.cls);
  if (c.ok) {
    h += `<p class="sub">${esc(subModo)}</p>` +
      `<div class="cuota-lista">${c.limites.map(l => filaCuota(l.nombre, l.usado, l.reinicia)).join("")}</div>`;
  } else h += `<div class="cuotas-error">${esc(c.error || "Sin datos")}</div>`;
  h += tarjetaPie("claude") + `</section>`;

  const g = d.gemini || {};
  const gLimites = g.ok ? (g.grupos || []).flatMap(gr => (gr.limites || []).map(l => ({ usado: usadoAgy(l.restante) }))) : [];
  const gEst = g.ok ? estadoCuotaIa(gLimites) : { txt: "Sin datos", cls: "neutro" };
  h += `<section class="cuotas-sec gemini">` +
    tarjetaCabecera("gemini", "Gemini", `Antigravity local · ${resumen("gemini", guardado)}`, gEst.txt, gEst.cls);
  if (g.ok) {
    h += `<p class="sub">${esc(subModo)}</p><div class="cuota-lista">`;
    for (const grupo of g.grupos) {
      h += `<p class="sub grupo"><b>${esc(grupo.grupo)}</b></p>`;
      h += grupo.limites.map(l => filaCuota(NOMBRES_AGY[l.nombre] || l.nombre, usadoAgy(l.restante), l.reinicia)).join("");
    }
    h += `</div>`;
  } else h += `<div class="cuotas-error">${esc(g.error || "Sin datos")}</div>`;
  h += tarjetaPie("gemini") + `</section>`;

  const x = d.codex || {};
  const xEst = x.ok ? estadoCuotaIa(x.limites, !!x.agotado) : { txt: "Sin datos", cls: "neutro" };
  const xPlan = x.plan ? ` · Plan ${x.plan.charAt(0).toUpperCase() + x.plan.slice(1)}` : "";
  h += `<section class="cuotas-sec codex">` +
    tarjetaCabecera("codex", "Codex", `CLI local${xPlan} · ${resumen("codex", guardado)}`, xEst.txt, xEst.cls);
  if (x.ok) {
    h += `<p class="sub">Límites del plan${x.plan ? " " + esc(x.plan.charAt(0).toUpperCase() + x.plan.slice(1)) : ""} · ${esc(sufijoModo)}</p>`;
    if (x.agotado) h += `<div class="cuotas-error">Límite alcanzado: Codex no responderá hasta que se restablezca.</div>`;
    h += `<div class="cuota-lista">${x.limites.map(l => filaCuota(l.nombre, l.usado, l.reinicia)).join("")}</div>`;
  } else h += `<div class="cuotas-error">${esc(x.error || "Sin datos")}</div>`;
  h += tarjetaPie("codex") + `</section>`;

  const filasTokens = [];
  for (const [ia, nombre] of [["deepseek", "OpenRouter free"], ["aistudio", "Gemini AI Studio"]]) {
    const u = ULTIMO_USO[ia];
    const activo = ia === "deepseek" ? deepseekActivo : aistudioActivo;
    if (activo || (u && u.turnos)) {
      const val = u && u.turnos ? `${fmtTok(u.tokens)} tokens` : "0 tokens";
      const turnosTxt = u && u.turnos ? `${u.turnos} resp.` : "En espera";
      filasTokens.push(
        `<div class="cuota-tokens-fila">` +
          `<span class="cuota-tokens-ia">${anilloUso(ia)}<span>${esc(nombre)}</span><span class="cuota-solo-txt">Solo texto</span></span>` +
          `<span class="cuota-tokens-der"><span class="cuota-tokens-val">${esc(val)}</span><span class="cuota-tokens-turnos">${esc(turnosTxt)}</span></span>` +
        `</div>`
      );
    }
  }
  if (filasTokens.length) {
    h += `<section class="cuotas-sec tokens">` +
      `<div class="cuota-card-cab"><div class="cuota-card-titulos"><h3>${esc(trCuota("Proveedores por tokens"))}</h3><span class="cuota-sub">${esc(trCuota("Consumo acumulado en tokens (sin barra de %)"))}</span></div><span class="cuota-badge ok">Vía OmniRoute</span></div>` +
      `<div class="cuota-tokens-lista">${filasTokens.join("")}</div>` +
      `</section>`;
  }

  for (const ia of registroIAs || []) {
    if (ia.metrica !== "sin_datos") continue;
    h += `<section class="cuotas-sec" data-ia-color="${esc(ia.color)}">${anilloUso(ia.id)}<h3>${esc(ia.nombre)}</h3><p class="cuota-sin-datos-nota">Sin datos de uso</p>${tarjetaPie(ia.id)}</section>`;
  }
  $("cuotas-cuerpo").innerHTML = h;
  $("cuotas-cuerpo").querySelectorAll("i[data-pct]").forEach(i => { i.style.width = i.dataset.pct + "%"; });   // la CSP no admite style="" en el HTML
  $("cuotas-act").textContent = d.actualizado ? "Última lectura " + new Date(d.actualizado * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) + " · Local" : "";
  pintarResumenCuotas(d);
  actualizarBotonesModoCuotas();
}
function pintarCuotas(d) {
  resumenReal(d);
  renderizarCuotas(d);
}
function cargarCuotas(forzar) {
  const b = $("cuotas-refrescar");
  b.classList.add("girando");
  if (!$("cuotas-cuerpo").innerHTML) $("cuotas-cuerpo").innerHTML = '<p class="sub">Consultando…</p>';
  return get("/cuotas" + (forzar ? "?refrescar=1" : "")).then(pintarCuotas)
    .catch(() => { $("cuotas-cuerpo").innerHTML = '<div class="cuotas-error">No se pudieron consultar los límites.</div>'; })
    .finally(() => b.classList.remove("girando"));
}
function alternarCuotas(abrir) {
  abrir = abrir ?? cuotasPanel.hidden;
  cuotasPanel.hidden = !abrir;
  cuotasBoton.setAttribute("aria-expanded", String(abrir));
  if (abrir) {
    actualizarBotonesModoCuotas();
    pintarResumenCuotas(ULTIMAS_CUOTAS || {});
    cargarCuotas(false);
  }
}
actualizarBotonesModoCuotas();
$("cuotas-modo")?.querySelectorAll("button[data-modo-cuotas]").forEach(b => {
  b.addEventListener("click", () => fijarModoCuotas(b.dataset.modoCuotas));
});
cuotasBoton.addEventListener("click", () => alternarCuotas());
$("cuotas-volver")?.addEventListener("click", () => { alternarCuotas(false); cuotasBoton.focus(); });
$("cuotas-refrescar").addEventListener("click", () => cargarCuotas(true));
document.addEventListener("keydown", e => {
  if (e.key === "Escape" && !cuotasPanel.hidden) { e.stopPropagation(); alternarCuotas(false); cuotasBoton.focus(); }
}, true);

setInterval(refrescarBarrasReales, 5 * 60 * 1000);

// ---- actualizaciones: aviso discreto al abrir (máx. 1 vez/día) + insignia + panel en Ajustes ----
const ACT_CACHE_KEY = "parley_actualizacion_cache";
const ACT_OCULTO_KEY = "parley_actualizacion_banner_oculto";
const ACT_INTERVALO_MS = 24 * 60 * 60 * 1000;
const ACT_ESPERA_REINICIO_MS = 1000;
const ACT_POLL_SALUD_MS = 500;
const ACT_TIMEOUT_REINICIO_MS = 30000;

const trAct = (es, vars) => (window.t ? window.t(es, vars)
  : (vars ? es.replace(/\{(\w+)\}/g, (m, k) => (k in vars ? vars[k] : m)) : es));

let estadoAct = null;
let comprobandoAct = false;
let actualizandoAct = false;
let reinicioAgotado = false;
let errorAct = "";
let mensajeProgresoAct = "";

function leerCacheAct() {
  try {
    const raw = localStorage.getItem(ACT_CACHE_KEY);
    if (!raw) return null;
    const cache = JSON.parse(raw);
    if (cache && typeof cache.ts === "number" && cache.datos && typeof cache.datos === "object") {
      return cache;
    }
  } catch {}
  return null;
}
function guardarCacheAct(datos) {
  try { localStorage.setItem(ACT_CACHE_KEY, JSON.stringify({ ts: Date.now(), datos })); } catch {}
}
function versionOcultaBanner() {
  try { return localStorage.getItem(ACT_OCULTO_KEY) || ""; } catch { return ""; }
}
function ocultarBannerVersion(version) {
  try { localStorage.setItem(ACT_OCULTO_KEY, String(version || "")); } catch {}
}
function limpiarBannerOculto() {
  try { localStorage.removeItem(ACT_OCULTO_KEY); } catch {}
}

async function pedirActualizacion() {
  const pedir = () => fetch("/actualizacion", { headers: CLAVE });
  let r = await pedir();
  if (r.status === 403 && await renovarClave()) r = await pedir();
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.error || `El servidor respondió ${r.status}`);
  return d;
}

function pintarActualizacion() {
  const hayNueva = Boolean(estadoAct && estadoAct.hay_nueva && estadoAct.ultima);
  const actual = (estadoAct && estadoAct.actual && estadoAct.actual !== "desconocida") ? estadoAct.actual : "";
  const ultima = (estadoAct && estadoAct.ultima) || "";
  const notas = (estadoAct && typeof estadoAct.notas === "string") ? estadoAct.notas.trim() : "";

  const insignia = $("ajustes-insignia");
  if (insignia) insignia.hidden = !hayNueva;
  const ajustesBtn = $("ajustes");
  if (ajustesBtn) {
    const etq = hayNueva
      ? trAct("Ajustes — Parley {ultima} disponible", { ultima })
      : trAct("Ajustes");
    ajustesBtn.title = etq;
    ajustesBtn.setAttribute("aria-label", etq);
    const blAjustes = $("bl-ajustes");
    if (blAjustes) { blAjustes.title = etq; blAjustes.setAttribute("aria-label", etq); }
  }

  const banner = $("banner-actualizacion");
  if (banner) {
    const mostrarBanner = (hayNueva && versionOcultaBanner() !== ultima) || actualizandoAct || reinicioAgotado;
    banner.hidden = !mostrarBanner;

    const tituloEl = $("act-banner-titulo");
    if (tituloEl) {
      tituloEl.textContent = ultima
        ? trAct("Parley {ultima} disponible", { ultima })
        : trAct("Actualización de Parley");
    }

    const estadoEl = $("act-banner-estado");
    if (estadoEl) {
      estadoEl.textContent = mensajeProgresoAct
        ? mensajeProgresoAct
        : (actual ? trAct("(tienes {actual})", { actual }) : "");
    }

    const notasEl = $("act-banner-notas");
    const notasBtn = $("act-banner-notas-btn");
    if (notasEl && notasBtn) {
      const hayNotas = Boolean(hayNueva && notas && !actualizandoAct && !reinicioAgotado);
      notasBtn.hidden = !hayNotas;
      notasEl.textContent = hayNotas ? notas : "";
      if (!hayNotas) notasEl.hidden = true;
      const abiertas = hayNotas && !notasEl.hidden;
      notasBtn.setAttribute("aria-expanded", String(abiertas));
      notasBtn.textContent = trAct(abiertas ? "Ocultar novedades" : "Ver novedades");
    }

    const actBtn = $("act-banner-actualizar");
    if (actBtn) {
      actBtn.hidden = reinicioAgotado || !hayNueva;
      actBtn.disabled = actualizandoAct;
    }

    const recBtn = $("act-banner-recargar");
    if (recBtn) recBtn.hidden = !reinicioAgotado;

    const cerrarBtn = $("act-banner-cerrar");
    if (cerrarBtn) cerrarBtn.disabled = actualizandoAct;

    const errBanner = $("act-banner-error");
    if (errBanner) {
      errBanner.hidden = !errorAct;
      errBanner.textContent = errorAct || "";
    }
  }

  const ajEstado = $("act-ajustes-estado");
  if (ajEstado) {
    if (mensajeProgresoAct) {
      ajEstado.textContent = mensajeProgresoAct;
    } else if (comprobandoAct) {
      ajEstado.textContent = trAct("Comprobando actualizaciones…");
    } else if (hayNueva) {
      ajEstado.textContent = actual
        ? trAct("Parley {ultima} disponible (tienes {actual}).", { ultima, actual })
        : trAct("Parley {ultima} disponible.", { ultima });
    } else if (actual && !errorAct) {
      ajEstado.textContent = trAct("Tienes la última versión (Parley {actual}).", { actual });
    } else {
      ajEstado.textContent = trAct("Comprueba si hay una versión nueva de Parley.");
    }
  }

  const ajNotas = $("act-ajustes-notas");
  if (ajNotas) {
    const verNotasAj = Boolean(hayNueva && notas);
    ajNotas.hidden = !verNotasAj;
    ajNotas.textContent = verNotasAj ? notas : "";
  }

  const ajErr = $("act-ajustes-error");
  if (ajErr) {
    ajErr.hidden = !errorAct;
    ajErr.textContent = errorAct || "";
  }

  const buscarBtn = $("act-buscar");
  if (buscarBtn) buscarBtn.disabled = comprobandoAct || actualizandoAct || reinicioAgotado;

  const ajActBtn = $("act-ajustes-actualizar");
  if (ajActBtn) {
    ajActBtn.hidden = !hayNueva || reinicioAgotado;
    ajActBtn.disabled = actualizandoAct || comprobandoAct;
  }

  const ajRecBtn = $("act-ajustes-recargar");
  if (ajRecBtn) ajRecBtn.hidden = !reinicioAgotado;
}

async function comprobarActualizacion({ manual = false } = {}) {
  if (actualizandoAct || comprobandoAct) return;
  if (!manual) {
    const cache = leerCacheAct();
    if (cache && (Date.now() - cache.ts) < ACT_INTERVALO_MS) {
      estadoAct = cache.datos;
      errorAct = "";
      pintarActualizacion();
      return;
    }
  }
  comprobandoAct = true;
  if (manual) {
    errorAct = "";
    pintarActualizacion();
  }
  try {
    const d = await pedirActualizacion();
    if (d.error) {
      const actual = (d.actual && d.actual !== "desconocida") ? d.actual : "";
      if (actual && !estadoAct) {
        estadoAct = { actual, ultima: "", hay_nueva: false, notas: "" };
      }
      if (manual) {
        errorAct = actual
          ? trAct("Parley {actual} · No se pudo comprobar: {motivo}", { actual, motivo: d.error })
          : trAct("No se pudo comprobar: {motivo}", { motivo: d.error });
      }
    } else {
      const datos = {
        actual: d.actual || "",
        ultima: d.ultima || "",
        hay_nueva: Boolean(d.hay_nueva),
        notas: String(d.notas || ""),
      };
      estadoAct = datos;
      errorAct = "";
      guardarCacheAct(datos);
      if (!datos.hay_nueva) limpiarBannerOculto();
    }
  } catch (e) {
    if (manual) {
      errorAct = trAct("No se pudo comprobar: {motivo}", { motivo: e?.message || "sin conexión" });
    }
  } finally {
    comprobandoAct = false;
    pintarActualizacion();
  }
}

async function esperarReinicioYRecargar() {
  await new Promise(resolve => setTimeout(resolve, ACT_ESPERA_REINICIO_MS));
  const inicio = Date.now();
  while (Date.now() - inicio < ACT_TIMEOUT_REINICIO_MS) {
    const ctrl = typeof AbortController !== "undefined" ? new AbortController() : null;
    const tId = ctrl ? setTimeout(() => ctrl.abort(), 2000) : null;
    try {
      const r = await fetch("/salud", { cache: "no-store", signal: ctrl ? ctrl.signal : undefined });
      if (r.ok) {
        const d = await r.json().catch(() => null);
        if (d && d.ok === true) {
          if (tId) clearTimeout(tId);
          location.reload();
          return;
        }
      }
    } catch {
      // El servidor sigue reiniciándose: reintentar tras una pausa.
    } finally {
      if (tId) clearTimeout(tId);
    }
    await new Promise(resolve => setTimeout(resolve, ACT_POLL_SALUD_MS));
  }
  actualizandoAct = false;
  reinicioAgotado = true;
  mensajeProgresoAct = trAct("El reinicio está tardando más de lo normal. Recarga la página o vuelve a abrir Parley.");
  pintarActualizacion();
}

async function aplicarActualizacion() {
  if (actualizandoAct) return;
  actualizandoAct = true;
  reinicioAgotado = false;
  errorAct = "";
  mensajeProgresoAct = trAct("Descargando y verificando actualización…");
  pintarActualizacion();
  try {
    const res = await post("/actualizar", {});
    const nuevaVer = res.version || (estadoAct && estadoAct.ultima) || "";
    estadoAct = { actual: nuevaVer, ultima: nuevaVer, hay_nueva: false, notas: "" };
    guardarCacheAct(estadoAct);
    limpiarBannerOculto();
    mensajeProgresoAct = trAct("Actualizado a Parley {version}. Reiniciando el servidor…", { version: nuevaVer });
    pintarActualizacion();
    await esperarReinicioYRecargar();
  } catch (e) {
    actualizandoAct = false;
    mensajeProgresoAct = "";
    errorAct = trAct("No se pudo actualizar: {motivo}", { motivo: e?.message || "error desconocido" });
    pintarActualizacion();
    mostrarToast(errorAct, "error", 7000);
  }
}

$("act-banner-notas-btn")?.addEventListener("click", () => {
  const notasEl = $("act-banner-notas");
  if (!notasEl) return;
  notasEl.hidden = !notasEl.hidden;
  pintarActualizacion();
});
$("act-banner-cerrar")?.addEventListener("click", () => {
  if (estadoAct && estadoAct.ultima) ocultarBannerVersion(estadoAct.ultima);
  pintarActualizacion();
});
$("act-banner-actualizar")?.addEventListener("click", () => { aplicarActualizacion(); });
$("act-ajustes-actualizar")?.addEventListener("click", () => { aplicarActualizacion(); });
$("act-buscar")?.addEventListener("click", () => { comprobarActualizacion({ manual: true }); });
$("act-banner-recargar")?.addEventListener("click", () => { location.reload(); });
$("act-ajustes-recargar")?.addEventListener("click", () => { location.reload(); });
