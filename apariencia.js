// Controles de «Apariencia» en Ajustes: ancho del chat, fuente e idioma.
// Ancho y fuente se guardan en este navegador (localStorage) y se aplican con atributos de <html>
// (data-ancho, data-fuente) que tokens.css convierte en variables: así cumple la CSP (sin estilos en línea).
// El idioma de la interfaz también es del navegador; el de las IAs (idioma_ias) va en config.json.
(function () {
  "use strict";
  const $ = id => document.getElementById(id);
  const html = document.documentElement;

  function guardar(clave, valor) {
    try { valor ? localStorage.setItem(clave, valor) : localStorage.removeItem(clave); } catch { /* sin almacenamiento */ }
  }
  function leer(clave, validos) {
    try { const v = localStorage.getItem(clave); return validos.includes(v) ? v : ""; } catch { return ""; }
  }
  function marcar(cont, valor) {
    cont.querySelectorAll("button[data-valor]").forEach(b => {
      const activo = b.dataset.valor === valor;
      b.classList.toggle("activo", activo);
      b.setAttribute("aria-pressed", String(activo));
    });
  }
  function enlazar(id, valorInicial, alElegir) {
    const cont = $(id);
    if (!cont) return null;
    marcar(cont, valorInicial);
    cont.addEventListener("click", e => {
      const b = e.target.closest("button[data-valor]");
      if (!b) return;
      marcar(cont, b.dataset.valor);
      alElegir(b.dataset.valor);
    });
    return cont;
  }

  // «normal» / «inter» son los valores por defecto: no ponen atributo.
  const ANCHOS = ["estrecho", "ancho", "completo"], FUENTES = ["sistema", "serif", "mono"];
  enlazar("ancho-ajustes", leer("ancho", ANCHOS) || "normal", v => {
    const real = ANCHOS.includes(v) ? v : "";
    real ? (html.dataset.ancho = real) : delete html.dataset.ancho;
    guardar("ancho", real);
  });
  enlazar("fuente-ajustes", leer("fuente", FUENTES) || "inter", v => {
    const real = FUENTES.includes(v) ? v : "";
    real ? (html.dataset.fuente = real) : delete html.dataset.fuente;
    guardar("fuente", real);
  });

  // Idioma de la interfaz: se recarga la página para traducirla entera (o volver al español).
  enlazar("idioma-ajustes", window.Idioma ? window.Idioma.idioma() : "es", v => window.Idioma && window.Idioma.fijarIdioma(v));

  // Idioma en que responden las IAs: se guarda al momento en config.json (no espera al botón «Guardar»).
  const contIas = $("idioma-ias-ajustes");
  if (contIas) {
    contIas.addEventListener("click", async e => {
      const b = e.target.closest("button[data-valor]");
      if (!b) return;
      const anterior = contIas.querySelector(".activo");
      marcar(contIas, b.dataset.valor);
      try {
        await post("/config", { idioma_ias: b.dataset.valor });
      } catch (err) {
        if (anterior) marcar(contIas, anterior.dataset.valor);
        mostrarToast(window.t("No se pudo guardar: {motivo}", { motivo: err.message }), "error");
      }
    });
    document.addEventListener("parley:config", e => {
      if (typeof e.detail.idioma_ias === "string") marcar(contIas, e.detail.idioma_ias);
    });
  }
})();
