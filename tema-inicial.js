// Aplica el tema, el ancho, la fuente y el idioma guardados antes del primer pintado (evita el parpadeo).
// Va aparte por la CSP (sin scripts en línea).
try {
  const raiz = document.documentElement;
  const t = localStorage.getItem("tema");
  if (t === "claro" || t === "oscuro" || t === "auto") raiz.dataset.tema = t;
  const ancho = localStorage.getItem("ancho");
  if (ancho === "estrecho" || ancho === "ancho" || ancho === "completo") raiz.dataset.ancho = ancho;
  const fuente = localStorage.getItem("fuente");
  if (fuente === "sistema" || fuente === "serif" || fuente === "mono") raiz.dataset.fuente = fuente;
  if (localStorage.getItem("idioma") === "en") raiz.lang = "en";
} catch {}
