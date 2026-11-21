const $ = id => document.getElementById(id);
// Clave de esta sesión: el servidor la pone en la página y rechaza cualquier petición sin ella.
// Así otra web abierta en el navegador no puede mandar mensajes ni cambiar los permisos.
const CLAVE = { "X-Chat-Token": document.querySelector('meta[name="chat-token"]').content };
const chat = $("chat"), texto = $("texto");
// Conversación de ESTA ventana (null = nueva: se crea con el primer mensaje). Cada ventana tiene la suya
// y la manda en cada petición; se recuerda en sessionStorage (por ventana) para que recargar no la pierda.
let CONV = null;
function fijarConv(id) {
  CONV = id || null;
  try { CONV ? sessionStorage.setItem("conv", CONV) : sessionStorage.removeItem("conv"); } catch {}
}
let parando = false;   // se pulsó ⏹: no sigue la siguiente IA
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
// Enlace a un adjunto que no es imagen: se descarga (el servidor nunca lo abre como página).
function enlaceArchivo(n) {
  const a = document.createElement("a"); a.className = "archivo";
  a.href = "/adjuntos/" + encodeURIComponent(n); a.download = nombreVisible(n); a.title = "Descargar";
  const i = document.createElement("span"); i.className = "archivo-icono"; i.textContent = iconoArchivo(n);
  const t = document.createElement("span"); t.className = "archivo-nombre"; t.textContent = nombreVisible(n);
  a.append(i, t);
  return a;
}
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

function burbuja(autor, contenido = "", { modelo = "", chips = [], imagenes = [], archivos = [] } = {}) {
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
  const poner = t => {
    raw = t; marcarPregunta(div, t);
    if (!esIA) return c.textContent = t;
    c.innerHTML = markdown(sinOpciones(t));
    ponerEncuesta(div, t);
  };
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
  (archivos || []).forEach(n => im.append(enlaceArchivo(n)));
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

// ---------- encuestas: las IAs ponen cada opción en una línea "🔘 ..." y aquí salen como botones ----------
const RE_OPCION = /^[ \t]*(?:[-*+]|\d+[.)])?[ \t]*🔘[ \t]*(.+?)[ \t]*$/gmu;
function opcionesDe(t) { return [...t.matchAll(RE_OPCION)].map(m => m[1].replace(/\*\*/g, "").trim()).filter(Boolean).slice(0, 8); }
function sinOpciones(t) { return opcionesDe(t).length ? t.replace(RE_OPCION, "").replace(/\n{3,}/g, "\n\n").trimEnd() : t; }
function ponerEncuesta(div, t) {
  div.querySelector(".encuesta")?.remove();
  const ops = opcionesDe(t);
  if (!ops.length) return;
  const e = document.createElement("div"); e.className = "encuesta";
  ops.forEach(o => {
    const b = document.createElement("button"); b.className = "opcion"; b.textContent = o;
    b.onclick = () => elegirOpcion(e, b, o);
    e.append(b);
  });
  const otra = document.createElement("button"); otra.className = "opcion otra"; otra.textContent = "✏️ Otra respuesta";
  otra.onclick = () => { texto.focus(); texto.placeholder = "Escribe tu respuesta…"; };
  e.append(otra);
  div.append(e);
}
async function elegirOpcion(e, b, o) {
  if ($("enviar").disabled || e.classList.contains("cerrada")) return;
  e.classList.add("cerrada"); b.classList.add("elegida");
  texto.value = o; await enviar();
}
// Solo se puede votar en la última pregunta; en las viejas se marca lo que respondiste.
function actualizarEncuestas() {
  const msgs = [...chat.querySelectorAll(".msg")];
  msgs.forEach((m, i) => {
    const e = m.querySelector(".encuesta");
    if (!e) return;
    const siguiente = msgs.slice(i + 1).find(x => x.classList.contains("Tú"));
    const ultima = !msgs.slice(i + 1).some(x => !x.classList.contains("Sistema"));
    e.classList.toggle("cerrada", !ultima);
    if (siguiente) {
      const resp = siguiente.querySelector(".contenido").textContent.trim();
      e.querySelectorAll(".opcion").forEach(b => b.classList.toggle("elegida", b.textContent === resp));
    }
  });
}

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
  if (!r.ok) throw Object.assign(new Error(d.error || `El servidor respondió ${r.status}`), { status: r.status });
  return d;
}

// Pide una respuesta y la muestra en vivo. Devuelve el texto final.
async function turno(ia) {
  const b = burbuja(ia === "claude" ? "Claude" : "Gemini");
  b.div.classList.add("escribiendo");
  let final = "";
  try {
    const r = await fetch("/responder", { method: "POST", headers: { "Content-Type": "application/json", ...CLAVE }, body: JSON.stringify({ ia, conv: CONV }) });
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
        else if (ev.t === "uso") pintarUso(ev.ia, ev.uso);
        else if (ev.t === "chip") chip(b.chips, ev.tipo, ev.v);
        else if (ev.t === "fin") {
          final = ev.texto; b.poner(final); b.ponerImagenes(ev.imagenes); if (ev.modelo) ponerEtiqueta(b.modelo, ev.modelo, ev.real);
          if (ev.detenido) b.div.classList.add("detenido");
        }
        if (abajo) bajar(true);
      }
    }
  } catch (e) {
    b.poner("⚠️ Se cortó la conexión con el servidor. ¿Sigue en marcha? Ábrelo otra vez con «SupremacyChat» en el menú de aplicaciones.");
  }
  b.div.classList.remove("escribiendo");
  actualizarEncuestas();
  return final;
}

// Hace hablar a una lista de IAs en orden. Si una pregunta con ❓, las demás esperan.
async function turnos(lista) {
  parando = false;
  for (const ia of lista) {
    if (parando) break;
    const t = await turno(ia);
    if (parando || t.trim().startsWith("❓")) break;
  }
  parando = false;
}

// ⏹ Parar: corta a la IA que está escribiendo y no deja que hable la siguiente.
async function parar() {
  parando = true;
  $("parar").disabled = true;
  try { await post("/parar", { conv: CONV }); } catch (e) { burbuja("Sistema", "⚠️ No se pudo parar: " + e.message); }
  $("parar").disabled = false;
  if (!$("enviar").disabled) $("parar").hidden = true;   // venía de una respuesta de antes de recargar
}

// ---------- acciones ----------
const botones = ["enviar", "debatir", "reiniciar", "adjuntar", "historial-btn"].map($);
function bloquear(si) { botones.forEach(b => b.disabled = si); $("parar").hidden = !si; $("enviar").hidden = si; }
function quienes() { const v = $("quien").value; return v === "ambos" ? ["claude", "gemini"] : [v]; }

function ajustarAltura() { texto.style.height = "auto"; texto.style.height = Math.min(texto.scrollHeight, 220) + "px"; }

async function enviar() {
  const msg = texto.value.trim();
  if (!msg && !pendientes.length) return;
  if ($("enviar").disabled) return;
  const imagenes = pendientes.filter(p => p.imagen).map(p => p.nombre);
  const archivos = pendientes.filter(p => !p.imagen).map(p => p.nombre);
  pendientes = []; $("previas").innerHTML = "";
  texto.value = ""; ajustarAltura(); cerrarPaleta(); bloquear(true);
  burbuja("Tú", msg, { imagenes, archivos });
  try {
    fijarConv((await post("/mensaje", { texto: msg, imagenes, archivos, conv: CONV })).conv);
    await turnos(quienes());
  } catch (e) {
    if (e.status === 404) fijarConv(null);   // se borró desde otra ventana: el próximo mensaje empieza una nueva
    burbuja("Sistema", "⚠️ No se pudo enviar: " + e.message);
  }
  bloquear(false); texto.focus();
}

// Sube un archivo tal cual al servidor. Devuelve {nombre, imagen, tamano}.
async function subirUno(f) {
  const r = await fetch("/subir?nombre=" + encodeURIComponent(f.name || "captura.png"),
    { method: "POST", headers: { "Content-Type": "application/octet-stream", ...CLAVE }, body: f });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.error || `El servidor respondió ${r.status}`);
  return d;
}

// Sube cualquier tipo de archivo tal cual (sin base64). Las imágenes se ven en el chat; el resto, como enlace.
async function subir(archivos) {
  // Copia: el FileList del <input> es «vivo» y se vacía al limpiar el input mientras aún se sube el primero.
  for (const f of [...archivos]) {
    if (f.size > MAX_ADJUNTO) { alert(`«${f.name}» pesa más de ${fmtBytes(MAX_ADJUNTO)}.`); continue; }
    const caja = document.createElement("div"); caja.className = "previa subiendo"; caja.title = "Subiendo…";
    const etiqueta = document.createElement("span"); etiqueta.className = "archivo";
    etiqueta.innerHTML = '<span class="archivo-icono">⏳</span><span class="archivo-nombre"></span>';
    etiqueta.querySelector(".archivo-nombre").textContent = f.name || "archivo";
    caja.append(etiqueta); $("previas").append(caja);
    let d;
    try { d = await subirUno(f); }
    catch (e) { caja.remove(); alert(`No se pudo adjuntar «${f.name}»: ${e.message}`); continue; }
    const adjunto = { nombre: d.nombre, imagen: d.imagen };
    pendientes.push(adjunto);
    caja.classList.remove("subiendo"); caja.innerHTML = ""; caja.title = "Clic para quitar";
    if (d.imagen) {
      const i = document.createElement("img"); i.src = "/adjuntos/" + encodeURIComponent(d.nombre); caja.append(i);
    } else {
      etiqueta.querySelector(".archivo-icono").textContent = iconoArchivo(d.nombre);
      const peso = document.createElement("span"); peso.className = "archivo-peso"; peso.textContent = fmtBytes(d.tamano);
      const x = document.createElement("span"); x.className = "archivo-quitar"; x.textContent = "✕";
      etiqueta.append(peso, x); caja.append(etiqueta);
    }
    caja.onclick = () => { pendientes = pendientes.filter(p => p !== adjunto); caja.remove(); };
  }
}

// ---------- menú "/" (skills y acciones, como en Claude) ----------
const paleta = $("paleta");
const elegirQuien = v => () => { $("quien").value = v; };
const ACCIONES = [
  { icono: "📎", nombre: "Adjuntar archivo", desc: "Imágenes, PDF, ZIP, código… (hasta 200 MB cada uno)", hacer: () => $("archivo").click() },
  { icono: "🔁", nombre: "Que conversen entre ellos", desc: "Cada IA opina sobre lo que dijo la otra", hacer: () => $("debatir").click() },
  { icono: "✳️", nombre: "Responde solo Claude", desc: "", hacer: elegirQuien("claude") },
  { icono: "✦", nombre: "Responde solo Gemini", desc: "", hacer: elegirQuien("gemini") },
  { icono: "👥", nombre: "Responden los dos", desc: "", hacer: elegirQuien("ambos") },
  { icono: "⚙️", nombre: "Ajustes", desc: "Modelos y permisos", hacer: () => $("ajustes").click() },
  { icono: "🕘", nombre: "Reanudar conversación (resume)", desc: "Elige una conversación anterior y sigue donde la dejaste", hacer: () => abrirHistorial() },
  { icono: "🧹", nombre: "Nueva conversación", desc: "Empieza de cero; la actual queda en el historial", hacer: () => $("reiniciar").click() },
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
$("parar").onclick = parar;
$("debatir").onclick = async () => { bloquear(true); await turnos(["claude", "gemini"]); bloquear(false); };
// Nueva conversación: solo en esta ventana. La anterior queda guardada (🕘 Historial) y se crea la nueva
// con el primer mensaje. Las otras ventanas siguen con la suya.
$("reiniciar").onclick = () => { fijarConv(null); chat.innerHTML = ""; texto.focus(); };

// ---------- historial de conversaciones (/resume) ----------
const panelHist = $("panel-historial");
let CONVERSACIONES = [];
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
function pintarHistorial() {
  const q = $("hist-buscar").value.trim().toLowerCase(), lista = $("hist-lista");
  const vistas = CONVERSACIONES.filter(c => c.titulo.toLowerCase().includes(q) &&
    (!FILTRO || (FILTRO === SIN ? !c.proyecto : c.proyecto === FILTRO)));
  lista.innerHTML = "";
  if (!vistas.length) {
    lista.innerHTML = `<div class="hist-vacio">${CONVERSACIONES.length ? "Ninguna coincide." : "Aún no hay conversaciones guardadas. Se guardan solas desde tu próximo mensaje."}</div>`;
    return;
  }
  vistas.forEach(c => {
    const actual = c.id === CONV;
    const f = document.createElement("div"); f.className = "hist-fila" + (actual ? " actual" : "");
    f.innerHTML = '<div class="hist-info"><div class="hist-titulo"></div><div class="hist-meta"></div></div>' +
      '<button class="hist-mover" title="Mover a un proyecto">📁</button><button class="hist-borrar" title="Borrar esta conversación">🗑</button>';
    f.querySelector(".hist-titulo").textContent = c.titulo;
    if (c.proyecto && !FILTRO) {
      const etiqueta = document.createElement("span"); etiqueta.className = "hist-etiqueta"; etiqueta.textContent = c.proyecto;
      f.querySelector(".hist-titulo").prepend(etiqueta);
    }
    f.querySelector(".hist-mover").onclick = e => { e.stopPropagation(); elegirProyecto(c, f); };
    f.querySelector(".hist-meta").textContent = `${cuando(c.actualizada)} · ${c.mensajes} mensaje${c.mensajes === 1 ? "" : "s"}` + (actual ? " · en esta ventana" : "") + (c.respondiendo ? " · respondiendo…" : "");
    f.querySelector(".hist-info").onclick = () => reanudar(c);
    f.querySelector(".hist-borrar").onclick = e => { e.stopPropagation(); borrarConversacion(c); };
    lista.append(f);
  });
}
async function abrirHistorial() {
  panelHist.hidden = false; $("hist-buscar").value = "";
  $("hist-lista").innerHTML = '<div class="hist-vacio">Cargando…</div>';
  try {
    CONVERSACIONES = (await (await fetch("/conversaciones", { headers: CLAVE })).json()).conversaciones || [];
    pintarFiltro(); pintarHistorial(); $("hist-buscar").focus();
  } catch (e) { $("hist-lista").innerHTML = '<div class="hist-vacio">No pude leer el historial. ¿Reiniciaste el servidor?</div>'; }
}
const cerrarHistorial = () => { panelHist.hidden = true; texto.focus(); };
// Pinta una conversación guardada en esta ventana (al elegirla en el historial o al recargar).
async function abrirConversacion(id) {
  const d = await post("/reanudar", { id });
  fijarConv(d.conv);
  chat.innerHTML = ""; d.historial.forEach(m => burbuja(m.autor, m.texto, m)); actualizarEncuestas();
  chat.scrollTop = chat.scrollHeight;
  if (d.respondiendo) {   // una IA sigue respondiendo en esta conversación (p. ej. se recargó la página)
    $("parar").hidden = false;
    burbuja("Sistema", "ℹ️ Una IA sigue respondiendo en esta conversación. Su respuesta se guardará aquí; vuelve a abrirla en 🕘 Historial cuando termine, o pulsa ⏹ Parar.");
  }
}
async function reanudar(c) {
  if (c.id === CONV) return cerrarHistorial();
  try { await abrirConversacion(c.id); cerrarHistorial(); }
  catch (e) { alert("No se pudo reanudar: " + e.message); }
}
async function borrarConversacion(c) {
  if (!confirm(`¿Borrar «${c.titulo}»? No se puede deshacer.`)) return;
  try {
    await post("/borrar-conversacion", { id: c.id });
    if (c.id === CONV) { fijarConv(null); chat.innerHTML = ""; }
    CONVERSACIONES = CONVERSACIONES.filter(x => x.id !== c.id); pintarHistorial();
  } catch (e) { alert("No se pudo borrar: " + e.message); }
}
$("historial-btn").onclick = abrirHistorial;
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

// ---- barras de uso (encabezado) ----
// Claude: % de su límite semanal (lo informa Claude Code). Gemini/agy no informa límites: la barra
// muestra los tokens de esta sesión frente a un tope orientativo.
const TOPE_GEMINI = 2000000;
const fmtTok = n => n >= 1e6 ? (n / 1e6).toFixed(1) + " M" : n >= 1e3 ? Math.round(n / 1e3) + " k" : String(n);
function hasta(ts) {
  const m = Math.max(0, Math.round((ts * 1000 - Date.now()) / 60000));
  return m >= 1440 ? Math.round(m / 1440) + " d" : m >= 60 ? Math.floor(m / 60) + " h " + (m % 60) + " min" : m + " min";
}
function pintarUso(ia, u) {
  if (!u) return;
  const caja = $("uso-" + ia), barra = caja.querySelector("i"), txt = caja.querySelector(".uso-t");
  let pct, tip = `${fmtTok(u.tokens)} tokens en ${u.turnos} respuesta(s) (acumulado, se guarda entre reinicios)`;
  if (ia === "claude" && u.coste) tip += ` · coste ≈ $${u.coste.toFixed(2)}`;
  if (ia === "claude" && u.siete_d && u.siete_d.uso != null) {
    pct = u.siete_d.uso * 100;
    txt.textContent = Math.round(pct) + " %";
    tip = `Límite semanal: ${Math.round(pct)} % usado (se renueva en ${hasta(u.siete_d.reinicia)})`
      + (u.cinco_h ? ` · ventana de 5 h: se renueva en ${hasta(u.cinco_h.reinicia)}` : "") + ` · ${tip}`;
  } else {
    const tope = u.tope || TOPE_GEMINI;
    pct = Math.min(100, u.tokens / tope * 100);
    txt.textContent = u.turnos ? fmtTok(u.tokens) : "—";
    if (ia === "gemini") tip += ` · Antigravity no informa su límite: la barra es frente a ${fmtTok(tope)} tokens (se cambia en uso.json)`;
  }
  barra.style.width = Math.max(pct, u.turnos || pct ? 3 : 0) + "%";
  caja.classList.toggle("alto", pct >= 75);
  caja.classList.toggle("lleno", pct >= 90);
  caja.title = tip;
}

// estado inicial (primero las skills, para marcar las /skill del historial)
fetch("/skills", { headers: CLAVE }).then(r => r.json()).then(d => { SKILLS = d.skills || []; }).catch(() => {})
  .then(() => fetch("/estado", { headers: CLAVE })).then(r => r.json()).then(d => {
    const ok = v => v ? '<b class="ok">✔</b>' : '<b class="no">✘</b>';
    $("estado").innerHTML = `Claude ${ok(d.claude)} · Gemini ${ok(d.gemini)} · ${SKILLS.length} skills`;
    aplicarGuardado(d.config);
    if (d.uso) { pintarUso("claude", d.uso.claude); pintarUso("gemini", d.uso.gemini); }
    CASILLAS.forEach(id => $(id).checked = !!d.config[id]);
    // Ventana nueva: chat vacío. Recarga: vuelve la conversación que tenía esta ventana.
    let guardada = null;
    try { guardada = sessionStorage.getItem("conv"); } catch {}
    if (guardada) abrirConversacion(guardada).catch(() => fijarConv(null));
    texto.focus();
  });
