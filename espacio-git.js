// Espacios Git: la conversación trabaja en su propia rama (worktree aparte). Aquí se crea el espacio, se revisan
// los cambios y se entregan: commit y PR solo cuando el usuario los aprueba. Contrato en docs/espacios-git.md.
// Usa globales de app.js: CONV, get, post, mostrarToast, filaArchivoCambio, contenedorDiff, resumenCambios.
(function () {
  const raiz = document.getElementById("espacio-git");
  if (!raiz) return;
  let actual = null;          // vista del servidor o null
  let abierto = false;        // panel desplegado
  let pidiendo = 0;
  const reducido = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

  function el(tag, props = {}, ...hijos) {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(props)) {
      if (k === "class") e.className = v;
      else if (k === "dataset") Object.assign(e.dataset, v);
      else if (k in e && typeof v !== "string") e[k] = v;
      else e.setAttribute(k, v);
    }
    e.append(...hijos.filter(h => h != null && h !== false));
    return e;
  }
  function boton(texto, clase, hacer, extra = {}) {
    const b = el("button", { type: "button", class: clase, ...extra }, texto);
    b.onclick = hacer;
    return b;
  }
  async function ocupado(btn, texto, hacer) {
    const antes = btn.textContent;
    btn.setAttribute("aria-busy", "true");
    btn.disabled = true;
    btn.textContent = texto;
    try { return await hacer(); }
    catch (e) { mostrarToast(e.message, "error", 7000); return null; }
    finally {
      btn.removeAttribute("aria-busy");
      if (btn.isConnected) { btn.disabled = false; btn.textContent = antes; }
    }
  }
  function mostrar(visible) {
    if (visible === !raiz.hidden) return;
    if (visible) {
      raiz.hidden = false;
      if (!reducido()) raiz.classList.add("entrando");
      setTimeout(() => raiz.classList.remove("entrando"), 260);
    } else {
      raiz.hidden = true;
    }
  }

  async function refrescar() {
    const conv = CONV, turno = ++pidiendo;
    if (!conv) { actual = null; pintar(); return; }
    try {
      const d = await get("/espacio-git?" + new URLSearchParams({ conv }));
      if (turno !== pidiendo || conv !== CONV) return;
      actual = d.espacio;
    } catch {
      if (turno !== pidiendo) return;
      actual = null;
    }
    pintar();
  }

  function pintar() {
    if (raiz.querySelector(".eg-crear") && !actual) return;     // formulario de crear abierto
    raiz.replaceChildren();
    if (!actual) { mostrar(false); return; }
    const e = actual;
    const cambios = e.cambios || [], commits = e.commits || [];
    raiz.dataset.estado = !e.existe ? "perdido" : e.pr_url ? "entregado" : cambios.length ? "cambios" : commits.length ? "listo" : "limpio";
    const resumen = !e.existe ? "La carpeta del espacio ya no existe"
      : [cambios.length ? resumenCambios(cambios) + " sin commit" : "Sin cambios pendientes",
         commits.length ? commits.length + (commits.length === 1 ? " commit" : " commits") : null].filter(Boolean).join(" · ");
    const abrir = boton(abierto ? "Ocultar" : "Revisar y entregar", "eg-abrir", () => { abierto = !abierto; pintar(); },
      { "aria-expanded": String(abierto), "aria-controls": "eg-panel" });
    const barra = el("div", { class: "eg-barra" },
      el("span", { class: "eg-icono", "aria-hidden": "true" }, "⎇"),
      el("div", { class: "eg-textos" },
        el("span", { class: "eg-etiqueta" }, "Rama de esta conversación"),
        el("code", { class: "eg-rama", title: e.ruta }, e.rama)),
      el("span", { class: "eg-resumen", role: "status" }, resumen),
      e.pr_url ? el("a", { class: "eg-pr-enlace", href: e.pr_url, target: "_blank", rel: "noopener noreferrer" }, "Ver PR ↗") : null,
      abrir);
    raiz.append(barra);
    if (abierto) raiz.append(panel(e, cambios, commits));
    mostrar(true);
  }

  function seccion(titulo, ...hijos) {
    return el("section", { class: "eg-seccion" }, el("h4", {}, titulo), ...hijos);
  }

  function panel(e, cambios, commits) {
    const p = el("div", { class: "eg-panel", id: "eg-panel" });
    if (!reducido()) p.classList.add("entrando");
    if (e.sucio_al_crear) p.append(el("p", { class: "aj-aviso" }, "Cuando se creó la rama tenías cambios sin commit en el repo: esos cambios no están en esta rama."));
    if (e.error) p.append(el("p", { class: "aj-aviso", role: "alert" }, e.error));
    if (!e.existe) {
      p.append(el("p", { class: "aj-aviso", role: "alert" }, "La carpeta de la rama se borró del disco. Cierra el espacio para seguir en esta conversación; la rama sigue en el repo."));
      p.append(cerrarBloque(e, 0));
      return p;
    }
    // 1. Cambios
    const vista = contenedorDiff();
    const lista = el("div", { class: "archivos-cambio" });
    const TIPOS = { enlace: "enlace simbólico", repo: "repo anidado: no se puede hacer commit" };
    for (const { ruta, estado, tipo } of cambios) {
      const fila = filaArchivoCambio(ruta, estado,
        () => get("/espacio-git/diff?" + new URLSearchParams({ conv: CONV, ruta })), vista);
      if (TIPOS[tipo]) {
        fila.dataset.tipo = tipo;
        fila.querySelector(".archivo-ruta").after(el("span", { class: "eg-tipo" }, TIPOS[tipo]));
      }
      lista.append(fila);
    }
    const ocultos = (e.cambios_total || 0) - cambios.length;
    p.append(seccion("Cambios sin commit",
      cambios.length ? lista : el("p", { class: "eg-vacio" }, "Las IAs aún no han cambiado nada en esta rama. Pídeles la tarea en el chat."),
      ocultos > 0 ? el("p", { class: "aj-aviso" }, `Y ${ocultos} archivos más que no caben en la lista. El commit los incluirá: revísalos con Git.`) : null,
      vista));
    // 2. Commit
    const mensaje = el("textarea", { id: "eg-mensaje", rows: "2", maxlength: "5000",
      placeholder: "Describe el cambio, p. ej. «Arregla el login con Google»", "aria-label": "Mensaje del commit" });
    const hacerCommit = boton("Hacer commit", "btn-primario", () => ocupado(hacerCommit, "Haciendo commit…", async () => {
      const r = await post("/espacio-git/commit", { conv: CONV, mensaje: mensaje.value, huella: e.huella });
      actual = r.espacio;
      mostrarToast("Commit " + r.sha.slice(0, 7) + " hecho en " + actual.rama, "ok");
      pintar();
    }));
    const actualizarBoton = () => { hacerCommit.disabled = !cambios.length || !mensaje.value.trim(); };
    mensaje.addEventListener("input", actualizarBoton);
    mensaje.addEventListener("keydown", ev => { if (ev.key === "Enter" && (ev.ctrlKey || ev.metaKey) && !hacerCommit.disabled) hacerCommit.click(); });
    actualizarBoton();
    p.append(seccion("Commit", el("p", { class: "eg-ayuda" }, "Se incluyen todos los cambios de la lista. Lo firma tu usuario de Git."),
      el("div", { class: "eg-fila" }, mensaje, hacerCommit)));
    // 3. Historial de la rama
    if (commits.length) {
      p.append(seccion("Commits de la rama",
        el("ol", { class: "eg-commits" }, ...commits.map(c => el("li", {}, el("code", {}, c.sha.slice(0, 7)), " ", c.titulo)))));
    }
    // 4. Entrega
    p.append(entregaBloque(e, commits));
    // 5. Cerrar
    p.append(cerrarBloque(e, cambios.length));
    return p;
  }

  function entregaBloque(e, commits) {
    const caja = seccion("Entregar");
    if (e.pr_url) {
      caja.append(el("p", { class: "eg-ok" }, "✓ PR abierto: ", el("a", { href: e.pr_url, target: "_blank", rel: "noopener noreferrer" }, e.pr_url)),
        el("p", { class: "eg-ayuda" }, "Si haces más commits, vuelve a subir la rama para actualizar el PR."));
    }
    if (!e.remoto) {
      caja.append(el("p", { class: "eg-ayuda" }, "El repo no tiene un remoto «origin». Puedes fusionar la rama a mano: ", el("code", {}, "git merge " + e.rama)));
      return caja;
    }
    const titulo = el("input", { id: "eg-titulo", maxlength: "300", value: commits[0]?.titulo || "", "aria-label": "Título del PR", placeholder: "Título del PR" });
    const cuerpo = el("textarea", { id: "eg-cuerpo", rows: "3", maxlength: "20000", "aria-label": "Descripción del PR", placeholder: "Descripción (opcional)" });
    const destino = el("p", { class: "eg-ayuda" }, "Remoto: ", el("code", {}, e.remoto.url), e.gh ? "" : " · sin «gh»: te daré el enlace para abrir el PR");
    const confirmar = el("div", { class: "eg-confirmar", hidden: true, role: "group", "aria-label": "Confirmar subida" });
    const subir = boton(e.pr_url ? "Volver a subir la rama" : "Subir rama y abrir PR", "btn-primario", () => {
      confirmar.hidden = false;
      subir.hidden = true;
      confirmar.querySelector("button")?.focus();
    }, { disabled: !commits.length });
    if (!commits.length) caja.append(el("p", { class: "eg-ayuda" }, "Haz al menos un commit para poder subir la rama."));
    const si = boton("Sí, subir", "btn-primario", () => ocupado(si, "Subiendo…", async () => {
      const r = await post("/espacio-git/pr", { conv: CONV, titulo: titulo.value, cuerpo: cuerpo.value });
      actual = r.espacio;
      mostrarToast(r.aviso || "PR abierto", r.aviso ? "aviso" : "ok", 8000);
      pintar();
    }));
    const no = boton("Cancelar", "btn-secundario", () => { confirmar.hidden = true; subir.hidden = false; subir.focus(); });
    confirmar.append(el("p", {}, "Se subirá la rama ", el("code", {}, e.rama), " a ", el("code", {}, e.remoto.url),
      e.pr_url ? "." : " y se abrirá un PR. El código queda publicado en ese servidor."), el("div", { class: "eg-botones" }, si, no));
    caja.append(destino, el("div", { class: "eg-campos" }, titulo, cuerpo), subir, confirmar);
    return caja;
  }

  function cerrarBloque(e, pendientes) {
    const caja = seccion("Cerrar el espacio");
    const borrar = el("input", { type: "checkbox", id: "eg-borrar-rama" });
    const confirmar = el("div", { class: "eg-confirmar", hidden: true, role: "group", "aria-label": "Confirmar cierre" },
      pendientes ? el("p", { class: "aj-aviso" }, `Hay ${pendientes} ${pendientes === 1 ? "cambio" : "cambios"} sin commit: se perderán.`) : null,
      el("label", { class: "eg-check" }, borrar, " Borrar también la rama ", el("code", {}, e.rama)));
    const cerrar = boton("Cerrar espacio", "btn-secundario", () => { confirmar.hidden = false; cerrar.hidden = true; borrar.focus(); });
    const si = boton("Cerrar", "btn-peligro", () => ocupado(si, "Cerrando…", async () => {
      await post("/espacio-git/cerrar", { conv: CONV, borrar_rama: borrar.checked });
      actual = null;
      abierto = false;
      mostrarToast(borrar.checked ? "Espacio cerrado y rama borrada" : "Espacio cerrado. La rama sigue en el repo.", "ok");
      pintar();
    }));
    const no = boton("Cancelar", "btn-secundario", () => { confirmar.hidden = true; cerrar.hidden = false; cerrar.focus(); });
    confirmar.append(el("div", { class: "eg-botones" }, si, no));
    caja.append(el("p", { class: "eg-ayuda" }, "Quita la carpeta de la rama. Las IAs vuelven a trabajar en la carpeta normal."), cerrar, confirmar);
    return caja;
  }

  function abrirCrear() {
    if (!CONV) { mostrarToast("Escribe un mensaje primero para iniciar la conversación.", "aviso"); return; }
    if (actual) { abierto = true; pintar(); raiz.querySelector(".eg-abrir")?.focus(); return; }
    raiz.replaceChildren();
    const proyecto = el("input", { id: "eg-proyecto", placeholder: "Ej. proyectos/mi-app", autocomplete: "off",
      value: document.getElementById("proyecto-n")?.value || "", "aria-describedby": "eg-crear-ayuda" });
    const nombre = el("input", { id: "eg-nombre", placeholder: "Opcional: nombre de la tarea", maxlength: "80", autocomplete: "off" });
    const crear = boton("Crear rama", "btn-primario", () => ocupado(crear, "Creando…", async () => {
      const r = await post("/espacio-git", { conv: CONV, proyecto: proyecto.value.trim(), nombre: nombre.value.trim() });
      actual = r.espacio;
      abierto = false;
      raiz.replaceChildren();
      mostrarToast("Las IAs trabajarán en la rama " + actual.rama, "ok");
      pintar();
    }));
    const cancelar = boton("Cancelar", "btn-secundario", () => { raiz.replaceChildren(); pintar(); });
    const form = el("form", { class: "eg-crear" },
      el("div", { class: "eg-barra" }, el("span", { class: "eg-icono", "aria-hidden": "true" }, "⎇"),
        el("div", { class: "eg-textos" }, el("span", { class: "eg-etiqueta" }, "Nueva rama para esta conversación"),
          el("span", { class: "eg-ayuda", id: "eg-crear-ayuda" }, "Carpeta de un repo Git dentro de la carpeta de trabajo. Tu copia no se toca: commit y PR solo cuando los apruebes."))),
      el("div", { class: "eg-fila" },
        el("label", { class: "eg-campo" }, el("span", {}, "Carpeta del repo"), proyecto),
        el("label", { class: "eg-campo" }, el("span", {}, "Tarea"), nombre),
        el("div", { class: "eg-botones" }, crear, cancelar)));
    form.addEventListener("submit", ev => { ev.preventDefault(); crear.click(); });
    form.addEventListener("keydown", ev => { if (ev.key === "Escape") cancelar.click(); });
    raiz.append(form);
    mostrar(true);
    proyecto.focus();
  }

  document.addEventListener("parley:conv", () => { abierto = false; raiz.replaceChildren(); refrescar(); });
  document.addEventListener("parley:ronda-fin", ev => { if (ev.detail?.conv === CONV) refrescar(); });
  window.espacioGit = { refrescar, abrirCrear, get actual() { return actual; } };
  refrescar();
})();
