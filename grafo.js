// Vista aparte del grafo de la ronda: pide /ronda/grafo y pinta un nodo por IA, en orden de turno.
// Solo textContent (nada de innerHTML): los textos vienen del servidor y de las IAs.
"use strict";
const CLAVE = { "X-Chat-Token": document.querySelector('meta[name="chat-token"]').content };
const CONV = new URLSearchParams(location.search).get("conv") || "";
const LOGO = { claude: "claude", gemini: "gemini", codex: "codex", deepseek: "openrouter", aistudio: "aistudio" };
const COLOR = { claude: "--claude", gemini: "--gemini", codex: "--codex", deepseek: "--deepseek", aistudio: "--aistudio" };
const SIMBOLO = { ok: "✓", curso: "●", error: "✕", detenido: "■", espera: "○", omitido: "–", sin_turno: "–" };
const ESTADO = {
  ok: "Terminó", curso: "Hablando ahora", error: "Falló", detenido: "Detenido", espera: "Esperando su turno",
  omitido: "Omitido", sin_turno: "No le llegó el turno",
};
const ROL = { planificador: "planifica", constructor: "ejecuta tarea", auditor: "audita", ejecutor: "ejecuta", revisor: "revisa", consejero: "aconseja", sintesis: "resume", integrador: "integra" };
const MODO = { orquestado: "Orquestado", auditado: "Orquestado con auditoría", colmena: "Colmena (tareas a la vez)", delegado: "Delegación", libre: "Libre", revisar: "Ejecutar y revisar", consejo: "Consejo" };
const CIERRE = {
  fin: ["ok", "Ronda completa"], pregunta: ["detenido", "Espera tu respuesta"],
  parada: ["detenido", "Parada por ti"], error: ["error", "La ronda falló"],
};

const $ = (id) => document.getElementById(id);
let ultimo = null, elegido = null, temporizador = null, verDependencias = false;

function el(tag, clase, texto) {
  const e = document.createElement(tag);
  if (clase) e.className = clase;
  if (texto !== undefined) e.textContent = texto;
  return e;
}

function duracion(s) {
  s = Math.max(0, Math.round(s));
  return s < 60 ? `${s} s` : `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

// Nodos propios del dibujo: el pedido del usuario al principio y el cierre de la ronda al final.
function armarNodos(g) {
  const turnos = g.nodos.map((n) => ({ ...n, id: `t${n.n}`, titulo: n.nombre, tipo: "turno" }));
  const [estCierre, txtCierre] = g.activa ? ["espera", "Sigue en marcha"] : (CIERRE[g.motivo] || ["ok", "Ronda terminada"]);
  return [
    { id: "pedido", tipo: "pedido", titulo: "Tú", estado: "ok", nota: "Tu mensaje abre la ronda.", rol: "", segundos: 0 },
    ...turnos,
    { id: "cierre", tipo: "cierre", titulo: "Cierre", estado: estCierre, nota: txtCierre, rol: "", segundos: 0 },
  ];
}

function tipoUnion(a, b) {
  if (b.estado === "curso") return "viva";
  if (a.estado === "ok" && (b.estado === "ok" || b.tipo === "cierre" && b.estado !== "espera")) return "hecha";
  if (a.estado === "error" || a.estado === "detenido") return "rota";
  if (a.estado === "ok" && b.estado === "omitido") return "hecha";
  return "";
}

// Tareas de Colmena que corren a la vez: mismo `grupo` (oleada) que otra.
const hermanas = (n, nodos) => n.grupo ? nodos.filter(x => x.grupo === n.grupo && x.id !== n.id) : [];

function pintarNodo(n, nodos = []) {
  const b = el("button", `nodo ${n.estado}${elegido === n.id ? " sel" : ""}`);
  b.type = "button";
  b.dataset.id = n.id;
  b.setAttribute("aria-label", `${n.titulo}: ${ESTADO[n.estado] || n.estado}`);
  const fila = el("span", "fila");
  if (n.tipo === "turno" && LOGO[n.ia]) {
    const img = el("img");
    img.src = `/iconos/ias/${LOGO[n.ia]}.svg`;
    img.alt = "";
    fila.append(img);
  }
  const tit = el("span", "tit", n.titulo);
  if (n.tipo === "turno" && COLOR[n.ia]) tit.style.color = `var(${COLOR[n.ia]})`;
  fila.append(tit, el("span", "sim", SIMBOLO[n.estado] || "?"));
  const meta = el("span", "meta");
  const aLaVez = hermanas(n, nodos).length ? " · a la vez" : "";
  meta.append(el("span", "rol", n.tipo === "turno" ? (ROL[n.rol] || "participa") + aLaVez : (n.tipo === "pedido" ? "pedido" : "fin")),
    el("span", "", n.tipo === "turno" && n.estado !== "espera" ? duracion(n.segundos) : ""));
  b.append(fila, meta);
  b.addEventListener("click", () => { elegido = n.id; pintar(); });
  return b;
}

function pintarDetalle(nodos) {
  const n = nodos.find((x) => x.id === elegido);
  const lista = $("det-lista");
  lista.replaceChildren();
  $("det-vacio").hidden = !!n;
  $("det-titulo").textContent = n ? n.titulo : "Detalle";
  if (!n) return;
  const filas = [["Estado", ESTADO[n.estado] || n.estado]];
  if (n.tipo === "turno") {
    filas.push(["Papel", ROL[n.rol] || "participa"], ["Turno", `${n.n + 1} de ${nodos.length - 2}`]);
    if (n.estado !== "espera" && n.estado !== "sin_turno" && n.estado !== "omitido") filas.push(["Duración", duracion(n.segundos)]);
    if (n.grupo) {
      const otras = hermanas(n, nodos).map(x => x.titulo);
      filas.push(["Oleada", otras.length ? `${n.grupo}, a la vez con ${otras.join(" y ")}` : `${n.grupo}, sola`]);
    }
    if (n.departamento) filas.push(["Departamento", n.departamento]);
    if (n.tarea) filas.push(["Tarea " + n.n, n.tarea], ["Depende de", n.depende_de.length
      ? n.depende_de.map(i => nodos[i + 1].titulo).join(", ") : "Ninguna tarea anterior"]);
    if (n.modelo) filas.push(["Modelo", n.modelo]);
    if (n.herramientas) filas.push(["Herramientas", String(n.herramientas)]);
    if (n.continuaciones) filas.push(["Continuaciones", `${n.continuaciones} (llegó al límite de tiempo)`]);
  }
  if (n.nota) filas.push(["Nota", n.nota]);
  for (const [k, v] of filas) lista.append(el("dt", "", k), el("dd", "", v));
}

function pintarDependencias(turnos) {
  const lista = $("dependencias");
  lista.replaceChildren();
  const plan = turnos[0];
  const tareas = turnos.filter(n => n.tarea);
  const unir = nums => nums.length > 1 ? nums.slice(0, -1).join(", ") + " y " + nums[nums.length - 1] : nums[0];
  for (const destino of turnos.filter(n => n.tarea || n.rol === "auditor" || n.rol === "integrador")) {
    const auditor = destino.rol === "auditor" || destino.rol === "integrador";
    const previas = auditor ? tareas
      : destino.depende_de.length ? destino.depende_de.map(i => turnos[i]) : [plan];
    const fila = el("li", "dependencia");
    const fuentes = el("div", "fuentes" + (previas.length > 1 ? " varias" : ""));
    for (const previa of previas) {
      const esPlan = !previa.tarea;
      const b = el("button", "boton" + (esPlan ? " origen-plan" : ""),
        esPlan ? `Plan de ${previa.nombre}` : `Tarea ${previa.n} · ${previa.nombre}`);
      b.type = "button";
      b.addEventListener("click", () => { elegido = previa.id; pintar(); });
      fuentes.append(b);
    }
    const conector = el("span", "conector");
    conector.setAttribute("role", "img");
    conector.setAttribute("aria-label", "alimenta a");
    const b = pintarNodo(destino, turnos);
    const texto = auditor && tareas.length ? (destino.rol === "integrador" ? "Integra: " : "Audita: ") + (tareas.length > 1 ? "tareas " : "tarea ") + unir(tareas.map(t => t.n))
      : destino.tarea;
    if (texto) b.append(el("span", "descripcion", texto));
    fila.append(fuentes, conector, b);
    lista.append(fila);
  }
}

function pintar() {
  if (!ultimo) return;
  const nodos = armarNodos(ultimo);
  const flujo = $("flujo");
  flujo.replaceChildren();
  nodos.forEach((n, i) => {
    const li = el("li");
    // Entre dos tareas de la misma oleada no hay dependencia: sin flecha.
    if (i && !(n.grupo && nodos[i - 1].grupo === n.grupo)) li.append(el("span", `union ${tipoUnion(nodos[i - 1], n)}`.trim()));
    li.append(pintarNodo(n, nodos));
    flujo.append(li);
  });
  const conPlan = ultimo.nodos.some(n => n.tarea);
  if (!conPlan) verDependencias = false;
  $("vistas").hidden = !conPlan;
  flujo.hidden = verDependencias;
  $("dependencias").hidden = !verDependencias;
  $("ver-turnos").setAttribute("aria-pressed", String(!verDependencias));
  $("ver-dependencias").setAttribute("aria-pressed", String(verDependencias));
  if (verDependencias) pintarDependencias(nodos.filter(n => n.tipo === "turno"));
  $("modo").textContent = MODO[ultimo.modo] || "";
  const hechos = ultimo.nodos.filter((n) => ["ok", "error", "detenido", "omitido", "sin_turno"].includes(n.estado)).length;
  const total = ultimo.nodos.reduce((s, n) => s + n.segundos, 0);
  $("progreso").textContent = `${hechos} de ${ultimo.nodos.length} · ${duracion(total)}${ultimo.activa ? " · en marcha" : ""}`;
  pintarDetalle(nodos);
}

function aviso(texto) {
  $("aviso").hidden = !texto;
  $("aviso").textContent = texto || "";
}

async function cargar() {
  if (!CONV) { aviso("Falta la conversación. Abre esta vista desde el botón «Grafo» del chat."); return false; }
  try {
    const r = await fetch(`/ronda/grafo?conv=${encodeURIComponent(CONV)}`, { headers: CLAVE, cache: "no-store" });
    if (!r.ok) {
      const d = await r.json().catch(() => ({}));
      aviso(r.status === 404 ? "Esta conversación todavía no tiene ninguna ronda (o el servidor se reinició)."
        : r.status === 403 ? "La sesión caducó. Vuelve a abrir Parley y entra desde el chat."
        : d.error || `El servidor respondió ${r.status}.`);
      return false;
    }
    ultimo = await r.json();
    aviso("");
    pintar();
    return ultimo.activa;
  } catch {
    aviso("No puedo hablar con el servidor de Parley.");
    return false;
  }
}

async function ciclo() {
  clearTimeout(temporizador);
  temporizador = null;
  const seguir = document.hidden ? !!(ultimo && ultimo.activa) : await cargar();
  if (seguir) temporizador = setTimeout(ciclo, 1500);
}

$("ver-turnos").addEventListener("click", () => { verDependencias = false; pintar(); });
$("ver-dependencias").addEventListener("click", () => { verDependencias = true; pintar(); });
$("refrescar").addEventListener("click", ciclo);
document.addEventListener("visibilitychange", () => { if (!document.hidden) ciclo(); });
ciclo();
