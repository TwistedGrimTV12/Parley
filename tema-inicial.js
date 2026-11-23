// Aplica el tema guardado antes del primer pintado (evita el parpadeo). Va aparte por la CSP (sin scripts en línea).
try {
  const t = localStorage.getItem("tema");
  if (t === "claro" || t === "oscuro" || t === "auto") document.documentElement.dataset.tema = t;
} catch {}
