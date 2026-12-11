// Modo Estudiante: elegir una carpeta y una IA, armar la ruta de estudio y leer sus lecciones con citas.
// Contrato del servidor: GET /estudio, GET /estudio/ruta?id=…, POST /estudio/crear (flujo NDJSON), POST /parar.
// Usa globales de app.js: CLAVE, get, post, renovarClave, mostrarToast, registroIAs, NOMBRES_IA.
(function () {
  const raiz = document.getElementById("estudio");
  const abrirBtn = document.getElementById("bl-estudio");
  if (!raiz || !abrirBtn) return;
  const t = (es, vars) => (window.t ? window.t(es, vars) : es);
  const cuerpo = raiz.querySelector("#estudio-cuerpo");
  const titulo = raiz.querySelector("#estudio-titulo");
  const volver = raiz.querySelector("#estudio-volver");

  let rutas = [], carpetas = [], vista = "lista", rutaAbierta = null, creando = null;
  const eleccion = { carpeta: "", ia: "" };   // sobrevive a los redibujados del formulario

  function el(tag, props = {}, ...hijos) {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(props)) {
      if (k === "class") e.className = v;
      else if (k in e && typeof v !== "string") e[k] = v;
      else e.setAttribute(k, v);
    }
    e.append(...hijos.filter(h => h != null && h !== false));
    return e;
  }
  const nombreIa = id => (typeof NOMBRES_IA !== "undefined" && NOMBRES_IA[id]) || id;
  const fecha = s => new Date((s || 0) * 1000).toLocaleString();

  // «Leídos 60 de 548 archivos; 39 recortados»: lo que la IA vio de la carpeta (las rutas viejas no lo traen).
  function textoCobertura(c) {
    if (!c) return t("Cobertura desconocida (ruta creada antes del aviso).");
    const partes = [t("Leídos {leidos} de {total} archivos", { leidos: c.archivos_leidos, total: c.archivos_encontrados })];
    if (c.archivos_recortados) partes.push(t("{n} recortados", { n: c.archivos_recortados }));
    return partes.join("; ");
  }
  function avisoCobertura(c) {
    const incompleta = c && (c.archivos_leidos < c.archivos_encontrados || c.archivos_recortados > 0);
    return el("p", { class: "est-cobertura" + (incompleta ? " est-cobertura-parcial" : ""), role: "note" },
      (incompleta ? "⚠ " : "") + textoCobertura(c),
      incompleta ? " " + t("El temario solo se apoya en lo que la IA vio.") : "");
  }

  function abrir(visible) {
    raiz.hidden = !visible;
    abrirBtn.setAttribute("aria-expanded", String(visible));
    if (visible) { irLista(); raiz.focus(); }
    else if (abrirBtn.isConnected) abrirBtn.focus();
  }

  async function cargarLista() {
    try { rutas = (await get("/estudio")).rutas || []; }
    catch (e) { rutas = []; mostrarToast(e.message, "error", 6000); }
  }
  async function cargarCarpetas() {
    try {
      const d = await get("/documentos/arbol?profundidad=1&max_nodos=500");
      carpetas = (d.nodos || []).filter(n => n.tipo === "carpeta" && !n.nombre.startsWith(".")).map(n => n.ruta);
    } catch { carpetas = []; }
  }

  async function irLista() {
    vista = "lista"; rutaAbierta = null;
    pintar();
    await Promise.all([cargarLista(), cargarCarpetas()]);
    if (vista === "lista") pintar();
  }
  async function abrirRuta(id) {
    try {
      rutaAbierta = await get("/estudio/ruta?" + new URLSearchParams({ id }));
      vista = "ruta";
      pintar();
    } catch (e) { mostrarToast(e.message, "error", 6000); }
  }

  function pintar() {
    cuerpo.replaceChildren();
    volver.hidden = vista === "lista";
    if (vista === "ruta" && rutaAbierta) { titulo.textContent = rutaAbierta.carpeta; pintarRuta(); return; }
    titulo.textContent = t("Modo Estudiante");
    cuerpo.append(formulario(), listaRutas());
  }

  function formulario() {
    const ias = (registroIAs || []).filter(ia => ia.activa !== false && ia.disponible !== false);
    const selCarpeta = el("select", { id: "est-carpeta", name: "carpeta", required: true, disabled: !!creando });
    selCarpeta.append(el("option", { value: "" }, carpetas.length ? t("Elige una carpeta…") : t("No encuentro carpetas")),
      ...carpetas.map(c => el("option", { value: c }, c)));
    const selIa = el("select", { id: "est-ia", name: "ia", disabled: !!creando },
      ...ias.map(ia => el("option", { value: ia.id }, ia.nombre)));
    if (carpetas.includes(eleccion.carpeta)) selCarpeta.value = eleccion.carpeta;
    if (ias.some(ia => ia.id === eleccion.ia)) selIa.value = eleccion.ia;
    selCarpeta.onchange = () => { eleccion.carpeta = selCarpeta.value; };
    selIa.onchange = () => { eleccion.ia = selIa.value; };
    const estado = el("p", { class: "est-estado", role: "status", "aria-live": "polite" });
    const crear = el("button", { type: "submit", class: "est-crear", disabled: !!creando || !ias.length },
      creando ? t("Preparando…") : t("Crear ruta de estudio"));
    // ⏹ solo sirve cuando el servidor ya mandó el id de la conversación (antes lee la carpeta).
    const parar = el("button", { type: "button", class: "est-parar", hidden: !creando, "aria-label": t("Parar"),
      disabled: !creando || !creando.conv || creando.parando }, "⏹ " + t("Parar"));
    parar.onclick = pararCreacion;
    const f = el("form", { class: "est-form" },
      el("label", {}, t("Carpeta"), selCarpeta),
      el("label", {}, t("IA que arma el temario"), selIa),
      el("p", { class: "est-ayuda" }, t("La IA lee los archivos de la carpeta (solo lectura) y gasta cupo de su plan. Las citas las copia Parley, no la IA.")),
      el("div", { class: "est-acciones" }, crear, parar), estado);
    if (creando) estado.textContent = creando.texto;
    f.onsubmit = ev => { ev.preventDefault(); if (selCarpeta.value) crearRuta(selCarpeta.value, selIa.value, estado); };
    return f;
  }

  function listaRutas() {
    const sec = el("section", { class: "est-rutas", "aria-label": t("Rutas guardadas") }, el("h3", {}, t("Rutas guardadas")));
    if (!rutas.length) { sec.append(el("p", { class: "est-vacio" }, t("Aún no hay rutas. Crea la primera arriba."))); return sec; }
    const ul = el("ul", { class: "est-lista" });
    for (const r of rutas) {
      const b = el("button", { type: "button", class: "est-ruta" },
        el("strong", {}, r.carpeta),
        el("span", { class: "est-meta" }, `${nombreIa(r.ia)} · ${r.lecciones} ${t("lecciones")} · ${fecha(r.creada)}`),
        el("span", { class: "est-meta" }, textoCobertura(r.cobertura)));
      b.onclick = () => abrirRuta(r.id);
      ul.append(el("li", {}, b));
    }
    sec.append(ul);
    return sec;
  }

  function pintarRuta() {
    const r = rutaAbierta;
    cuerpo.append(
      el("p", { class: "est-meta" }, `${nombreIa(r.ia)} · ${fecha(r.creada)}`),
      avisoCobertura(r.cobertura));
    for (const l of r.lecciones) {
      const citas = el("div", { class: "est-citas" });
      for (const c of l.citas || []) {
        citas.append(el("figure", { class: "est-cita" },
          el("figcaption", {}, `${c.archivo} · ${t("líneas")} ${c.desde}-${c.hasta}`),
          el("pre", {}, c.texto)));
      }
      cuerpo.append(el("article", { class: "est-leccion" },
        el("h3", {}, `${l.n}. ${l.titulo}`), el("p", {}, l.resumen), citas));
    }
  }

  // ---- crear: flujo NDJSON (estudio → eventos del turno → ruta | error) --------------------------------
  async function crearRuta(carpeta, ia, estado) {
    if (creando) return;
    eleccion.carpeta = carpeta; eleccion.ia = ia;
    const ctrl = new AbortController();
    creando = { ctrl, conv: null, parando: false, texto: t("Leyendo la carpeta…") };
    pintar();
    const pedir = () => fetch("/estudio/crear", {
      method: "POST", headers: { "Content-Type": "application/json", ...CLAVE },
      body: JSON.stringify({ carpeta, ia }), signal: ctrl.signal,
    });
    let nueva = null, fallo = null;
    try {
      let r = await pedir();
      if (r.status === 403 && await renovarClave()) r = await pedir();
      if (!r.ok) {
        const d = await r.json().catch(() => ({}));
        throw new Error(d.error || `El servidor respondió ${r.status}`);
      }
      const lector = r.body.getReader(), dec = new TextDecoder();
      let resto = "";
      const evento = l => {
        let ev; try { ev = JSON.parse(l); } catch { return; }
        if (ev.t === "estudio") {
          creando.conv = ev.conv;
          creando.texto = t("La IA está armando el temario ({cobertura})…", { cobertura: textoCobertura(ev.cobertura) });
          const e = cuerpo.querySelector(".est-estado");
          if (e) e.textContent = creando.texto;
          const p = cuerpo.querySelector(".est-parar");
          if (p) p.disabled = creando.parando;
        } else if (ev.t === "ruta") nueva = ev.ruta;
        else if (ev.t === "error") fallo = ev.v;
      };
      while (true) {
        const { value, done } = await lector.read();
        if (done) break;
        resto += dec.decode(value, { stream: true });
        const lineas = resto.split("\n"); resto = lineas.pop();
        lineas.filter(l => l.trim()).forEach(evento);
      }
      if (resto.trim()) evento(resto);
    } catch (e) {
      if (e.name !== "AbortError") fallo = e.message;
    }
    const pedidoParar = creando.parando;
    creando = null;
    if (fallo) mostrarToast(fallo, pedidoParar ? "aviso" : "error", pedidoParar ? 4500 : 8000);   // parar no es un fallo
    await cargarLista();
    if (nueva) { rutaAbierta = nueva; vista = "ruta"; }
    if (!raiz.hidden) pintar();
  }

  async function pararCreacion() {
    if (!creando || !creando.conv || creando.parando) return;
    const actual = creando;
    actual.parando = true;
    const p = cuerpo.querySelector(".est-parar");
    if (p) p.disabled = true;
    try { await post("/parar", { conv: actual.conv }); }
    catch (e) {
      actual.parando = false;
      if (p && creando === actual) p.disabled = false;
      mostrarToast(t("No se pudo parar: {error}", { error: e.message }), "error", 6000);
    }
  }

  abrirBtn.addEventListener("click", () => abrir(raiz.hidden));
  volver.addEventListener("click", irLista);
  raiz.querySelector("#estudio-cerrar").addEventListener("click", () => abrir(false));
  raiz.addEventListener("keydown", e => { if (e.key === "Escape") { e.stopPropagation(); abrir(false); } });
})();
