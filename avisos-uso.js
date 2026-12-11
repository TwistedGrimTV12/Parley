// Avisos de límite de uso: sesión de 5 h (al llegar al 90 %) y cuota semanal (al pasar del 50 %).
// Cada aviso sale una sola vez por ventana: al restablecerse el límite vuelve a poder avisar.
// La lógica es pura (sin DOM) para poder probarla con node: ver tests/test_avisos_uso.py.
(function (raiz) {
  "use strict";

  const UMBRAL_SESION = 90;   // % de la ventana de 5 h
  const UMBRAL_SEMANA = 50;   // % del límite semanal (solo aviso: no frena nada)
  const CLAVE_ALMACEN = "avisos_uso";
  const SESION_CLAUDE = "Sesión actual (5 h)";
  const SESION_AGY = "Five Hour Limit Remaining";
  const SEMANA_AGY = "Weekly Limit Remaining";
  const NOMBRES = { claude: "Claude", gemini: "Gemini" };

  const masUsado = lista => lista.reduce((m, l) => (!m || l.usado > m.usado ? l : m), null);

  // De la respuesta de /cuotas saca una lista plana [{ ia, tipo: "sesion"|"semana", usado, reinicia }].
  function limitesDeCuotas(d) {
    const salida = [];
    for (const [ia, c] of Object.entries(d || {})) {
      if (ia === "gemini" || !c?.ok || !Array.isArray(c.limites)) continue;
      const ses = c.limites.find(l => l.nombre === SESION_CLAUDE);
      const sem = masUsado(c.limites.filter(l => String(l.nombre).startsWith("Semanal")));
      if (ses) salida.push({ ia, tipo: "sesion", usado: ses.usado, reinicia: ses.reinicia });
      if (sem) salida.push({ ia, tipo: "semana", usado: sem.usado, reinicia: sem.reinicia });
    }
    const g = d && d.gemini;
    if (g && g.ok && Array.isArray(g.grupos)) {
      // Antigravity informa lo que QUEDA; aquí todo se maneja como «% usado».
      const todos = g.grupos.flatMap(x => x.limites.map(l => ({
        ...l, grupo: x.grupo, usado: Math.round((100 - l.restante) * 100) / 100,
      })));
      const de = nombre => {
        const l = todos.filter(x => x.nombre === nombre);
        const propios = l.filter(x => /gemini/i.test(x.grupo));   // si hay grupo de Gemini, manda ese
        return masUsado(propios.length ? propios : l);
      };
      const ses = de(SESION_AGY), sem = de(SEMANA_AGY);
      if (ses) salida.push({ ia: "gemini", tipo: "sesion", usado: ses.usado, reinicia: ses.reinicia });
      if (sem) salida.push({ ia: "gemini", tipo: "semana", usado: sem.usado, reinicia: sem.reinicia });
    }
    return salida;
  }

  // Decide qué avisos tocan. `vistos` guarda, por límite, la ventana en la que ya se avisó.
  // La ventana se identifica por la hora de reinicio (redondeada, porque el servidor da X:59:59 o X:00:00).
  function decidirAvisos(limites, vistos) {
    const nuevos = { ...(vistos || {}) };
    const avisos = [];
    for (const l of limites) {
      const umbral = l.tipo === "sesion" ? UMBRAL_SESION : UMBRAL_SEMANA;
      if (!(l.usado >= umbral)) continue;
      const clave = l.ia + ":" + l.tipo;
      const ventana = l.reinicia ? Math.round(l.reinicia / 3600) : 0;
      if (nuevos[clave] === ventana) continue;
      nuevos[clave] = ventana;
      avisos.push({ ...l, clave });
    }
    return { avisos, vistos: nuevos };
  }

  function plantilla(texto, vars) {
    return texto.replace(/\{(\w+)\}/g, (m, k) => (k in vars ? vars[k] : m));
  }

  // `t` traduce una frase con {variables} (i18n.js); sin él, se queda en español.
  function textoAviso(a, hasta, t, nombres = NOMBRES) {
    const tr = t || plantilla;
    const vars = { ia: nombres[a.ia] || a.ia, pct: Math.round(a.usado), cuando: a.reinicia ? hasta(a.reinicia) : "" };
    const base = a.tipo === "sesion"
      ? tr("{ia}: llevas el {pct} % de la sesión de 5 h.", vars)
      : tr("{ia}: ya usaste el {pct} % del límite semanal.", vars);
    return a.reinicia ? base + " " + tr("Se restablece en {cuando}.", vars) : base;
  }

  function leerVistos(almacen) {
    try { return JSON.parse(almacen.getItem(CLAVE_ALMACEN) || "{}") || {}; } catch { return {}; }
  }

  // Notificación del navegador: solo si hay permiso y la pestaña está oculta (a la vista basta el toast).
  // `N` es la clase Notification y `oculta` dice si la pestaña está en segundo plano; se inyectan para probarlo.
  function notificarSiOculta(clave, texto, { N, oculta, t }) {
    if (!N || N.permission !== "granted" || !oculta()) return false;
    const tr = t || plantilla;
    try { new N(tr("Parley: aviso de uso", {}), { body: texto, tag: "parley-uso-" + clave }); return true; } catch { return false; }
  }

  // Punto de entrada desde app.js: `d` es la respuesta de /cuotas.
  // `notif` (opcional) = { N, oculta }: activa la notificación del navegador y el botón para pedir el permiso.
  function revisar(d, { hasta, toast, almacen, t, notif, nombres }) {
    const { avisos, vistos } = decidirAvisos(limitesDeCuotas(d), leerVistos(almacen));
    if (!avisos.length) return avisos;
    try { almacen.setItem(CLAVE_ALMACEN, JSON.stringify(vistos)); } catch { /* sin almacenamiento: avisará cada vez */ }
    const tr = t || plantilla;
    for (const a of avisos) {
      const texto = textoAviso(a, hasta, t, nombres);
      const accion = notif && notif.N && notif.N.permission === "default"
        ? { texto: tr("Activar avisos del navegador", {}), ejecutar: () => { try { notif.N.requestPermission(); } catch { /* navegador sin soporte */ } } }
        : undefined;
      toast(texto, "aviso", 12000, accion);
      if (notif) notificarSiOculta(a.clave, texto, { N: notif.N, oculta: notif.oculta, t });
    }
    return avisos;
  }

  const api = { UMBRAL_SESION, UMBRAL_SEMANA, limitesDeCuotas, decidirAvisos, textoAviso, notificarSiOculta, revisar };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else raiz.AvisosUso = api;
})(typeof window !== "undefined" ? window : globalThis);
