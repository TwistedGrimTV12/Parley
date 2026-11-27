// Panel lateral de Documentos (Artifacts): tarjetas en la burbuja + vista previa, texto y cambios (diff).
(() => {
  const panel = document.getElementById("panel-doc");
  const cuerpo = document.getElementById("doc-cuerpo");
  const titulo = document.getElementById("doc-titulo");
  const estado = document.getElementById("doc-estado");
  const descargar = document.getElementById("doc-descargar");
  const pestanas = [...panel.querySelectorAll("[data-doc-vista]")];
  let actual = null, datos = null, vista = "previa", peticion = 0;

  const ICONOS = { creado: "🆕", modificado: "✏️", adjunto: "📎" };
  const q = o => Object.entries(o).filter(([, v]) => v).map(([k, v]) => k + "=" + encodeURIComponent(v)).join("&");
  const crudo = ruta => "/documento/crudo?" + q({ ruta });

  function tarjeta(d) {
    const a = document.createElement("button");
    a.type = "button"; a.className = "doc-tarjeta"; a.title = "Abrir en el panel";
    const ico = document.createElement("span"); ico.className = "archivo-icono"; ico.textContent = iconoArchivo(d.nombre);
    const info = document.createElement("span"); info.className = "doc-info";
    const n = document.createElement("span"); n.className = "doc-nombre"; n.textContent = d.nombre;
    const m = document.createElement("span"); m.className = "doc-meta";
    const partes = [ICONOS[d.estado] + " " + d.estado];
    if (d.mas != null) partes.push(`+${d.mas} −${d.menos || 0}`);
    partes.push(fmtBytes(d.tamano));
    m.textContent = partes.join(" · ");
    info.append(n, m);
    const dl = document.createElement("a");
    dl.className = "doc-dl"; dl.title = "Descargar"; dl.textContent = "⬇";
    dl.href = "/documento/descargar?" + q({ ruta: d.ruta }); dl.download = d.nombre;
    dl.onclick = e => e.stopPropagation();
    a.append(ico, info, dl);
    a.onclick = () => abrir(d);
    return a;
  }

  window.ponerDocumentosEn = (caja, lista) => {
    (lista || []).forEach(d => caja.append(tarjeta(d)));
    caja.hidden = !caja.children.length;
  };

  function numerado(texto) {
    const pre = document.createElement("pre"); pre.className = "doc-codigo";
    const lineas = texto.split("\n");
    pre.style.setProperty("--digitos", String(String(lineas.length).length));
    lineas.forEach((l, i) => {
      const f = document.createElement("span"); f.className = "doc-linea";
      const nn = document.createElement("span"); nn.className = "doc-nlinea"; nn.textContent = i + 1;
      const t = document.createElement("span"); t.textContent = l || " ";
      f.append(nn, t); pre.append(f);
    });
    return pre;
  }

  function pintar() {
    cuerpo.replaceChildren();
    pestanas.forEach(p => p.classList.toggle("activa", p.dataset.docVista === vista));
    if (!datos) return;
    const d = datos;
    if (vista === "previa") {
      if (d.vista_tipo === "pdf" || d.vista_tipo === "html") {
        const f = document.createElement("iframe"); f.className = "doc-iframe"; f.src = crudo(d.ruta);
        if (d.vista_tipo === "html") f.setAttribute("sandbox", "");
        cuerpo.append(f);
      } else if (d.vista_tipo === "imagen" || d.vista_tipo === "svg") {
        const i = document.createElement("img"); i.className = "doc-imagen"; i.src = crudo(d.ruta); cuerpo.append(i);
      } else if (d.vista_tipo === "markdown") {
        const c = document.createElement("div"); c.className = "md doc-md"; c.innerHTML = markdown(d.texto || ""); cuerpo.append(c);
      } else if (d.vista_tipo === "html_doc") {
        const c = document.createElement("div"); c.className = "doc-office"; c.innerHTML = d.html_render; cuerpo.append(c);
      } else if (d.vista_tipo === "codigo") {
        cuerpo.append(numerado(d.texto || ""));
      } else {
        const v = document.createElement("p"); v.className = "doc-vacio";
        v.textContent = "No hay vista previa de este tipo de archivo. Puedes descargarlo con el botón ⬇.";
        cuerpo.append(v);
      }
    } else if (vista === "texto") {
      if (d.texto == null) {
        const v = document.createElement("p"); v.className = "doc-vacio"; v.textContent = "Este archivo no es de texto."; cuerpo.append(v);
      } else cuerpo.append(numerado(d.texto));
    } else {
      const df = d.diff;
      if (!df || !df.tiene_diff) {
        const v = document.createElement("p"); v.className = "doc-vacio";
        v.textContent = df ? "Sin cambios de texto." : "No hay versión anterior para comparar (archivo nuevo o demasiado grande).";
        cuerpo.append(v);
      } else {
        const pre = document.createElement("pre"); pre.className = "doc-diff";
        df.lineas.forEach(l => {
          const s = document.createElement("span");
          s.className = "doc-dl-" + (l.startsWith("+++") || l.startsWith("---") ? "cab" : l[0] === "+" ? "mas" : l[0] === "-" ? "menos" : l[0] === "@" ? "hunk" : "ctx");
          s.textContent = l || " "; pre.append(s);
        });
        cuerpo.append(pre);
      }
    }
  }

  function elegirVista(v) { vista = v; pintar(); }
  pestanas.forEach(p => p.onclick = () => elegirVista(p.dataset.docVista));

  async function abrir(d) {
    actual = d; datos = null; vista = "previa";
    const mi = ++peticion;
    titulo.textContent = d.nombre; titulo.title = d.ruta;
    estado.textContent = (ICONOS[d.estado] || "📄") + " " + (d.estado || "archivo") + (d.mas != null ? `  +${d.mas} −${d.menos || 0}` : "");
    descargar.href = "/documento/descargar?" + q({ ruta: d.ruta }); descargar.download = d.nombre;
    pestanas.find(p => p.dataset.docVista === "cambios").hidden = d.estado !== "modificado";
    panel.hidden = false; document.body.classList.add("con-panel");
    cuerpo.textContent = "Cargando…";
    try {
      const r = await fetch("/documento?" + q({ ruta: d.ruta, version: d.version, antes: d.antes }), { headers: CLAVE });
      const j = await r.json();
      if (mi !== peticion) return;
      if (!r.ok) throw new Error(j.error || "No se pudo abrir.");
      datos = j;
      pintar();
    } catch (e) {
      if (mi !== peticion) return;
      cuerpo.textContent = "⚠️ " + e.message;
    }
  }

  function cerrar() {
    peticion++; panel.hidden = true; document.body.classList.remove("con-panel"); actual = null; datos = null;
    cuerpo.replaceChildren();
  }
  document.getElementById("doc-cerrar").onclick = cerrar;
  const hayModalEncima = () => ["panel-historial", "panel-ajustes", "paleta", "cuotas"]
    .some(id => { const el = document.getElementById(id); return el && !el.hidden; });
  document.addEventListener("keydown", e => {
    if (e.key === "Escape" && !e.ctrlKey && !e.altKey && !e.metaKey && !panel.hidden && !hayModalEncima()) {
      e.preventDefault();
      e.stopImmediatePropagation();
      cerrar();
    }
  });

  // Redimensionar arrastrando el borde izquierdo.
  const asa = document.getElementById("doc-asa");
  const ANCHO_MIN = 320;
  const guardado = parseInt(localStorage.getItem("ancho-doc") || "", 10);
  const fijarAncho = px => document.documentElement.style.setProperty("--ancho-doc", Math.max(ANCHO_MIN, Math.min(px, window.innerWidth - 360)) + "px");
  if (guardado) fijarAncho(guardado);
  asa.addEventListener("pointerdown", e => {
    e.preventDefault(); asa.setPointerCapture(e.pointerId);
    const mover = ev => fijarAncho(window.innerWidth - ev.clientX);
    const soltar = () => {
      asa.removeEventListener("pointermove", mover); asa.removeEventListener("pointerup", soltar);
      try { localStorage.setItem("ancho-doc", parseInt(getComputedStyle(document.documentElement).getPropertyValue("--ancho-doc"), 10)); } catch {}
    };
    asa.addEventListener("pointermove", mover); asa.addEventListener("pointerup", soltar);
  });
  window.abrirDocumento = abrir;
  window.cerrarPanelDocumentos = cerrar;
})();
