// «Quién responde» como botones con el logo de cada IA, en lugar de una lista desplegable.
// El <select id="quien"> sigue siendo la fuente de verdad (app.js lo lee y lo escribe): aquí solo se
// oculta y se dibujan botones que reflejan sus opciones visibles y lo que está elegido.
(function () {
  "use strict";
  const sel = document.getElementById("quien");
  const cont = document.getElementById("quien-chips");
  if (!sel || !cont) return;

  const LOGO = {
    claude: "/iconos/ias/claude.svg", gemini: "/iconos/ias/gemini.svg",
    codex: "/iconos/ias/codex.svg", deepseek: "/iconos/ias/openrouter.svg", aistudio: "/iconos/ias/aistudio.svg",
  };
  const ETIQUETA = { claude: "Claude", gemini: "Gemini", codex: "Codex", deepseek: "OpenRouter", aistudio: "AI Studio" };

  function dibujar() {
    const hayTodos = [...sel.options].some(o => o.value === "todos" && !o.hidden && !o.disabled);
    cont.textContent = "";
    for (const op of sel.options) {
      if (op.hidden || op.disabled) continue;
      const v = op.value;
      const activo = v === sel.value;
      const b = document.createElement("button");
      b.type = "button";
      b.className = "quien-chip" + (activo ? " activo" : "");
      b.dataset.valor = v;
      b.setAttribute("role", "radio");
      b.setAttribute("aria-checked", String(activo));
      b.title = op.textContent.trim();
      if (LOGO[v]) {
        const img = document.createElement("img");
        img.src = LOGO[v]; img.alt = ""; img.width = 14; img.height = 14;
        b.append(img);
      }
      const nombre = ETIQUETA[v] || (v === "todos" ? "Todos" : hayTodos ? "Claude + Gemini" : "Los dos");
      b.append(Object.assign(document.createElement("span"), { textContent: nombre }));
      cont.append(b);
    }
  }

  cont.addEventListener("click", e => {
    const b = e.target.closest("button[data-valor]");
    if (!b) return;
    sel.value = b.dataset.valor;
    sel.dispatchEvent(new Event("change", { bubbles: true }));   // app.js se entera como si lo hubiera tocado el usuario
  });
  sel.addEventListener("change", dibujar);
  document.addEventListener("parley:quien", dibujar);            // app.js cambió el valor por código
  new MutationObserver(dibujar).observe(sel, { subtree: true, childList: true, attributes: true, characterData: true });

  sel.hidden = true;
  dibujar();
})();
