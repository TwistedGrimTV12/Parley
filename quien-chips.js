// «Quién responde» como botones con el logo de cada IA. Cada botón se enciende y se queda encendido hasta que se
// vuelve a pulsar: así se elige el equipo de la ronda (Claude + Codex, Gemini + Codex, las tres…).
//
// El <select id="quien"> sigue siendo la fuente de verdad que app.js lee y escribe. Valores:
//   claude | gemini | codex | deepseek | aistudio   → una sola IA
//   ambos                                           → Claude y Gemini (en ese orden)
//   todos                                           → todas las disponibles (en el orden de siempre)
//   seleccion                                       → combinación propia: la lista y su orden viven aquí
// El orden en que se pulsan los botones es el orden de turno: en «Ejecutar y revisar» la primera ejecuta y las
// demás revisan; en «Consejo» la última resume. La línea de resumen lo deja a la vista.
(function () {
  "use strict";
  const sel = document.getElementById("quien");
  const cont = document.getElementById("quien-chips");
  if (!sel || !cont) return;

  const IAS = ["claude", "gemini", "codex", "deepseek", "aistudio"];       // orden canónico
  const SOLO_TEXTO = ["deepseek", "aistudio"];                              // sin herramientas: nunca ejecutan
  const LOGO = {
    claude: "/iconos/ias/claude.svg", gemini: "/iconos/ias/gemini.svg",
    codex: "/iconos/ias/codex.svg", deepseek: "/iconos/ias/openrouter.svg", aistudio: "/iconos/ias/aistudio.svg",
  };
  const ETIQUETA = { claude: "Claude", gemini: "Gemini", codex: "Codex", deepseek: "OpenRouter", aistudio: "AI Studio" };
  const CLAVE = "parley-equipo";

  let equipo = [];            // IAs elegidas, en orden de turno
  let tocado = false;         // ¿el usuario ya eligió en esta sesión? Si no, se aplica lo guardado de la última vez

  const disponibles = () => IAS.filter(v => {
    const op = [...sel.options].find(o => o.value === v);
    return op && !op.hidden && !op.disabled;
  });
  const mismo = (a, b) => a.length === b.length && a.every((x, i) => x === b[i]);

  function guardado() {
    try {
      const g = JSON.parse(localStorage.getItem(CLAVE) || "null");
      return Array.isArray(g) ? [...new Set(g.filter(v => IAS.includes(v)))] : [];
    } catch { return []; }
  }
  function guardar() {
    try {
      if (equipo.length) localStorage.setItem(CLAVE, JSON.stringify(equipo));
      else localStorage.removeItem(CLAVE);
    } catch {}
  }

  function desdeValor(v, disp) {
    if (v === "todos") return disp;
    if (v === "ambos") return ["claude", "gemini"].filter(x => disp.includes(x));
    return IAS.includes(v) ? [v] : [];
  }
  // El valor más sencillo que describe a `lista`: así el resto de la app (y las pruebas) siguen viendo «todos», «ambos»…
  function valorDe(lista, disp) {
    if (!lista.length) return "";
    if (lista.length === 1) return lista[0];
    if (mismo(lista, ["claude", "gemini"])) return "ambos";
    if (disp.length > 2 && mismo(lista, disp)) return "todos";
    return "seleccion";
  }
  function asegurarOpcion() {
    if (![...sel.options].some(o => o.value === "")) {
      const vacia = document.createElement("option");
      vacia.value = ""; vacia.hidden = true; vacia.textContent = "Ninguna IA elegida";
      sel.prepend(vacia);
    }
    if ([...sel.options].some(o => o.value === "seleccion")) return;
    const op = document.createElement("option");
    op.value = "seleccion"; op.hidden = true; op.textContent = "Equipo elegido";
    sel.append(op);
  }

  // Pone `equipo` al día con el <select> y con lo que hay disponible. Devuelve true si cambió el valor del select.
  function sincronizar() {
    const disp = disponibles();
    if (!disp.length) {
      equipo = [];
      if (sel.value !== "") sel.value = "";
      return false;
    }
    let lista;
    if (!tocado) {
      const g = guardado();
      lista = g.length ? g.filter(v => disp.includes(v)) : [];      // solo lo guardado explícitamente; nunca preselecciona
    } else if (sel.value === "seleccion") {
      lista = equipo.filter(v => disp.includes(v));
    } else {
      lista = desdeValor(sel.value, disp).filter(v => disp.includes(v));
    }
    equipo = lista;
    const nuevo = valorDe(equipo, disp);
    if (sel.value !== nuevo) { sel.value = nuevo; return true; }
    return false;
  }

  function rolesDe(lista, modo) {
    const roles = lista.map(() => "");
    if (lista.length < 2) return roles;
    if (modo === "revisar") {
      roles.fill("revisa");
      roles[0] = SOLO_TEXTO.includes(lista[0]) ? "aconseja" : "ejecuta";
    } else if (modo === "consejo") {
      roles.fill("opina");
      roles[roles.length - 1] = "resume";
    }
    return roles;
  }
  function resumen() {
    const modo = document.getElementById("modo")?.value || "libre";
    if (!disponibles().length) return "No hay ninguna IA conectada todavía.";
    if (!equipo.length) return "Elige al menos una IA para responder.";
    if (equipo.length === 1) return `Responde solo ${ETIQUETA[equipo[0]]}.`;
    if (modo === "libre") return "Trabajan juntas: " + equipo.map(v => ETIQUETA[v]).join(" + ") + ".";
    return rolesDe(equipo, modo).map((r, i) => `${ETIQUETA[equipo[i]]} ${r}`).join(" · ") + ".";
  }

  function dibujar() {
    const foco = cont.contains(document.activeElement) ? document.activeElement.dataset.valor : null;
    asegurarOpcion();
    sincronizar();
    const disp = disponibles();
    cont.textContent = "";
    disp.forEach(v => {
      const pos = equipo.indexOf(v);
      const activo = pos >= 0;
      const b = document.createElement("button");
      b.type = "button";
      b.className = "quien-chip" + (activo ? " activo" : "");
      b.dataset.valor = v;
      b.setAttribute("role", "checkbox");
      b.setAttribute("aria-checked", String(activo));
      b.title = activo
        ? `${ETIQUETA[v]} trabaja en esta ronda (pulsa para quitarla)`
        : `Pulsa para que ${ETIQUETA[v]} trabaje en esta ronda`;
      const img = document.createElement("img");
      img.src = LOGO[v]; img.alt = ""; img.width = 14; img.height = 14;
      b.append(img, Object.assign(document.createElement("span"), { textContent: ETIQUETA[v] }));
      if (activo && equipo.length > 1) {
        b.append(Object.assign(document.createElement("span"), { className: "orden", textContent: String(pos + 1) }));
      }
      cont.append(b);
    });
    const r = document.getElementById("equipo-resumen");
    if (r) r.textContent = resumen();
    pintarPastilla();
    if (foco) cont.querySelector(`button[data-valor="${foco}"]`)?.focus({ preventScroll: true });
  }

  // Pastilla «Quién responde»: mini-logos de las IAs elegidas + nombre(s) y número; abre el popover con chips y modo.
  const pastilla = document.getElementById("quien-pastilla");
  const popover = document.getElementById("quien-popover");
  function pintarPastilla() {
    document.querySelectorAll(".modelo-rapido").forEach(m => m.classList.toggle("fuera-equipo", !equipo.includes(m.dataset.ia)));
    if (!pastilla) return;
    const logos = document.getElementById("quien-logos");
    const txt = document.getElementById("quien-pastilla-txt");
    if (logos) {
      logos.textContent = "";
      equipo.forEach(v => {
        const img = document.createElement("img");
        img.src = LOGO[v]; img.alt = ""; img.width = 14; img.height = 14;
        logos.append(img);
      });
      logos.hidden = !equipo.length;
    }
    if (txt) {
      txt.textContent = !disponibles().length ? "Sin IAs"
        : !equipo.length ? "Elegir IAs"
        : equipo.map(v => ETIQUETA[v]).join(", ") + (equipo.length > 1 ? ` (${equipo.length})` : "");
    }
  }
  function abrirPopover(abrir) {
    if (!pastilla || !popover) return;
    popover.hidden = !abrir;
    pastilla.setAttribute("aria-expanded", String(abrir));
  }
  pastilla?.addEventListener("click", () => abrirPopover(popover.hidden));
  document.addEventListener("click", e => {
    if (popover && !popover.hidden && !e.composedPath().includes(popover.parentElement)) abrirPopover(false);   // composedPath: el chip pulsado ya se redibujó
  });
  document.addEventListener("keydown", e => {
    if (e.key === "Escape" && popover && !popover.hidden) { abrirPopover(false); pastilla.focus({ preventScroll: true }); }
  });

  cont.addEventListener("click", e => {
    const b = e.target.closest("button[data-valor]");
    if (!b) return;
    const v = b.dataset.valor;
    const sigue = equipo.includes(v) ? equipo.filter(x => x !== v) : [...equipo, v];
    equipo = sigue;
    tocado = true;
    guardar();
    sel.value = valorDe(equipo, disponibles());
    sel.dispatchEvent(new Event("change", { bubbles: true }));   // app.js se entera como si lo hubiera tocado el usuario
  });
  // Cambio desde fuera (menú «/», otra parte de app.js): el select manda, salvo en «seleccion».
  sel.addEventListener("change", () => {
    if (sel.value !== "seleccion") equipo = desdeValor(sel.value, disponibles());
    tocado = true;
    guardar();
    dibujar();
  });
  document.addEventListener("parley:quien", dibujar);            // app.js cambió el valor por código
  document.addEventListener("parley:limpiar-equipo", () => {
    equipo = [];
    tocado = false;
    guardar();
    if (sel.value !== "") sel.value = "";
    dibujar();
  });
  document.getElementById("modo")?.addEventListener("change", dibujar);
  new MutationObserver(dibujar).observe(sel, { subtree: true, childList: true, attributes: true, characterData: true });

  window.parleyEquipo = () => equipo.slice();                     // app.js: IAs elegidas, en orden de turno

  sel.hidden = true;
  dibujar();
})();
