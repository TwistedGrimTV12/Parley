// Skills fijas: se dejan activadas y se aplican a todos los mensajes hasta que se quitan.
// Las globales están en config.json → skills_fijas; además cada conversación puede fijar las suyas (📍, se suman). Se gestionan desde Ajustes y se
// ven (y se quitan con un clic) como etiquetas junto al compositor. El servidor las añade al prompt de
// Claude y Gemini (las IAs de solo texto no usan skills).
(function () {
  "use strict";
  const $ = id => document.getElementById(id);
  const MAXIMO = 8;   // igual que MAX_SKILLS_FIJAS en servidor.py
  let fijas = [];
  let propias = [];   // fijas solo en la conversación abierta (se suman a las globales)
  let guardando = false;

  function etiqueta(nombre, propia = false) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "skill-fija" + (propia ? " propia" : "");
    if (propia) b.dataset.propia = "1";
    b.dataset.nombre = nombre;
    b.title = window.t("Quitar {nombre}", { nombre });
    b.append(document.createTextNode((propia ? "📍 " : "📌 ") + nombre + " "), Object.assign(document.createElement("span"), { textContent: "✕" }));
    return b;
  }

  function dibujar() {
    for (const id of ["skills-fijas-lista", "skills-fijas-barra"]) {
      const cont = $(id);
      if (!cont) continue;
      cont.textContent = "";
      fijas.forEach(n => cont.append(etiqueta(n)));
    }
    const barra = $("skills-fijas-barra");
    if (barra) {
      propias.filter(n => !fijas.includes(n)).forEach(n => barra.append(etiqueta(n, true)));
      barra.hidden = !barra.children.length;
    }
    const campo = $("skills-conv-nueva");
    if (campo) { campo.hidden = typeof CONV === "undefined" || !CONV; campo.disabled = propias.length >= MAXIMO; }
    const lista = typeof SKILLS !== "undefined" ? SKILLS : [];   // las manda /skills (app.js)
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
  }

  function error(texto) {
    const p = $("skills-fijas-error");
    if (!p) return;
    p.textContent = texto || "";
    p.hidden = !texto;
  }

  async function guardar(nueva) {
    if (guardando) return;
    guardando = true;
    error("");
    try {
      const c = await post("/config", { skills_fijas: nueva });
      fijas = Array.isArray(c.skills_fijas) ? c.skills_fijas : nueva;
    } catch (e) {
      error(window.t("No se pudo guardar: {motivo}", { motivo: e.message }));
    } finally {
      guardando = false;
      dibujar();
    }
  }

  async function guardarPropias(nueva) {
    if (guardando || typeof CONV === "undefined" || !CONV) return;
    guardando = true;
    error("");
    try {
      const r = await post("/skills-conversacion", { conv: CONV, skills: nueva });
      propias = Array.isArray(r.skills) ? r.skills : nueva;
    } catch (e) {
      error(window.t("No se pudo guardar: {motivo}", { motivo: e.message }));
    } finally {
      guardando = false;
      dibujar();
    }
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
      const lista = typeof SKILLS !== "undefined" ? SKILLS : [];
      const encontrada = lista.find(s => s.nombre.toLowerCase() === pedida);
      if (!encontrada) { error(window.t("Esa skill no existe.")); return; }
      entrada.value = "";
      if (!fijas.includes(encontrada.nombre)) guardar([...fijas, encontrada.nombre]);
    });
  }

  const campoConv = $("skills-conv-nueva");
  if (campoConv) {
    campoConv.addEventListener("change", () => {
      const pedida = campoConv.value.trim().replace(/^\//, "").toLowerCase();
      if (!pedida) return;
      const lista = typeof SKILLS !== "undefined" ? SKILLS : [];
      const encontrada = lista.find(s => s.nombre.toLowerCase() === pedida);
      campoConv.value = "";
      if (!encontrada) { error(window.t("Esa skill no existe.")); return; }
      if (!propias.includes(encontrada.nombre) && !fijas.includes(encontrada.nombre)) guardarPropias([...propias, encontrada.nombre]);
    });
  }

  document.addEventListener("parley:conv", e => { propias = e.detail.skills || []; dibujar(); });

  document.addEventListener("parley:config", e => {
    if (Array.isArray(e.detail.skills_fijas)) { fijas = e.detail.skills_fijas; dibujar(); }
  });
  dibujar();
})();
