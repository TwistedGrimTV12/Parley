// Dictado por micrófono con selector de dispositivo.
// shortcut: Web Speech API suele usar el micrófono predeterminado del sistema; getUserMedia valida permiso y dispositivo elegido, y para captura dedicada por dispositivo haría falta transcripción local.
(function () {
  "use strict";
  const $ = id => document.getElementById(id);
  const CLAVE_MIC = "parley_microfono_id";
  const t = (s, v) => (window.t ? window.t(s, v) : s);

  const btnDictar = $("dictar");
  const btnMenu = $("dictar-menu-btn");
  const popover = $("dictar-popover");
  const select = $("microfono-select");
  const btnRefrescar = $("microfono-refrescar");
  const estado = $("dictar-estado");
  const texto = $("texto");

  if (!btnDictar || !btnMenu || !popover || !select || !texto) return;

  let grabando = false;
  let rec = null;
  let baseAntes = "";
  let baseDespues = "";
  let confirmado = "";
  let interino = "";
  let parandoManual = false;

  const leerGuardado = () => {
    try { return localStorage.getItem(CLAVE_MIC) || ""; } catch { return ""; }
  };
  const guardarMic = id => {
    try {
      if (id) localStorage.setItem(CLAVE_MIC, id);
      else localStorage.removeItem(CLAVE_MIC);
    } catch { /* sin almacenamiento */ }
  };

  function ponerEstado(msg) {
    if (estado) estado.textContent = msg || "";
  }

  function actualizarBoton(activo) {
    grabando = activo;
    btnDictar.classList.toggle("grabando", activo);
    btnDictar.setAttribute("aria-pressed", activo ? "true" : "false");
    const etiqueta = activo ? t("Detener dictado") : t("Dictar por micrófono");
    btnDictar.title = etiqueta;
    btnDictar.setAttribute("aria-label", etiqueta);
  }

  function abrirPopover(abrir) {
    const next = typeof abrir === "boolean" ? abrir : popover.hidden;
    popover.hidden = !next;
    btnMenu.setAttribute("aria-expanded", next ? "true" : "false");
    if (next) cargarDispositivos(false);
  }

  async function probarPermisoYDispositivo(deviceId) {
    const md = navigator.mediaDevices;
    if (!md || !md.getUserMedia) return;
    const intentar = async constraints => {
      const stream = await md.getUserMedia({ audio: constraints });
      try {
        return true;
      } finally {
        stream.getTracks().forEach(tr => tr.stop());
      }
    };
    try {
      await intentar(deviceId ? { deviceId: { exact: deviceId } } : true);
    } catch (e) {
      if (deviceId && (e.name === "OverconstrainedError" || e.name === "NotFoundError")) {
        guardarMic("");
        if (select) select.value = "";
        ponerEstado(t("Micrófono anterior no disponible; usando predeterminado."));
        await intentar(true);
      } else {
        throw e;
      }
    }
  }

  async function cargarDispositivos(pedirPermiso) {
    const md = navigator.mediaDevices;
    if (!md || !md.enumerateDevices) {
      select.textContent = "";
      const opt = document.createElement("option");
      opt.value = "";
      opt.textContent = t("Predeterminado del sistema");
      select.append(opt);
      ponerEstado(t("Tu navegador no permite listar micrófonos."));
      return;
    }

    if (pedirPermiso && md.getUserMedia) {
      try {
        const stream = await md.getUserMedia({ audio: true });
        stream.getTracks().forEach(tr => tr.stop());
      } catch (e) {
        ponerEstado(mensajeErrorAudio(e && e.name));
      }
    }

    try {
      const todos = await md.enumerateDevices();
      const mics = todos.filter(d => d.kind === "audioinput");
      const guardado = leerGuardado();
      select.textContent = "";

      const def = document.createElement("option");
      def.value = "";
      def.textContent = t("Predeterminado del sistema");
      select.append(def);

      let n = 1;
      for (const d of mics) {
        const o = document.createElement("option");
        o.value = d.deviceId || "";
        o.textContent = d.label || t("Micrófono {n}", { n: n++ });
        select.append(o);
      }

      if (guardado && mics.some(d => d.deviceId === guardado)) {
        select.value = guardado;
      } else {
        select.value = "";
      }
      if (!mics.length) ponerEstado(t("No se detectó ningún micrófono."));
      else if (pedirPermiso) ponerEstado(t("Lista actualizada"));
    } catch {
      ponerEstado(t("No se pudieron listar los micrófonos."));
    }
  }

  function mensajeErrorAudio(codigo) {
    switch (codigo) {
      case "not-allowed":
      case "NotAllowedError":
      case "service-not-allowed":
        return t("Permiso de micrófono denegado.");
      case "audio-capture":
      case "NotFoundError":
        return t("No se encontró ningún micrófono disponible.");
      case "no-speech":
        return t("No se detectó voz.");
      case "network":
        return t("Error de red en el reconocimiento de voz.");
      default:
        return t("No se pudo iniciar el dictado.");
    }
  }

  function unirTexto(antes, dictado, despues) {
    const medio = dictado.trim();
    if (!medio) return antes + despues;
    const sepAntes = antes && !/\s$/.test(antes) ? " " : "";
    const sepDespues = despues && !/^\s/.test(despues) ? " " : "";
    return antes + sepAntes + medio + sepDespues + despues;
  }

  function pintarEnTextarea(parteDictada) {
    const nuevo = unirTexto(baseAntes, parteDictada, baseDespues);
    texto.value = nuevo;
    const cursor = (baseAntes + (baseAntes && parteDictada.trim() && !/\s$/.test(baseAntes) ? " " : "") + parteDictada.trim()).length;
    try { texto.setSelectionRange(cursor, cursor); } catch {}
    texto.dispatchEvent(new Event("input", { bubbles: true }));
  }

  function detenerDictado() {
    if (!rec) return;
    parandoManual = true;
    try { rec.stop(); } catch {}
  }

  async function iniciarDictado() {
    if (texto.disabled) return;
    if (grabando) { detenerDictado(); return; }

    const Reconocimiento = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!Reconocimiento) {
      const msg = t("Tu navegador no soporta dictado por voz (Web Speech API).");
      ponerEstado(msg);
      if (typeof mostrarToast === "function") mostrarToast(msg, "error", 5000);
      return;
    }

    const elegido = leerGuardado();
    try {
      await probarPermisoYDispositivo(elegido);
    } catch (e) {
      const msg = mensajeErrorAudio(e && e.name);
      ponerEstado(msg);
      if (typeof mostrarToast === "function") mostrarToast(msg, "error", 5000);
      return;
    }

    const ini = typeof texto.selectionStart === "number" ? texto.selectionStart : texto.value.length;
    const fin = typeof texto.selectionEnd === "number" ? texto.selectionEnd : ini;
    baseAntes = texto.value.slice(0, ini);
    baseDespues = texto.value.slice(fin);
    confirmado = "";
    interino = "";
    parandoManual = false;

    rec = new Reconocimiento();
    rec.lang = (document.documentElement.lang || "es").toLowerCase().startsWith("en") ? "en-US" : "es-ES";
    rec.continuous = true;
    rec.interimResults = true;

    rec.onresult = e => {
      let finales = "";
      let provisional = "";
      for (let i = 0; i < e.results.length; i++) {
        const r = e.results[i];
        const txt = (r[0] && r[0].transcript) || "";
        if (r.isFinal) finales += (finales && !/\s$/.test(finales) ? " " : "") + txt.trim();
        else provisional += (provisional && !/\s$/.test(provisional) ? " " : "") + txt.trim();
      }
      confirmado = finales;
      interino = provisional;
      const combinado = [confirmado, interino].filter(Boolean).join(" ");
      pintarEnTextarea(combinado);
    };

    rec.onerror = e => {
      const err = e && e.error;
      if (err === "aborted" && parandoManual) return;
      const msg = mensajeErrorAudio(err);
      ponerEstado(msg);
      if (typeof mostrarToast === "function") mostrarToast(msg, "error", 5000);
    };

    rec.onend = () => {
      const finalTotal = [confirmado, interino].filter(Boolean).join(" ");
      if (finalTotal) pintarEnTextarea(finalTotal);
      rec = null;
      parandoManual = false;
      actualizarBoton(false);
      if (estado && estado.textContent === t("Escuchando…")) ponerEstado("");
    };

    try {
      actualizarBoton(true);
      ponerEstado(t("Escuchando…"));
      rec.start();
      texto.focus();
    } catch {
      rec = null;
      actualizarBoton(false);
      const msg = t("No se pudo iniciar el dictado.");
      ponerEstado(msg);
      if (typeof mostrarToast === "function") mostrarToast(msg, "error", 5000);
    }
  }

  btnDictar.onclick = () => iniciarDictado();
  btnMenu.onclick = e => { e.stopPropagation(); abrirPopover(); };
  if (btnRefrescar) btnRefrescar.onclick = () => cargarDispositivos(true);

  select.addEventListener("change", () => {
    guardarMic(select.value);
    ponerEstado(t("Micrófono guardado"));
  });

  if (navigator.mediaDevices && navigator.mediaDevices.addEventListener) {
    navigator.mediaDevices.addEventListener("devicechange", () => cargarDispositivos(false));
  }

  document.addEventListener("click", e => {
    if (!popover.hidden && !e.target.closest(".dictar-grupo")) abrirPopover(false);
  });

  document.addEventListener("keydown", e => {
    if (e.key !== "Escape") return;
    if (!popover.hidden) {
      e.stopPropagation();
      abrirPopover(false);
    } else if (grabando) {
      e.stopPropagation();
      detenerDictado();
    }
  }, true);
})();
