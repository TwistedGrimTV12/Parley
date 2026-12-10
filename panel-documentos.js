// Panel lateral de Documentos (Artifacts): tarjetas en la burbuja + vista previa, texto y cambios (diff).
(() => {
  const panel = document.getElementById("panel-doc");
  const cuerpo = document.getElementById("doc-cuerpo");
  const icono = document.getElementById("doc-icono");
  const titulo = document.getElementById("doc-titulo");
  const estado = document.getElementById("doc-estado");
  const copiarBtn = document.getElementById("doc-copiar");
  const descargar = document.getElementById("doc-descargar");
  const cerrarBtn = document.getElementById("doc-cerrar");
  const deltas = document.getElementById("doc-deltas");
  const pieMeta = document.getElementById("doc-pie-meta");
  const t = (es, vars) => (window.t ? window.t(es, vars) : es);
  const pieCopiar = document.getElementById("doc-pie-copiar");
  const pieDescargar = document.getElementById("doc-pie-descargar");
  const pestanas = [...panel.querySelectorAll("[data-doc-vista]")];

  let actual = null, datos = null, vista = "previa", peticion = 0;
  let cambioManualVista = false, ultimoFoco = null, timerCopia = null;

  const ESTADOS = { creado: () => t("Creado"), modificado: () => t("Modificado"), adjunto: () => t("Adjunto") };
  const EXT_CODIGO = new Set([
    "js", "mjs", "cjs", "ts", "tsx", "jsx", "py", "rb", "go", "rs", "java", "kt", "c", "h",
    "cpp", "hpp", "cs", "php", "sh", "bash", "zsh", "sql", "json", "yaml", "yml", "toml",
    "xml", "html", "htm", "css", "scss", "vue", "svelte", "ini", "conf", "env",
  ]);
  const EXT_TABLA = new Set(["csv", "tsv", "xls", "xlsx", "ods"]);
  const EXT_IMG = new Set(["png", "jpg", "jpeg", "gif", "webp", "svg", "bmp", "ico", "avif"]);

  const q = o => Object.entries(o).filter(([, v]) => v).map(([k, v]) => k + "=" + encodeURIComponent(v)).join("&");
  const crudo = ruta => "/documento/crudo?" + q({ ruta });
  const enlaceDescarga = ruta => "/documento/descargar?" + q({ ruta });
  const tamanoLegible = b => (b == null ? "" : typeof fmtBytes === "function" ? fmtBytes(b) : b + " B");
  const extDe = nombre => ((nombre || "").split(".").pop() || "").toLowerCase();

  function tipoIcono(d) {
    if (d.estado === "modificado") return "diff";
    const ext = extDe(d.nombre || d.ruta);
    if (ext === "pdf") return "pdf";
    if (EXT_IMG.has(ext)) return "imagen";
    if (EXT_TABLA.has(ext)) return "tabla";
    if (ext === "md" || ext === "markdown") return "markdown";
    if (EXT_CODIGO.has(ext)) return "code";
    return "archivo";
  }

  function svgIcono(tipo) {
    const base = '<svg viewBox="0 0 24 24" aria-hidden="true">';
    if (tipo === "diff") {
      return base + '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="9" y1="13" x2="15" y2="13"/><line x1="12" y1="10" x2="12" y2="16"/><line x1="9" y1="18" x2="15" y2="18"/></svg>';
    }
    if (tipo === "code") {
      return base + '<polyline points="16 18 22 12 16 6"/><polyline points="8 6 2 12 8 18"/></svg>';
    }
    if (tipo === "markdown") {
      return base + '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="8" y1="13" x2="16" y2="13"/><line x1="8" y1="17" x2="13" y2="17"/></svg>';
    }
    if (tipo === "pdf") {
      return base + '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><path d="M8 16h2a1.5 1.5 0 0 0 0-3H8v5"/></svg>';
    }
    if (tipo === "imagen") {
      return base + '<rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="8.5" cy="8.5" r="1.5"/><polyline points="21 15 16 10 5 21"/></svg>';
    }
    if (tipo === "tabla") {
      return base + '<rect x="3" y="3" width="18" height="18" rx="2"/><line x1="3" y1="9" x2="21" y2="9"/><line x1="3" y1="15" x2="21" y2="15"/><line x1="9" y1="3" x2="9" y2="21"/></svg>';
    }
    if (tipo === "copiar") {
      return base + '<rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>';
    }
    if (tipo === "check") {
      return base + '<polyline points="20 6 9 17 4 12"/></svg>';
    }
    if (tipo === "descargar") {
      return base + '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>';
    }
    return base + '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/></svg>';
  }

  function crearDeltas(mas, menos, estadoDoc, clase) {
    const caja = document.createElement("span");
    caja.className = clase;
    const spMas = document.createElement("span");
    spMas.className = "doc-mas";
    spMas.textContent = "+" + mas;
    caja.append(spMas);
    if ((menos || 0) > 0 || estadoDoc === "modificado") {
      const spMenos = document.createElement("span");
      spMenos.className = "doc-menos";
      spMenos.textContent = "−" + (menos || 0);
      caja.append(spMenos);
    }
    return caja;
  }

  function marcarTarjetasAbiertas() {
    document.querySelectorAll(".doc-tarjeta").forEach(btn => {
      const esActual = Boolean(
        actual &&
        btn.dataset.docRuta === (actual.ruta || "") &&
        btn.dataset.docVersion === (actual.version || "")
      );
      btn.classList.toggle("abierto", esActual);
      const meta = btn.querySelector(".doc-meta");
      if (meta) {
        const base = meta.dataset.base || meta.textContent || "";
        meta.dataset.base = base;
        meta.textContent = esActual ? base + " · " + t("Abierto en el panel") : base;
      }
    });
  }

  function tarjeta(d) {
    const a = document.createElement("button");
    a.type = "button";
    a.className = "doc-tarjeta";
    a.title = t("Abrir en el panel");
    a.dataset.docRuta = d.ruta || "";
    a.dataset.docVersion = d.version || "";

    const ico = document.createElement("span");
    ico.className = "doc-tarjeta-ico" + (d.estado === "modificado" || d.estado === "creado" ? " es-cambio" : "");
    ico.setAttribute("aria-hidden", "true");
    ico.innerHTML = svgIcono(tipoIcono(d));

    const info = document.createElement("span");
    info.className = "doc-info";
    const n = document.createElement("span");
    n.className = "doc-nombre";
    n.textContent = d.ruta && !d.ruta.startsWith("adjuntos/") ? d.ruta : d.nombre;

    const m = document.createElement("span");
    m.className = "doc-meta";
    const partes = [ESTADOS[d.estado] ? ESTADOS[d.estado]() : d.estado || t("Archivo")];
    if (d.tamano != null) partes.push(tamanoLegible(d.tamano));
    const baseMeta = partes.join(" · ");
    m.dataset.base = baseMeta;
    m.textContent = baseMeta;
    info.append(n, m);

    const der = document.createElement("span");
    der.className = "doc-tarjeta-der";
    if (d.mas != null) {
      der.append(crearDeltas(d.mas, d.menos, d.estado, "doc-tarjeta-deltas"));
    }

    const dl = document.createElement("a");
    dl.className = "doc-dl";
    dl.title = t("Descargar");
    dl.setAttribute("aria-label", t("Descargar"));
    dl.innerHTML = svgIcono("descargar");
    dl.href = enlaceDescarga(d.ruta);
    dl.download = d.nombre;
    dl.onclick = e => e.stopPropagation();

    der.append(dl);
    a.append(ico, info, der);
    a.onclick = () => abrir(d);
    return a;
  }

  window.ponerDocumentosEn = (caja, lista) => {
    (lista || []).forEach(d => caja.append(tarjeta(d)));
    caja.hidden = !caja.children.length;
    marcarTarjetasAbiertas();
  };

  function numerado(texto) {
    const pre = document.createElement("pre");
    pre.className = "doc-codigo";
    const lineas = texto.split("\n");
    pre.style.setProperty("--digitos", String(String(lineas.length).length));
    lineas.forEach((l, i) => {
      const f = document.createElement("span");
      f.className = "doc-linea";
      const nn = document.createElement("span");
      nn.className = "doc-nlinea";
      nn.textContent = i + 1;
      const t = document.createElement("span");
      t.className = "doc-ltxt";
      t.textContent = l || " ";
      f.append(nn, t);
      pre.append(f);
    });
    return pre;
  }

  function renderDiff(df) {
    const card = document.createElement("div");
    card.className = "doc-diff-card";
    let bloque = null;
    let lineaNueva = 1;

    const asegurarBloque = (rango = "", ctx = "") => {
      bloque = document.createElement("div");
      bloque.className = "doc-diff-bloque";
      if (rango) {
        const cab = document.createElement("div");
        cab.className = "doc-diff-hunk";
        const spRango = document.createElement("span");
        spRango.className = "doc-diff-rango";
        spRango.textContent = rango;
        cab.append(spRango);
        if (ctx) {
          const spCtx = document.createElement("span");
          spCtx.className = "doc-diff-ctx";
          spCtx.textContent = ctx;
          cab.append(spCtx);
        }
        bloque.append(cab);
      }
      const cuerpoHunk = document.createElement("div");
      cuerpoHunk.className = "doc-diff-lineas";
      bloque.append(cuerpoHunk);
      card.append(bloque);
      return cuerpoHunk;
    };

    let destino = null;
    df.lineas.forEach(l => {
      if (l.startsWith("--- ") || l.startsWith("+++ ")) return;
      if (l.startsWith("@@")) {
        const m = l.match(/^(@@[^@]+@@)\s*(.*)$/);
        const rango = m ? m[1] : l;
        const ctx = m ? m[2] : "";
        const mNueva = rango.match(/\+(\d+)/);
        lineaNueva = mNueva ? parseInt(mNueva[1], 10) : 1;
        destino = asegurarBloque(rango, ctx);
        return;
      }
      if (l.startsWith("... (diff recortado")) {
        const nota = document.createElement("div");
        nota.className = "doc-diff-nota";
        nota.textContent = l;
        card.append(nota);
        return;
      }
      if (!destino) destino = asegurarBloque();
      const fila = document.createElement("div");
      const num = document.createElement("span");
      num.className = "doc-diff-num";
      const txt = document.createElement("span");
      txt.className = "doc-diff-txt";

      if (l[0] === "+") {
        fila.className = "doc-diff-fila es-mas";
        num.textContent = "+";
        txt.textContent = l.slice(1) || " ";
        lineaNueva++;
      } else if (l[0] === "-") {
        fila.className = "doc-diff-fila es-menos";
        num.textContent = "−";
        txt.textContent = l.slice(1) || " ";
      } else {
        fila.className = "doc-diff-fila es-ctx";
        num.textContent = String(lineaNueva++);
        txt.textContent = (l[0] === " " ? l.slice(1) : l) || " ";
      }
      fila.append(num, txt);
      destino.append(fila);
    });
    return card;
  }

  function textoCopiable() {
    if (!datos) return null;
    if (vista === "cambios") {
      return datos.diff && datos.diff.tiene_diff ? datos.diff.lineas.join("\n") : null;
    }
    return datos.texto != null ? datos.texto : null;
  }

  function actualizarCabeceraYPie() {
    const tieneCopia = textoCopiable() != null;
    if (copiarBtn) copiarBtn.hidden = !tieneCopia;
    if (pieCopiar) pieCopiar.hidden = !tieneCopia;

    if (deltas) {
      deltas.replaceChildren();
      const mas = datos?.diff?.mas ?? actual?.mas;
      const menos = datos?.diff?.menos ?? actual?.menos;
      if (mas != null) {
        const badges = crearDeltas(mas, menos, actual?.estado, "doc-deltas-inner");
        deltas.append(...badges.childNodes);
        deltas.hidden = false;
      } else {
        deltas.hidden = true;
      }
    }

    if (pieMeta) {
      if (!datos) {
        pieMeta.textContent = actual?.ruta || "";
        return;
      }
      const partes = [];
      if (datos.ruta) partes.push(datos.ruta);
      if (datos.texto != null) {
        const nLineas = datos.texto === "" ? 0 : datos.texto.split("\n").length;
        partes.push(nLineas + " " + (nLineas === 1 ? t("línea") : t("líneas")));
      } else if (datos.vista_tipo) {
        partes.push(datos.vista_tipo.toUpperCase());
      }
      if (datos.tamano != null) partes.push(tamanoLegible(datos.tamano));
      pieMeta.textContent = partes.join(" · ");
    }
  }

  function cartaVacia(mensaje) {
    const box = document.createElement("div");
    box.className = "doc-vacio-card";
    const p = document.createElement("p");
    p.className = "doc-vacio";
    p.textContent = mensaje;
    box.append(p);
    return box;
  }

  function pintar() {
    cuerpo.replaceChildren();
    pestanas.forEach(p => {
      const activa = p.dataset.docVista === vista;
      p.classList.toggle("activa", activa);
      p.setAttribute("aria-selected", String(activa));
    });
    actualizarCabeceraYPie();
    if (!datos) return;
    const d = datos;
    if (vista === "previa") {
      if (d.vista_tipo === "pdf" || d.vista_tipo === "html") {
        const f = document.createElement("iframe");
        f.className = "doc-iframe";
        f.src = crudo(d.ruta);
        if (d.vista_tipo === "html") f.setAttribute("sandbox", "");
        cuerpo.append(f);
      } else if (d.vista_tipo === "imagen" || d.vista_tipo === "svg") {
        const card = document.createElement("div");
        card.className = "doc-preview-card es-media";
        const i = document.createElement("img");
        i.className = "doc-imagen";
        i.src = crudo(d.ruta);
        i.alt = d.nombre || "";
        card.append(i);
        cuerpo.append(card);
      } else if (d.vista_tipo === "markdown") {
        const card = document.createElement("div");
        card.className = "doc-preview-card";
        const c = document.createElement("div");
        c.className = "md doc-md";
        if (typeof markdown === "function") c.innerHTML = markdown(d.texto || "");
        else c.textContent = d.texto || "";
        card.append(c);
        cuerpo.append(card);
      } else if (d.vista_tipo === "html_doc") {
        const card = document.createElement("div");
        card.className = "doc-preview-card";
        const c = document.createElement("div");
        c.className = "doc-office";
        c.innerHTML = d.html_render;
        card.append(c);
        cuerpo.append(card);
      } else if (d.vista_tipo === "codigo") {
        const card = document.createElement("div");
        card.className = "doc-codigo-card";
        card.append(numerado(d.texto || ""));
        cuerpo.append(card);
      } else {
        cuerpo.append(cartaVacia(t("No hay vista previa de este tipo de archivo. Puedes descargarlo con el botón inferior.")));
      }
    } else if (vista === "texto") {
      if (d.texto == null) {
        cuerpo.append(cartaVacia(t("Este archivo no es de texto.")));
      } else {
        const card = document.createElement("div");
        card.className = "doc-codigo-card";
        card.append(numerado(d.texto));
        cuerpo.append(card);
      }
    } else {
      const df = d.diff;
      if (!df || !df.tiene_diff) {
        cuerpo.append(cartaVacia(df ? t("Sin cambios de texto.") : t("No hay versión anterior para comparar (archivo nuevo o demasiado grande).")));
      } else {
        cuerpo.append(renderDiff(df));
      }
    }
  }

  function elegirVista(v) {
    cambioManualVista = true;
    vista = v;
    pintar();
  }
  pestanas.forEach(p => { p.onclick = () => elegirVista(p.dataset.docVista); });

  function resetCopiaFeedback() {
    if (timerCopia) { clearTimeout(timerCopia); timerCopia = null; }
    if (copiarBtn) copiarBtn.innerHTML = svgIcono("copiar");
    if (pieCopiar) pieCopiar.textContent = t("Copiar");
  }

  async function copiarActual() {
    const txt = textoCopiable();
    if (txt == null) return;
    let copiado = false;
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(txt);
        copiado = true;
      }
    } catch {}
    if (!copiado) {
      const ta = document.createElement("textarea");
      ta.value = txt;
      ta.setAttribute("readonly", "");
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.append(ta);
      ta.select();
      try { copiado = document.execCommand("copy"); } catch {}
      ta.remove();
    }
    if (copiado) {
      resetCopiaFeedback();
      if (copiarBtn) copiarBtn.innerHTML = svgIcono("check");
      if (pieCopiar) pieCopiar.textContent = t("Copiado");
      timerCopia = setTimeout(resetCopiaFeedback, 1400);
    } else if (typeof mostrarToast === "function") {
      mostrarToast(t("No se pudo copiar al portapapeles"), "aviso", 3000);
    }
  }
  if (copiarBtn) copiarBtn.onclick = copiarActual;
  if (pieCopiar) pieCopiar.onclick = copiarActual;

  async function abrir(d) {
    ultimoFoco = document.activeElement;
    actual = d;
    datos = null;
    cambioManualVista = false;
    vista = d.estado === "modificado" ? "cambios" : "previa";
    const mi = ++peticion;
    resetCopiaFeedback();

    if (icono) {
      const tIco = tipoIcono(d);
      icono.innerHTML = svgIcono(tIco);
      icono.className = "doc-ico" + (d.estado === "modificado" || d.estado === "creado" ? " es-cambio" : "");
    }
    titulo.textContent = d.nombre;
    titulo.title = d.ruta;
    const estadoTxt = ESTADOS[d.estado] ? ESTADOS[d.estado]() : d.estado || t("Archivo");
    estado.textContent = d.ruta && d.ruta !== d.nombre ? `${d.ruta} · ${estadoTxt}` : estadoTxt;

    const urlDl = enlaceDescarga(d.ruta);
    descargar.href = urlDl;
    descargar.download = d.nombre;
    if (pieDescargar) {
      pieDescargar.href = urlDl;
      pieDescargar.download = d.nombre;
    }

    const tabCambios = pestanas.find(p => p.dataset.docVista === "cambios");
    if (tabCambios) tabCambios.hidden = d.estado !== "modificado";

    panel.hidden = false;
    document.body.classList.add("con-panel");
    marcarTarjetasAbiertas();
    pintar();

    const cargando = document.createElement("p");
    cargando.className = "doc-cargando";
    cargando.textContent = t("Cargando…");
    cuerpo.replaceChildren(cargando);

    try {
      const hdrs = typeof CLAVE !== "undefined" ? CLAVE : {};
      const r = await fetch("/documento?" + q({ ruta: d.ruta, version: d.version, antes: d.antes }), { headers: hdrs });
      const j = await r.json().catch(() => null);
      if (mi !== peticion) return;
      if (!r.ok || !j) throw new Error((j && j.error) || t("No se pudo abrir."));
      datos = j;
      if (vista === "cambios" && (!j.diff || !j.diff.tiene_diff) && !cambioManualVista) {
        vista = "previa";
      }
      pintar();
    } catch (e) {
      if (mi !== peticion) return;
      const err = document.createElement("p");
      err.className = "doc-error";
      err.textContent = e.message;
      cuerpo.replaceChildren(err);
    }
  }

  function cerrar(devolverFoco = false) {
    peticion++;
    resetCopiaFeedback();
    panel.hidden = true;
    document.body.classList.remove("con-panel");
    actual = null;
    datos = null;
    marcarTarjetasAbiertas();
    cuerpo.replaceChildren();
    if (devolverFoco && ultimoFoco && ultimoFoco.isConnected) {
      ultimoFoco.focus({ preventScroll: true });
    }
    ultimoFoco = null;
  }
  if (cerrarBtn) cerrarBtn.onclick = () => cerrar(true);

  const hayModalEncima = () => [
    "panel-historial", "panel-ajustes", "paleta", "cuotas",
    "permisos-popover", "skills-popover", "quien-popover", "modelo-popover",
  ].some(id => {
    const el = document.getElementById(id);
    return el && !el.hidden;
  });

  document.addEventListener("keydown", e => {
    if (e.key === "Escape" && !e.ctrlKey && !e.altKey && !e.metaKey && !panel.hidden && !hayModalEncima()) {
      e.preventDefault();
      e.stopImmediatePropagation();
      cerrar(true);
    }
  });

  // Redimensionar arrastrando el borde izquierdo.
  const asa = document.getElementById("doc-asa");
  const ANCHO_MIN = 340;
  let guardado = NaN;
  try { guardado = parseInt(localStorage.getItem("ancho-doc") || "", 10); } catch {}
  const fijarAncho = px => document.documentElement.style.setProperty("--ancho-doc", Math.max(ANCHO_MIN, Math.min(px, window.innerWidth - 360)) + "px");
  if (guardado) fijarAncho(guardado);
  asa.addEventListener("pointerdown", e => {
    e.preventDefault();
    asa.setPointerCapture(e.pointerId);
    panel.classList.add("arrastrando");
    const mover = ev => fijarAncho(window.innerWidth - ev.clientX);
    const soltar = () => {
      panel.classList.remove("arrastrando");
      asa.removeEventListener("pointermove", mover);
      asa.removeEventListener("pointerup", soltar);
      asa.removeEventListener("pointercancel", soltar);
      try { localStorage.setItem("ancho-doc", parseInt(getComputedStyle(document.documentElement).getPropertyValue("--ancho-doc"), 10)); } catch {}
    };
    asa.addEventListener("pointermove", mover);
    asa.addEventListener("pointerup", soltar);
    asa.addEventListener("pointercancel", soltar);
  });

  window.abrirDocumento = abrir;
  window.cerrarPanelDocumentos = () => cerrar(false);
})();
