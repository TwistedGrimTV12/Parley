// Carpetas de skills: organiza las skills en carpetas virtuales (config.json -> skills_carpetas)
// sin mover archivos del disco. Cada skill pertenece como máximo a una carpeta.
(function () {
  "use strict";
  const $ = id => document.getElementById(id);
  const MAX_CARPETAS = 30;
  const MAX_NOMBRE = 40;
  const t = (s, v) => (window.t ? window.t(s, v) : s);

  let carpetas = {};
  let editando = null;
  let guardando = false;

  const listaSkills = () => (typeof SKILLS !== "undefined" && Array.isArray(SKILLS) ? SKILLS : []);

  function error(texto) {
    const p = $("skills-carpetas-error");
    if (!p) return;
    p.textContent = texto || "";
    p.hidden = !texto;
  }

  function clonar(mapa) {
    const out = {};
    for (const [k, v] of Object.entries(mapa || {})) out[k] = Array.isArray(v) ? [...v] : [];
    return out;
  }

  function validarNombre(nombre, excluir) {
    const limpio = String(nombre || "").trim();
    if (!limpio || limpio.length > MAX_NOMBRE) {
      return t("El nombre de la carpeta debe tener entre 1 y {max} caracteres.", { max: MAX_NOMBRE });
    }
    if (/[\x00-\x1f]/.test(limpio)) return t("El nombre de la carpeta contiene caracteres no válidos.");
    const repetido = Object.keys(carpetas).some(
      c => c !== excluir && c.toLowerCase() === limpio.toLowerCase()
    );
    if (repetido) return t("Ya existe una carpeta con ese nombre.");
    return "";
  }

  async function guardar(nueva) {
    if (guardando) return false;
    guardando = true;
    error("");
    try {
      const c = await post("/config", { skills_carpetas: nueva });
      carpetas = (c && c.skills_carpetas && typeof c.skills_carpetas === "object" && !Array.isArray(c.skills_carpetas))
        ? clonar(c.skills_carpetas)
        : clonar(nueva);
      document.dispatchEvent(new CustomEvent("parley:skills-carpetas", { detail: clonar(carpetas) }));
      return true;
    } catch (e) {
      error(t("No se pudo guardar: {motivo}", { motivo: e.message }));
      return false;
    } finally {
      guardando = false;
      dibujar();
    }
  }

  function poblarOpciones() {
    const opciones = $("skills-carpetas-opciones");
    if (!opciones) return;
    opciones.textContent = "";
    for (const s of listaSkills()) {
      const o = document.createElement("option");
      o.value = s.nombre;
      o.label = (s.descripcion || "").slice(0, 90);
      opciones.append(o);
    }
  }

  function crearChip(carpeta, skill) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "skill-carpeta-chip";
    b.title = t("Quitar {nombre}", { nombre: skill });
    b.append(
      document.createTextNode("🧩 " + skill + " "),
      Object.assign(document.createElement("span"), { textContent: "✕" })
    );
    b.onclick = () => {
      const next = clonar(carpetas);
      next[carpeta] = (next[carpeta] || []).filter(x => x !== skill);
      guardar(next);
    };
    return b;
  }

  function renombrar(viejo, nuevoRaw) {
    const limpio = String(nuevoRaw || "").trim();
    if (limpio === viejo) { editando = null; dibujar(); return; }
    const fallo = validarNombre(limpio, viejo);
    if (fallo) { error(fallo); return; }
    const next = {};
    for (const [k, v] of Object.entries(carpetas)) {
      next[k === viejo ? limpio : k] = [...v];
    }
    editando = null;
    guardar(next);
  }

  function anadirSkill(carpeta, input) {
    const pedida = input.value.trim().replace(/^\//, "").toLowerCase();
    if (!pedida) return;
    const encontrada = listaSkills().find(s => s.nombre.toLowerCase() === pedida);
    if (!encontrada) { error(t("Esa skill no existe.")); return; }
    input.value = "";
    const next = clonar(carpetas);
    for (const k of Object.keys(next)) {
      next[k] = next[k].filter(x => x !== encontrada.nombre);
    }
    next[carpeta] = [...(next[carpeta] || []), encontrada.nombre];
    guardar(next);
  }

  function dibujar() {
    poblarOpciones();
    const cont = $("skills-carpetas-lista");
    if (!cont) return;
    cont.textContent = "";
    const entradas = Object.entries(carpetas);
    if (!entradas.length) {
      const vacio = document.createElement("p");
      vacio.className = "aj-ayuda";
      vacio.textContent = t("Todavía no has creado carpetas.");
      cont.append(vacio);
      return;
    }

    for (const [nombre, skills] of entradas) {
      const card = document.createElement("div");
      card.className = "skill-carpeta";
      card.dataset.carpeta = nombre;

      const cab = document.createElement("div");
      cab.className = "skill-carpeta-cab";

      if (editando === nombre) {
        const inp = document.createElement("input");
        inp.type = "text";
        inp.className = "skill-carpeta-editar";
        inp.maxLength = MAX_NOMBRE;
        inp.value = nombre;
        inp.setAttribute("aria-label", t("Nuevo nombre de la carpeta"));

        const btnOk = document.createElement("button");
        btnOk.type = "button";
        btnOk.textContent = "✓";
        btnOk.title = t("Guardar nombre");
        btnOk.setAttribute("aria-label", t("Guardar nombre"));
        btnOk.onclick = () => renombrar(nombre, inp.value);

        const btnCan = document.createElement("button");
        btnCan.type = "button";
        btnCan.textContent = "✕";
        btnCan.title = t("Cancelar");
        btnCan.setAttribute("aria-label", t("Cancelar"));
        btnCan.onclick = () => { editando = null; error(""); dibujar(); };

        inp.addEventListener("keydown", e => {
          if (e.key === "Enter") { e.preventDefault(); renombrar(nombre, inp.value); }
          else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); editando = null; error(""); dibujar(); }
        });

        const acc = document.createElement("div");
        acc.className = "skill-carpeta-acciones";
        acc.append(btnOk, btnCan);
        cab.append(inp, acc);
        queueMicrotask(() => { inp.focus(); inp.select(); });
      } else {
        const tit = document.createElement("strong");
        tit.className = "skill-carpeta-titulo";
        tit.textContent = `📁 ${nombre} (${skills.length})`;

        const acc = document.createElement("div");
        acc.className = "skill-carpeta-acciones";

        const btnRen = document.createElement("button");
        btnRen.type = "button";
        btnRen.textContent = "✎";
        btnRen.title = t("Renombrar carpeta {nombre}", { nombre });
        btnRen.setAttribute("aria-label", t("Renombrar carpeta {nombre}", { nombre }));
        btnRen.onclick = () => { editando = nombre; error(""); dibujar(); };

        const btnDel = document.createElement("button");
        btnDel.type = "button";
        btnDel.textContent = "🗑";
        btnDel.title = t("Eliminar carpeta {nombre}", { nombre });
        btnDel.setAttribute("aria-label", t("Eliminar carpeta {nombre}", { nombre }));
        btnDel.onclick = () => {
          const next = clonar(carpetas);
          delete next[nombre];
          if (editando === nombre) editando = null;
          guardar(next);
        };

        acc.append(btnRen, btnDel);
        cab.append(tit, acc);
      }

      const chips = document.createElement("div");
      chips.className = "skill-carpeta-chips";
      for (const s of skills) chips.append(crearChip(nombre, s));

      const add = document.createElement("input");
      add.type = "text";
      add.className = "skill-carpeta-anadir";
      add.setAttribute("list", "skills-carpetas-opciones");
      add.autocomplete = "off";
      add.placeholder = t("Añadir skill…");
      add.setAttribute("aria-label", t("Añadir skill a {nombre}", { nombre }));
      add.addEventListener("change", () => anadirSkill(nombre, add));
      add.addEventListener("keydown", e => {
        if (e.key === "Enter") { e.preventDefault(); anadirSkill(nombre, add); }
      });

      card.append(cab, chips, add);
      cont.append(card);
    }
  }

  function crearCarpeta() {
    const entrada = $("skill-carpeta-nueva");
    if (!entrada) return;
    if (Object.keys(carpetas).length >= MAX_CARPETAS) {
      error(t("Puedes crear como máximo {max} carpetas.", { max: MAX_CARPETAS }));
      return;
    }
    const nombre = entrada.value.trim();
    const fallo = validarNombre(nombre, null);
    if (fallo) { error(fallo); return; }
    entrada.value = "";
    const next = clonar(carpetas);
    next[nombre] = [];
    guardar(next);
  }

  const btnCrear = $("skill-carpeta-btn");
  const inpCrear = $("skill-carpeta-nueva");
  if (btnCrear) btnCrear.onclick = crearCarpeta;
  if (inpCrear) {
    inpCrear.addEventListener("keydown", e => {
      if (e.key === "Enter") { e.preventDefault(); crearCarpeta(); }
    });
  }

  document.addEventListener("parley:config", e => {
    if (!e.detail || !("skills_carpetas" in e.detail)) return;
    const mapa = e.detail.skills_carpetas;
    const nuevo = (mapa && typeof mapa === "object" && !Array.isArray(mapa)) ? clonar(mapa) : {};
    if (JSON.stringify(nuevo) === JSON.stringify(carpetas)) return;
    carpetas = nuevo;
    editando = null;
    dibujar();
  });

  document.addEventListener("parley:skills", () => poblarOpciones());
  dibujar();
})();
