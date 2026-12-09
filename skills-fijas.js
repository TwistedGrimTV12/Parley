// Skills fijas: se dejan activadas y se aplican a todos los mensajes hasta que se quitan.
// Las globales están en config.json → skills_fijas; además cada conversación puede fijar las suyas (se suman).
// Se gestionan desde el popover «Skills» de la barra del compositor y desde Ajustes. El servidor las añade
// al prompt de Claude y Gemini (las IAs de solo texto no usan skills).
(function () {
  "use strict";
  const $ = id => document.getElementById(id);
  const t = (s, v) => (window.t ? window.t(s, v) : s);
  const MAXIMO = 8;   // igual que MAX_SKILLS_FIJAS en servidor.py
  let fijas = [];
  let propias = [];   // fijas solo en la conversación abierta (se suman a las globales)
  let carpetas = {};
  let filtroCarpeta = "todas";
  let filtroTexto = "";
  let guardando = false;
  let pendientes = [];

  const listaSkills = () => (typeof SKILLS !== "undefined" && Array.isArray(SKILLS) ? SKILLS : []);
  const hayConv = () => typeof CONV !== "undefined" && Boolean(CONV);

  function activasUnicas() {
    return [...fijas, ...propias.filter(n => !fijas.includes(n))];
  }

  function carpetaDeSkill(nombre) {
    for (const [carpeta, lista] of Object.entries(carpetas || {})) {
      if (Array.isArray(lista) && lista.includes(nombre)) return carpeta;
    }
    return "";
  }

  function etiquetaAjustes(nombre) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "skill-fija";
    b.dataset.nombre = nombre;
    b.title = t("Quitar {nombre}", { nombre });
    b.append(
      document.createTextNode("📌 " + nombre + " "),
      Object.assign(document.createElement("span"), { textContent: "✕" })
    );
    return b;
  }

  function etiquetaPopover(nombre, propia = false) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "skill-fija" + (propia ? " propia" : "");
    if (propia) b.dataset.propia = "1";
    b.dataset.nombre = nombre;
    b.title = t("Quitar {nombre}", { nombre });

    const nom = document.createElement("span");
    nom.className = "sk-chip-nom";
    nom.textContent = nombre;

    const x = document.createElement("span");
    x.className = "sk-chip-x";
    x.setAttribute("aria-hidden", "true");
    x.textContent = "✕";

    if (!propia) {
      const tipo = document.createElement("span");
      tipo.className = "sk-chip-tipo";
      tipo.textContent = "· " + t("Fija");
      b.append(nom, tipo, x);
    } else {
      b.append(nom, x);
    }
    return b;
  }

  function dibujarCarpetasTabs() {
    const cont = $("skills-carpetas-tabs");
    if (!cont) return;
    const nombres = Object.keys(carpetas || {});
    if (!nombres.length) {
      filtroCarpeta = "todas";
      cont.textContent = "";
      cont.hidden = true;
      return;
    }
    if (filtroCarpeta !== "todas" && !nombres.includes(filtroCarpeta)) {
      filtroCarpeta = "todas";
    }
    cont.hidden = false;
    cont.textContent = "";

    const crearTab = (clave, texto) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "sk-carpeta-btn";
      btn.dataset.carpeta = clave;
      btn.setAttribute("aria-pressed", String(filtroCarpeta === clave));
      btn.textContent = texto;
      btn.onclick = () => {
        if (filtroCarpeta === clave) return;
        filtroCarpeta = clave;
        dibujarCarpetasTabs();
        dibujarListaPopover();
      };
      return btn;
    };

    cont.append(crearTab("todas", t("Todas")));
    for (const c of nombres) cont.append(crearTab(c, c));
  }

  function crearIconoCheck() {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("aria-hidden", "true");
    svg.setAttribute("class", "sk-check");
    const poly = document.createElementNS("http://www.w3.org/2000/svg", "polyline");
    poly.setAttribute("points", "20 6 9 17 4 12");
    svg.append(poly);
    return svg;
  }

  function alternarSkill(nombre) {
    if (guardando) {
      pendientes.push(nombre);
      return;
    }
    const esFija = fijas.includes(nombre);
    const esPropia = propias.includes(nombre);
    if (esPropia) {
      guardarPropias(propias.filter(n => n !== nombre));
    } else if (esFija) {
      guardar(fijas.filter(n => n !== nombre));
    } else if (hayConv()) {
      if (propias.length >= MAXIMO) {
        pendientes = [];   // el resto de clics encolados ya no tiene sentido
        error(t("Máximo {max} skills fijadas en este chat.", { max: MAXIMO }));
        return;
      }
      guardarPropias([...propias, nombre]);
    } else {
      if (fijas.length >= MAXIMO) {
        pendientes = [];
        error(t("Máximo {max} skills fijas globales.", { max: MAXIMO }));
        return;
      }
      guardar([...fijas, nombre]);
    }
  }

  function dibujarListaPopover() {
    const cont = $("skills-lista");
    if (!cont) return;
    cont.textContent = "";
    const todas = listaSkills();
    if (!todas.length) {
      const vacio = document.createElement("p");
      vacio.className = "sk-vacio";
      vacio.textContent = t("No hay skills disponibles.");
      cont.append(vacio);
      return;
    }

    const q = filtroTexto.trim().toLowerCase();
    const ordenadas = [...todas].sort((a, b) => {
      const pa = fijas.includes(a.nombre) ? 2 : (propias.includes(a.nombre) ? 1 : 0);
      const pb = fijas.includes(b.nombre) ? 2 : (propias.includes(b.nombre) ? 1 : 0);
      return pb - pa;
    });

    const filtradas = ordenadas.filter(s => {
      const carp = carpetaDeSkill(s.nombre);
      if (filtroCarpeta !== "todas" && carp !== filtroCarpeta) return false;
      if (!q) return true;
      return s.nombre.toLowerCase().includes(q)
        || (s.descripcion || "").toLowerCase().includes(q)
        || carp.toLowerCase().includes(q);
    });

    if (!filtradas.length) {
      const vacio = document.createElement("p");
      vacio.className = "sk-vacio";
      vacio.textContent = t("Ninguna skill coincide con el filtro.");
      cont.append(vacio);
      return;
    }

    for (const s of filtradas) {
      const esFija = fijas.includes(s.nombre);
      const esPropia = !esFija && propias.includes(s.nombre);
      const activa = esFija || esPropia;

      const fila = document.createElement("button");
      fila.type = "button";
      fila.className = "skill-fila";
      fila.dataset.nombre = s.nombre;
      fila.setAttribute("aria-pressed", String(activa));

      const ind = document.createElement("span");
      ind.className = "sk-ind";
      ind.setAttribute("aria-hidden", "true");

      const info = document.createElement("span");
      info.className = "sk-info";

      const nomFila = document.createElement("span");
      nomFila.className = "sk-nom-fila";

      const nom = document.createElement("span");
      nom.className = "sk-nom";
      nom.textContent = s.nombre;
      nomFila.append(nom);

      if (esFija || esPropia) {
        const badge = document.createElement("span");
        badge.className = "sk-badge";
        badge.textContent = esFija ? t("Fija global") : t("Este chat");
        nomFila.append(badge);
      }

      const desc = document.createElement("span");
      desc.className = "sk-desc";
      desc.textContent = s.descripcion || "";

      info.append(nomFila, desc);
      fila.append(ind, info, crearIconoCheck());
      fila.onclick = () => alternarSkill(s.nombre);
      cont.append(fila);
    }
  }

  function dibujar() {
    const ajLista = $("skills-fijas-lista");
    if (ajLista) {
      ajLista.textContent = "";
      fijas.forEach(n => ajLista.append(etiquetaAjustes(n)));
    }

    const barra = $("skills-fijas-barra");
    if (barra) {
      barra.textContent = "";
      fijas.forEach(n => barra.append(etiquetaPopover(n, false)));
      propias.filter(n => !fijas.includes(n)).forEach(n => barra.append(etiquetaPopover(n, true)));
      barra.hidden = !barra.children.length;
    }

    const total = activasUnicas().length;
    const pastillaTxt = $("skills-pastilla-txt");
    if (pastillaTxt) {
      pastillaTxt.textContent = total > 0 ? `${t("Skills")} (${total})` : t("Skills");
    }
    const conteo = $("skills-conteo");
    if (conteo) conteo.textContent = `${hayConv() ? propias.length : fijas.length} de ${MAXIMO}`;

    const sub = $("skills-pop-sub");
    if (sub) {
      sub.textContent = hayConv()
        ? t("Se aplican a cada mensaje de esta conversación")
        : t("Sin chat abierto · las que marques se fijan globalmente");
    }

    dibujarCarpetasTabs();
    dibujarListaPopover();

    const campo = $("skills-conv-nueva");
    if (campo) { campo.hidden = !hayConv(); campo.disabled = propias.length >= MAXIMO; }

    const lista = listaSkills();
    const opciones = $("skills-fijas-opciones");
    if (opciones) {
      opciones.textContent = "";
      for (const s of lista) {
        if (fijas.includes(s.nombre)) continue;
        const o = document.createElement("option");
        o.value = s.nombre;
        o.label = (s.descripcion || "").slice(0, 90);
        opciones.append(o);
      }
    }
    const entrada = $("skills-fijas-nueva");
    if (entrada) entrada.disabled = fijas.length >= MAXIMO;
    if (pop && !pop.hidden) colocarPopover();
  }

  function error(texto) {
    for (const id of ["skills-fijas-error", "skills-pop-error"]) {
      const p = $(id);
      if (!p) continue;
      p.textContent = texto || "";
      p.hidden = !texto;
    }
  }

  function siguientePendiente() {
    const n = pendientes.shift();
    if (n !== undefined) alternarSkill(n);
  }

  async function guardar(nueva) {
    if (guardando) return;
    guardando = true;
    error("");
    try {
      const c = await post("/config", { skills_fijas: nueva });
      fijas = Array.isArray(c.skills_fijas) ? c.skills_fijas : nueva;
    } catch (e) {
      pendientes = [];   // que un reintento automático no borre el error
      error(t("No se pudo guardar: {motivo}", { motivo: e.message }));
    } finally {
      guardando = false;
      dibujar();
      siguientePendiente();
    }
  }

  async function guardarPropias(nueva) {
    if (guardando || !hayConv()) return;
    guardando = true;
    error("");
    const conv = CONV, nav = navegacion;   // navegacion distingue también A → B → A
    const vigente = () => navegacion === nav;
    try {
      const r = await post("/skills-conversacion", { conv, skills: nueva });
      if (vigente()) propias = Array.isArray(r.skills) ? r.skills : nueva;
    } catch (e) {
      if (vigente()) {   // si ya estás en otro chat, ni el error ni la cola son de este guardado
        pendientes = [];
        error(t("No se pudo guardar: {motivo}", { motivo: e.message }));
      }
    } finally {
      guardando = false;
      dibujar();
      siguientePendiente();
    }
  }

  const btn = $("skills-pastilla");
  const pop = $("skills-popover");
  const buscar = $("skills-buscar");
  const btnCarpetas = $("skills-ir-carpetas");

  function colocarPopover() {
    if (!pop || pop.hidden || !btn) return;
    const r = btn.getBoundingClientRect();
    const ancho = Math.min(412, window.innerWidth - 24);
    pop.style.width = ancho + "px";
    pop.style.left = Math.max(12, Math.min(r.right - ancho, window.innerWidth - ancho - 12)) + "px";
    pop.style.bottom = Math.max(12, window.innerHeight - r.top + 8) + "px";
    pop.style.maxHeight = Math.max(240, r.top - 20) + "px";
  }

  function abrirPopover(abrir, devolverFoco = false) {
    if (!pop || !btn) return;
    const next = abrir ?? pop.hidden;
    if (next === !pop.hidden) return;
    pop.hidden = !next;
    btn.setAttribute("aria-expanded", String(next));
    if (next) {
      error("");
      dibujar();
      colocarPopover();
      if (buscar) buscar.focus({ preventScroll: true });
    } else if (devolverFoco) {
      btn.focus();
    }
  }

  if (btn && pop) {
    btn.addEventListener("click", () => abrirPopover());
    window.addEventListener("resize", () => { if (!pop.hidden) colocarPopover(); });
    document.addEventListener("mousedown", e => {
      if (!pop.hidden && !pop.contains(e.target) && !btn.contains(e.target)) {
        abrirPopover(false, false);
      }
    });
    document.addEventListener("keydown", e => {
      if (e.key === "Escape" && !pop.hidden) {
        e.stopPropagation();
        abrirPopover(false, true);
      }
    }, true);
  }

  if (buscar) {
    buscar.addEventListener("input", () => {
      filtroTexto = buscar.value || "";
      dibujarListaPopover();
    });
  }

  if (btnCarpetas) {
    btnCarpetas.addEventListener("click", () => {
      abrirPopover(false, false);
      const panelAj = $("panel-ajustes");
      if (panelAj && panelAj.hidden) $("ajustes")?.click();
      document.querySelector(".aj-skills-carpetas")?.scrollIntoView({ block: "start" });
    });
  }

  document.addEventListener("click", e => {
    const b = e.target.closest && e.target.closest(".skill-fija");
    if (!b) return;
    if (b.dataset.propia) guardarPropias(propias.filter(n => n !== b.dataset.nombre));
    else guardar(fijas.filter(n => n !== b.dataset.nombre));
  });

  const entrada = $("skills-fijas-nueva");
  if (entrada) {
    entrada.addEventListener("change", () => {
      const pedida = entrada.value.trim().replace(/^\//, "").toLowerCase();
      if (!pedida) return;
      const encontrada = listaSkills().find(s => s.nombre.toLowerCase() === pedida);
      if (!encontrada) { error(t("Esa skill no existe.")); return; }
      entrada.value = "";
      if (!fijas.includes(encontrada.nombre)) guardar([...fijas, encontrada.nombre]);
    });
  }

  const campoConv = $("skills-conv-nueva");
  if (campoConv) {
    campoConv.addEventListener("change", () => {
      const pedida = campoConv.value.trim().replace(/^\//, "").toLowerCase();
      if (!pedida) return;
      const encontrada = listaSkills().find(s => s.nombre.toLowerCase() === pedida);
      campoConv.value = "";
      if (!encontrada) { error(t("Esa skill no existe.")); return; }
      if (!propias.includes(encontrada.nombre) && !fijas.includes(encontrada.nombre)) guardarPropias([...propias, encontrada.nombre]);
    });
  }

  document.addEventListener("parley:conv", e => {
    propias = (e.detail && e.detail.skills) || [];
    pendientes = [];
    dibujar();
  });

  document.addEventListener("parley:config", e => {
    let cambio = false;
    if (e.detail && Array.isArray(e.detail.skills_fijas)) {
      fijas = e.detail.skills_fijas;
      cambio = true;
    }
    if (e.detail && "skills_carpetas" in e.detail) {
      const mapa = e.detail.skills_carpetas;
      carpetas = (mapa && typeof mapa === "object" && !Array.isArray(mapa)) ? mapa : {};
      cambio = true;
    }
    if (cambio) dibujar();
  });

  document.addEventListener("parley:skills-carpetas", e => {
    const mapa = e.detail;
    carpetas = (mapa && typeof mapa === "object" && !Array.isArray(mapa)) ? mapa : {};
    dibujar();
  });

  document.addEventListener("parley:skills", () => dibujar());

  dibujar();
})();
