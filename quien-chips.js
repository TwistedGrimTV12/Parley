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

  const CLAVE = "parley-equipo";

  let equipo = [];            // IAs elegidas, en orden de turno
  let tocado = false;         // ¿el usuario ya eligió en esta sesión? Si no, se aplica lo guardado de la última vez

  const disponibles = () => TODAS_IAS.filter(v => {
    const op = [...sel.options].find(o => o.value === v);
    return op && !op.hidden && !op.disabled;
  });
  const mismo = (a, b) => a.length === b.length && a.every((x, i) => x === b[i]);

  function guardado() {
    try {
      const g = JSON.parse(localStorage.getItem(CLAVE) || "null");
      return Array.isArray(g) ? [...new Set(g.filter(v => TODAS_IAS.includes(v)))] : [];
    } catch { return []; }
  }
  function guardar() {
    try {
      if (equipo.length) localStorage.setItem(CLAVE, JSON.stringify(equipo));
      else localStorage.removeItem(CLAVE);
    } catch {}
  }

  function desdeValor(v, disp) {
    if (v === "todos") return disp.slice(0, 10);
    if (v === "ambos") return ["claude", "gemini"].filter(x => disp.includes(x));
    return TODAS_IAS.includes(v) ? [v] : [];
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
    } else if (sel.value === "seleccion" || sel.value === "todos") {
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
    if (modo === "orquestado" || modo === "auditado") {
      roles.fill("ejecuta");
      roles[0] = "planifica";
      if (modo === "auditado") roles[roles.length - 1] = "audita";
    } else if (modo === "colmena" || modo === "colmena-auditada") {
      roles.fill("construye");
      roles[0] = "planifica";
      if (modo === "colmena-auditada") roles[roles.length - 1] = "audita";
    } else if (modo === "delegado") {
      roles.fill("ayuda");
      roles[0] = "coordina";
    } else if (modo === "revisar") {
      roles.fill("revisa");
      roles[0] = (fichaIa(lista[0])?.solo_texto ?? ["deepseek", "aistudio"].includes(lista[0])) ? "aconseja" : "ejecuta";
    } else if (modo === "consejo") {
      roles.fill("opina");
      roles[roles.length - 1] = "resume";
    }
    return roles;
  }
  function resumen() {
    const modo = document.getElementById("modo")?.value || "libre";
    if (!disponibles().length) return "No hay ninguna IA conectada todavía.";
    if (modo === "auditado" && equipo.length < 3) return "Elige quién planifica, quién ejecuta y quién audita.";
    if (modo === "orquestado" && equipo.length < 2) return "Elige quién planifica y luego quién ejecuta cada tarea.";
    if (modo === "colmena" && equipo.length < 3) return "Elige quién planifica y 2 o 3 que construyan a la vez.";
    if (modo === "colmena-auditada" && equipo.length < 4) return "Elige quién planifica, 2 o 3 que construyan a la vez y quién audita.";
    if (modo === "delegado" && equipo.length < 2) return "Elige quién coordina y de 1 a 3 ayudantes.";
    if (modo === "mejor-de-n") return "Elige de 2 a 4 IAs. Cada una trabaja por turno en su propia copia.";
    if (!equipo.length) return "Elige al menos una IA para responder.";
    if (equipo.length === 1) return `Responde solo ${NOMBRES_IA[equipo[0]]}.`;
    if (modo === "libre") return "Trabajan juntas: " + equipo.map(v => NOMBRES_IA[v]).join(" + ") + ".";
    return rolesDe(equipo, modo).map((r, i) => `${NOMBRES_IA[equipo[i]]} ${r}`).join(" · ") + ".";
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
        ? `${NOMBRES_IA[v]} trabaja en esta ronda (pulsa para quitarla)`
        : `Pulsa para que ${NOMBRES_IA[v]} trabaje en esta ronda`;
      const ficha = fichaIa(v);
      if (ficha) b.dataset.iaColor = ficha.color;
      b.disabled = !activo && equipo.length >= 10;
      b.append(monograma(ficha, NOMBRES_IA[v]), Object.assign(document.createElement("span"), { textContent: NOMBRES_IA[v] }));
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
        logos.append(monograma(fichaIa(v), NOMBRES_IA[v]));
      });
      logos.hidden = !equipo.length;
    }
    if (txt) {
      txt.textContent = !disponibles().length ? "Sin IAs"
        : !equipo.length ? "Elegir IAs"
        : equipo.map(v => NOMBRES_IA[v]).join(", ") + (equipo.length > 1 ? ` (${equipo.length})` : "");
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
