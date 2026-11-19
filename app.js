const $ = id => document.getElementById(id);
// Clave de esta sesión: el servidor la pone en la página y rechaza cualquier petición sin ella.
// Así otra web abierta en el navegador no puede mandar mensajes ni cambiar los permisos.
const CLAVE = { "X-Chat-Token": document.querySelector('meta[name="chat-token"]').content };
const chat = $("chat"), texto = $("texto");
let pendientes = [];   // imágenes subidas que aún no se enviaron
let SKILLS = [];       // [{nombre, descripcion}] que manda el servidor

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

function burbuja(autor, contenido = "", { modelo = "", chips = [], imagenes = [] } = {}) {
  const esIA = autor !== "Tú";
  const div = document.createElement("div");
  div.className = `msg ${autor}`;
  const cab = document.createElement("div"); cab.className = "cabecera-msg";
  const avatar = document.createElement("span"); avatar.className = "avatar";
  avatar.textContent = autor === "Tú" ? "🙂" : autor === "Claude" ? "✳️" : autor === "Gemini" ? "✦" : "⚠️";
  const a = document.createElement("span"); a.className = "autor"; a.textContent = autor;
  const m = document.createElement("span"); m.className = "modelo";
  ponerEtiqueta(m, modelo, modelo.startsWith("✓"));
  cab.append(avatar, a, m);
  let raw = contenido;
  if (esIA) {
    const copiar = document.createElement("button");
    copiar.className = "copiar"; copiar.title = "Copiar mensaje"; copiar.textContent = "Copiar";
    copiar.onclick = () => copiarTexto(raw, copiar);
    cab.append(copiar);
  }
  const ch = document.createElement("div"); ch.className = "chips";
  const c = document.createElement("div"); c.className = "contenido" + (esIA ? " md" : "");
  const im = document.createElement("div"); im.className = "imagenes";
  div.append(cab, ch, c, im);
  const poner = t => { raw = t; if (esIA) c.innerHTML = markdown(t); else c.textContent = t; marcarPregunta(div, t); };
  poner(contenido);
  if (!esIA) skillsInvocadas(contenido).forEach(s => chip(ch, "skill", s));
  chips.forEach(x => chip(ch, x.tipo, x.v));
  const ponerImagenes = lista => (lista || []).forEach(n => {
    const src = "/adjuntos/" + encodeURIComponent(n);
    const i = document.createElement("img"); i.src = src; i.title = "Abrir en grande";
    i.onclick = () => window.open(src, "_blank");
    if (!esIA) return im.append(i);
    const f = document.createElement("figure"); f.className = "img-ia";
    const d = document.createElement("a"); d.className = "descargar"; d.href = src;
    d.download = n.replace(/^\d+_/, ""); d.textContent = "⬇ Descargar";
    f.append(i, d); im.append(f);
  });
  ponerImagenes(imagenes);
  chat.append(div); bajar(true);
  return { div, chips: ch, modelo: m, poner, ponerImagenes, agregar: t => poner(raw + t), texto: () => raw };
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

async function copiarTexto(t, boton) {
  try { await navigator.clipboard.writeText(t); } catch { return; }
  const antes = boton.textContent; boton.textContent = "✓ Copiado"; boton.classList.add("hecho");
  setTimeout(() => { boton.textContent = antes; boton.classList.remove("hecho"); }, 1400);
}
chat.addEventListener("click", e => {
  const b = e.target.closest(".copiar-codigo");
  if (b) copiarTexto(b.parentElement.querySelector("code").textContent, b);
});

// ---------- red ----------
async function post(ruta, datos = {}) {
  const r = await fetch(ruta, { method: "POST", headers: { "Content-Type": "application/json", ...CLAVE }, body: JSON.stringify(datos) });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.error || `El servidor respondió ${r.status}`);
  return d;
}

// Pide una respuesta y la muestra en vivo. Devuelve el texto final.
async function turno(ia) {
  const b = burbuja(ia === "claude" ? "Claude" : "Gemini");
  b.div.classList.add("escribiendo");
  let final = "";
  try {
    const r = await fetch("/responder", { method: "POST", headers: { "Content-Type": "application/json", ...CLAVE }, body: JSON.stringify({ ia }) });
    if (!r.ok) {   // p. ej. 403 si el servidor se reinició y esta pestaña tiene la clave vieja
      const d = await r.json().catch(() => ({}));
      b.poner("⚠️ " + (d.error || `El servidor respondió ${r.status}.`));
      b.div.classList.remove("escribiendo");
      return "";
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
        const ev = JSON.parse(l);
        const abajo = cercaDelFinal();
        if (ev.t === "inicio") ponerEtiqueta(b.modelo, ev.modelo, false);
        else if (ev.t === "modelo") ponerEtiqueta(b.modelo, "✓ " + ev.v + (b.modelo.textContent.match(/ · esfuerzo .*/) || [""])[0], true);
        else if (ev.t === "texto") b.agregar(ev.v);
        else if (ev.t === "chip") chip(b.chips, ev.tipo, ev.v);
        else if (ev.t === "fin") { final = ev.texto; b.poner(final); b.ponerImagenes(ev.imagenes); if (ev.modelo) ponerEtiqueta(b.modelo, ev.modelo, ev.real); }
        if (abajo) bajar(true);
      }
    }
  } catch (e) {
    b.poner("⚠️ Se cortó la conexión con el servidor. ¿Sigue en marcha? Ábrelo otra vez con «SupremacyChat» en el menú de aplicaciones.");
  }
  b.div.classList.remove("escribiendo");
  return final;
}

// Hace hablar a una lista de IAs en orden. Si una pregunta con ❓, las demás esperan.
async function turnos(lista) {
  for (const ia of lista) {
    const t = await turno(ia);
    if (t.trim().startsWith("❓")) break;
  }
}

// ---------- acciones ----------
const botones = ["enviar", "debatir", "reiniciar", "adjuntar"].map($);
function bloquear(si) { botones.forEach(b => b.disabled = si); }
function quienes() { const v = $("quien").value; return v === "ambos" ? ["claude", "gemini"] : [v]; }

function ajustarAltura() { texto.style.height = "auto"; texto.style.height = Math.min(texto.scrollHeight, 220) + "px"; }

async function enviar() {
  const msg = texto.value.trim();
  if (!msg && !pendientes.length) return;
  if ($("enviar").disabled) return;
  const imagenes = pendientes; pendientes = []; $("previas").innerHTML = "";
  texto.value = ""; ajustarAltura(); cerrarPaleta(); bloquear(true);
  burbuja("Tú", msg, { imagenes });
  try {
    await post("/mensaje", { texto: msg, imagenes });
    await turnos(quienes());
  } catch (e) {
    burbuja("Sistema", "⚠️ No se pudo enviar: " + e.message);
  }
  bloquear(false); texto.focus();
}

async function subir(archivos) {
  for (const f of archivos) {
    if (!f.type.startsWith("image/")) continue;
    if (f.size > 20_000_000) { alert(`«${f.name}» pesa más de 20 MB.`); continue; }
    const datos = await new Promise(ok => { const r = new FileReader(); r.onload = () => ok(r.result); r.readAsDataURL(f); });
    let nombre;
    try { ({ nombre } = await post("/subir", { nombre: f.name || "captura.png", datos })); }
    catch (e) { alert(`No se pudo adjuntar «${f.name}»: ${e.message}`); continue; }
    pendientes.push(nombre);
    const i = document.createElement("img"); i.src = "/adjuntos/" + nombre; i.title = "Clic para quitar";
    i.onclick = () => { pendientes = pendientes.filter(n => n !== nombre); i.remove(); };
    $("previas").append(i);
  }
}

// ---------- menú "/" (skills y acciones, como en Claude) ----------
const paleta = $("paleta");
const elegirQuien = v => () => { $("quien").value = v; };
const ACCIONES = [
  { icono: "📎", nombre: "Adjuntar imagen", desc: "Sube una o varias imágenes", hacer: () => $("archivo").click() },
  { icono: "🔁", nombre: "Que conversen entre ellos", desc: "Cada IA opina sobre lo que dijo la otra", hacer: () => $("debatir").click() },
  { icono: "✳️", nombre: "Responde solo Claude", desc: "", hacer: elegirQuien("claude") },
  { icono: "✦", nombre: "Responde solo Gemini", desc: "", hacer: elegirQuien("gemini") },
  { icono: "👥", nombre: "Responden los dos", desc: "", hacer: elegirQuien("ambos") },
  { icono: "⚙️", nombre: "Ajustes", desc: "Modelos y permisos", hacer: () => $("ajustes").click() },
  { icono: "🧹", nombre: "Nueva conversación", desc: "Borra el historial", hacer: () => $("reiniciar").click() },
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

function filtrarPaleta() {
  token = tokenEnCursor();
  if (!token) return cerrarPaleta();
  const q = token.q, tiene = s => (s || "").toLowerCase().includes(q);
  const empieza = s => s.toLowerCase().split(":").pop().startsWith(q);
  const porNombre = SKILLS.filter(s => tiene(s.nombre)).sort((a, b) => empieza(b.nombre) - empieza(a.nombre));
  const porDesc = q ? SKILLS.filter(s => !tiene(s.nombre) && tiene(s.descripcion)) : [];
  // Las acciones solo tienen sentido si el "/" está al inicio del mensaje.
  const acciones = texto.value.slice(0, token.inicio).trim() ? [] : ACCIONES.filter(a => tiene(a.nombre));
  opciones = [
    ...[...porNombre, ...porDesc].map(s => ({ tipo: "skill", icono: "🧩", nombre: s.nombre, desc: s.descripcion, origen: s.origen })),
    ...acciones.map(a => ({ ...a, tipo: "accion" })),
  ];
  sel = 0; pintarPaleta();
}

function pintarPaleta() {
  paleta.innerHTML = ""; paleta.hidden = false;
  if (!opciones.length) { paleta.innerHTML = '<div class="vacio">Ninguna skill coincide</div>'; info.hidden = true; return; }
  let grupo = "";
  opciones.forEach((o, i) => {
    if (o.tipo !== grupo) {
      grupo = o.tipo;
      const t = document.createElement("div"); t.className = "grupo";
      t.textContent = grupo === "accion" ? "Acciones" : `Skills · Claude y Gemini (${opciones.filter(x => x.tipo === "skill").length})`;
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
    pie.textContent = `✳️ Claude · ✦ Gemini  —  skill ${o.origen === "plugin" ? "de plugin" : "personal"}`;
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
    o.hacer();
  } else {
    const antes = texto.value.slice(0, t.inicio), despues = texto.value.slice(t.fin).replace(/^\S*/, "");
    const insertado = `/${o.nombre} `;
    texto.value = antes + insertado + despues.replace(/^\s+/, "");
    const pos = antes.length + insertado.length;
    texto.setSelectionRange(pos, pos);
  }
  ajustarAltura(); texto.focus();
}

function cerrarPaleta() { paleta.hidden = true; info.hidden = true; opciones = []; token = null; }

texto.addEventListener("input", () => { ajustarAltura(); filtrarPaleta(); });
texto.addEventListener("click", filtrarPaleta);
texto.addEventListener("keyup", e => { if (e.key === "ArrowLeft" || e.key === "ArrowRight" || e.key === "Home" || e.key === "End") filtrarPaleta(); });
paleta.addEventListener("scroll", mostrarInfo);
texto.addEventListener("blur", () => setTimeout(cerrarPaleta, 120));
texto.addEventListener("keydown", e => {
  if (!paleta.hidden && opciones.length) {
    if (e.key === "ArrowDown") { e.preventDefault(); sel = (sel + 1) % opciones.length; return marcarActiva(); }
    if (e.key === "ArrowUp") { e.preventDefault(); sel = (sel - 1 + opciones.length) % opciones.length; return marcarActiva(); }
    if (e.key === "Enter" || e.key === "Tab") { e.preventDefault(); return elegir(opciones[sel]); }
  }
  if (e.key === "Escape") return cerrarPaleta();
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); enviar(); }
});
texto.addEventListener("paste", e => { const f = [...e.clipboardData.files]; if (f.length) { e.preventDefault(); subir(f); } });

// atajo: "/" en cualquier parte abre el menú
document.addEventListener("keydown", e => {
  if (e.key === "/" && document.activeElement !== texto && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)) {
    // Agrega el "/" al final de lo que ya escribiste, sin borrarlo.
    e.preventDefault(); texto.focus();
    texto.value += (texto.value && !/\s$/.test(texto.value) ? " " : "") + "/";
    texto.setSelectionRange(texto.value.length, texto.value.length);
    ajustarAltura(); filtrarPaleta();
  }
});

$("enviar").onclick = enviar;
$("debatir").onclick = async () => { bloquear(true); await turnos(["claude", "gemini"]); bloquear(false); };
$("reiniciar").onclick = async () => {
  if (chat.children.length && !confirm("¿Borrar toda la conversación?")) return;
  try { await post("/reiniciar"); chat.innerHTML = ""; }
  catch (e) { burbuja("Sistema", "⚠️ No se pudo borrar: " + e.message); }
};
$("adjuntar").onclick = () => $("archivo").click();
$("archivo").onchange = e => { subir(e.target.files); e.target.value = ""; };

// arrastrar y soltar imágenes
document.addEventListener("dragover", e => { e.preventDefault(); document.body.classList.add("zona-soltar"); });
document.addEventListener("dragleave", e => { if (!e.relatedTarget) document.body.classList.remove("zona-soltar"); });
document.addEventListener("drop", e => { e.preventDefault(); document.body.classList.remove("zona-soltar"); subir(e.dataTransfer.files); });

// ajustes
const CASILLAS = ["claude_puede_editar", "gemini_puede_editar", "acceso_pc", "sin_permisos"];
const panel = $("panel-ajustes");
function abrirAjustes() { elegido = structuredClone(guardado); panel.hidden = false; pintarModelos(); cargarModelos(true); }
$("ajustes").onclick = () => panel.hidden ? abrirAjustes() : (panel.hidden = true);
$("cerrar-ajustes").onclick = () => { panel.hidden = true; };
document.querySelectorAll(".modelo-rapido").forEach(b => b.onclick = abrirAjustes);
document.addEventListener("keydown", e => { if (e.key === "Escape" && !panel.hidden) panel.hidden = true; });

// ---------- modelos: tarjetas + esfuerzo/nivel ----------
const NIVELES = { low: "Bajo", medium: "Medio", high: "Alto", xhigh: "Muy alto", max: "Máximo" };
const ORDEN_NIVEL = Object.keys(NIVELES);
const RE_NIVEL = /-(low|medium|high|xhigh|max)$/;
// Descripciones en español para los alias de Claude (si aparece uno nuevo, se usa la de Claude Code).
const DESC_ES = {
  default: "El recomendado de tu cuenta",
  opus: "Equilibrado: trabajo complejo y del día a día",
  sonnet: "Más rápido y económico, para tareas simples",
  fable: "El más potente, para los retos más difíciles",
  haiku: "El más rápido, para respuestas cortas",
};
let LISTA = { claude: [], gemini: [] };                         // lo que manda /modelos
let guardado = { claude: "", esfuerzo: "", gemini: "" };          // lo que hay en config.json
let servidorNuevo = true;   // false si servidor.py es la versión vieja (no conoce el esfuerzo)
let elegido = { ...guardado };                                    // lo marcado en el panel (aún sin guardar)

// Claude: los alias (opus, sonnet…) siempre apuntan a la versión más nueva; los IDs largos son versiones fijas.
const claudeInfo = id => LISTA.claude.find(m => m.id === (id || "default"));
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
  b.innerHTML = `<span class="t-titulo"></span><span class="t-sub"></span>${real ? '<span class="t-real"></span>' : ""}`;
  b.querySelector(".t-titulo").textContent = titulo;
  b.querySelector(".t-sub").textContent = sub || "";
  if (real) b.querySelector(".t-real").textContent = real;
  b.onclick = alHacerClic;
  cont.append(b);
}

function segmentos(cont, opciones, actual, alElegir) {
  cont.innerHTML = "";
  opciones.forEach(([valor, texto]) => {
    const b = document.createElement("button");
    b.type = "button"; b.textContent = texto; b.dataset.nivel = valor || "cuenta";
    b.className = valor === actual ? "activo" : "";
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
  fams.forEach(f => tarjeta(tg, {
    activo: !!elegido.gemini && f.base === sel.base, titulo: f.nombre,
    sub: f.niveles.length > 1 ? `${f.niveles.length} niveles` : "", real: f.base,
    alHacerClic: () => {
      // Al cambiar de familia se queda el mismo nivel si existe; si no, el del medio.
      const n = f.niveles.includes(sel.nivel) ? sel.nivel : f.niveles[Math.floor((f.niveles.length - 1) / 2)] || "";
      elegido.gemini = n ? `${f.base}-${n}` : f.base; $("gemini_modelo_otro").value = ""; pintarModelos();
    },
  }));
  const fam = fams.find(f => f.base === sel.base);
  $("gemini-nivel-bloque").hidden = !(elegido.gemini && fam && fam.niveles.length);
  if (fam) segmentos($("gemini-nivel"), fam.niveles.map(n => [n, NIVELES[n] || n]), sel.nivel,
    v => { elegido.gemini = `${fam.base}-${v}`; pintarModelos(); });

  // Si el modelo guardado no está en la lista, se muestra en "Otro".
  const conocidoC = !actualC || LISTA.claude.some(m => m.id === actualC) || !LISTA.claude.length;
  const conocidoG = !elegido.gemini || LISTA.gemini.some(m => m.id === elegido.gemini) || !LISTA.gemini.length;
  if (!conocidoC) $("claude_modelo_otro").value = actualC;
  if (!conocidoG) $("gemini_modelo_otro").value = elegido.gemini;
  $("aj-resumen").textContent = `Se usará: ✳️ ${resumen("claude", leerElegido())}  ·  ✦ ${resumen("gemini", leerElegido())}`;
}

// Lo que se guardará (el campo "Otro" manda si tiene algo escrito).
function leerElegido() {
  const oc = $("claude_modelo_otro").value.trim(), og = $("gemini_modelo_otro").value.trim();
  return { claude: oc || (elegido.claude === "default" ? "" : elegido.claude), esfuerzo: elegido.esfuerzo, gemini: og || elegido.gemini };
}

// Texto corto y legible, p. ej. "Sonnet 5.5 · alto" o "Gemini 4 Argon · Medio".
function resumen(ia, c) {
  if (ia === "claude") {
    const m = claudeInfo(c.claude);
    const nombre = !c.claude ? "por defecto" : m ? m.nombre : c.claude;
    return nombre + (c.esfuerzo ? ` · ${(NIVELES[c.esfuerzo] || c.esfuerzo).toLowerCase()}` : "");
  }
  if (!c.gemini) return "por defecto";
  const { base, nivel } = separarGemini(c.gemini), f = familiasGemini().find(x => x.base === base);
  return (f ? f.nombre : base) + (nivel ? ` · ${(NIVELES[nivel] || nivel).toLowerCase()}` : "");
}

function aplicarGuardado(c, delServidor = true) {
  if (delServidor) servidorNuevo = "claude_esfuerzo" in c;
  guardado = { claude: c.claude_modelo || "", esfuerzo: c.claude_esfuerzo || "", gemini: c.gemini_modelo || "" };
  $("mr-claude").textContent = resumen("claude", guardado);
  $("mr-gemini").textContent = resumen("gemini", guardado);
}

["claude_modelo_otro", "gemini_modelo_otro"].forEach(id => $(id).addEventListener("input", () =>
  $("aj-resumen").textContent = `Se usará: ✳️ ${resumen("claude", leerElegido())}  ·  ✦ ${resumen("gemini", leerElegido())}`));

$("guardar-ajustes").onclick = async () => {
  const e = leerElegido();
  let c;
  try {
    c = await post("/config", {
      claude_modelo: e.claude, claude_esfuerzo: e.esfuerzo, gemini_modelo: e.gemini,
      ...Object.fromEntries(CASILLAS.map(id => [id, $(id).checked])),
    });
  } catch (err) {
    $("aj-resumen").textContent = "⚠️ No se guardó: " + err.message;
    return;
  }
  aplicarGuardado(c);
  const b = $("guardar-ajustes"); b.textContent = "✓ Guardado";
  setTimeout(() => { b.textContent = "Guardar"; panel.hidden = true; }, 600);
};

// Pide a claude y agy los modelos que tienes disponibles AHORA (se repite al abrir Ajustes).
let cargandoModelos = false;
function cargarModelos(refrescar = false) {
  if (cargandoModelos) return;
  cargandoModelos = true; $("aj-cargando").hidden = false;
  fetch("/modelos" + (refrescar ? "?refrescar=1" : ""), { headers: CLAVE }).then(r => r.json()).then(d => {
    LISTA = { claude: d.claude || [], gemini: d.gemini || [] };
    aplicarGuardado({ claude_modelo: guardado.claude, claude_esfuerzo: guardado.esfuerzo, gemini_modelo: guardado.gemini }, false);
    if (!panel.hidden) pintarModelos();
  }).catch(() => {}).finally(() => { cargandoModelos = false; $("aj-cargando").hidden = true; });
}
cargarModelos();

// estado inicial (primero las skills, para marcar las /skill del historial)
fetch("/skills", { headers: CLAVE }).then(r => r.json()).then(d => { SKILLS = d.skills || []; }).catch(() => {})
  .then(() => fetch("/estado", { headers: CLAVE })).then(r => r.json()).then(d => {
    const ok = v => v ? '<b class="ok">✔</b>' : '<b class="no">✘</b>';
    $("estado").innerHTML = `Claude ${ok(d.claude)} · Gemini ${ok(d.gemini)} · ${SKILLS.length} skills`;
    aplicarGuardado(d.config);
    CASILLAS.forEach(id => $(id).checked = !!d.config[id]);
    d.historial.forEach(m => burbuja(m.autor, m.texto, m));
    texto.focus();
  });
