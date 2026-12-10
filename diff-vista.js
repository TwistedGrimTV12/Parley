// Vista de diferencias por líneas (Mejor de N y Espacios Git). Sin dependencias: se calcula en el navegador.
// window.vistaDiff(d) recibe la respuesta del servidor ({antes, despues} o {binario, tamano_antes, tamano_despues})
// y devuelve un elemento listo para insertar.
(function () {
  const CONTEXTO = 3;          // líneas sin cambios que se ven alrededor de cada cambio
  const MAX_CELDAS = 4e6;      // por encima, el tramo central se muestra como «todo cambió»

  function lineas(texto) {
    if (!texto) return [];
    const l = texto.split("\n");
    if (l[l.length - 1] === "") l.pop();
    return l;
  }

  // Operaciones [{tipo: "=", "-", "+", a, b, texto}] con números de línea de antes (a) y después (b).
  function operaciones(antes, despues) {
    const A = lineas(antes), B = lineas(despues);
    let ini = 0;
    while (ini < A.length && ini < B.length && A[ini] === B[ini]) ini++;
    let finA = A.length, finB = B.length;
    while (finA > ini && finB > ini && A[finA - 1] === B[finB - 1]) { finA--; finB--; }
    const ops = [];
    for (let i = 0; i < ini; i++) ops.push({ tipo: "=", a: i + 1, b: i + 1, texto: A[i] });
    const n = finA - ini, m = finB - ini;
    if (n * m > MAX_CELDAS) {
      for (let i = ini; i < finA; i++) ops.push({ tipo: "-", a: i + 1, texto: A[i] });
      for (let j = ini; j < finB; j++) ops.push({ tipo: "+", b: j + 1, texto: B[j] });
    } else if (n || m) {
      // LCS clásico sobre el tramo central (Uint32 para no reservar objetos)
      const ancho = m + 1, t = new Uint32Array((n + 1) * ancho);
      for (let i = n - 1; i >= 0; i--) {
        for (let j = m - 1; j >= 0; j--) {
          t[i * ancho + j] = A[ini + i] === B[ini + j] ? t[(i + 1) * ancho + j + 1] + 1
            : Math.max(t[(i + 1) * ancho + j], t[i * ancho + j + 1]);
        }
      }
      let i = 0, j = 0;
      while (i < n || j < m) {
        if (i < n && j < m && A[ini + i] === B[ini + j]) {
          ops.push({ tipo: "=", a: ini + i + 1, b: ini + j + 1, texto: A[ini + i] }); i++; j++;
        } else if (j < m && (i === n || t[i * ancho + j + 1] >= t[(i + 1) * ancho + j])) {
          ops.push({ tipo: "+", b: ini + j + 1, texto: B[ini + j] }); j++;
        } else {
          ops.push({ tipo: "-", a: ini + i + 1, texto: A[ini + i] }); i++;
        }
      }
    }
    const desfase = finB - finA;
    for (let i = finA; i < A.length; i++) ops.push({ tipo: "=", a: i + 1, b: i + 1 + desfase, texto: A[i] });
    return ops;
  }

  function fila(op) {
    const f = document.createElement("div");
    f.className = "dv-linea " + (op.tipo === "+" ? "dv-mas" : op.tipo === "-" ? "dv-menos" : "dv-igual");
    const na = document.createElement("span"); na.className = "dv-num"; na.textContent = op.a ?? "";
    const nb = document.createElement("span"); nb.className = "dv-num"; nb.textContent = op.b ?? "";
    const signo = document.createElement("span"); signo.className = "dv-signo"; signo.textContent = op.tipo === "=" ? " " : op.tipo === "+" ? "+" : "−";
    const txt = document.createElement("span"); txt.className = "dv-texto"; txt.textContent = op.texto || " ";
    f.append(na, nb, signo, txt);
    return f;
  }

  function tamano(bytes) {
    if (!bytes) return "0 B";
    if (bytes < 1024) return bytes + " B";
    if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1).replace(".0", "") + " KB";
    return (bytes / 1024 / 1024).toFixed(1).replace(".0", "") + " MB";
  }

  window.vistaDiff = function (d) {
    const caja = document.createElement("div");
    caja.className = "dv";
    if (d.binario) {
      caja.classList.add("dv-binario");
      const p = document.createElement("p");
      p.textContent = "No se puede revisar el contenido (binario, no es texto UTF-8 o pasa de 200 KB). Si lo aplicas, el cambio se incluirá igual.";
      const t = document.createElement("p");
      t.className = "dv-tamanos";
      t.textContent = `Antes: ${tamano(d.tamano_antes)} → Después: ${tamano(d.tamano_despues)}`;
      caja.append(p, t);
      return caja;
    }
    if (d.aviso) {
      const a = document.createElement("p");
      a.className = "dv-aviso";
      a.textContent = d.aviso;
      caja.append(a);
    }
    const ops = operaciones(d.antes || "", d.despues || "");
    const mas = ops.filter(o => o.tipo === "+").length, menos = ops.filter(o => o.tipo === "-").length;
    const resumen = document.createElement("p");
    resumen.className = "dv-resumen";
    resumen.innerHTML = `<span class="dv-r-mas"></span> <span class="dv-r-menos"></span>`;
    resumen.children[0].textContent = "+" + mas;
    resumen.children[1].textContent = "−" + menos;
    resumen.setAttribute("aria-label", `${mas} líneas añadidas, ${menos} quitadas`);
    const cuerpo = document.createElement("div");
    cuerpo.className = "dv-cuerpo";
    cuerpo.setAttribute("role", "region");
    cuerpo.setAttribute("aria-label", "Diferencias");
    cuerpo.tabIndex = 0;
    if (!mas && !menos) {
      const p = document.createElement("p");
      p.className = "dv-vacio";
      p.textContent = "Mismo contenido (solo cambió el modo o el final de línea).";
      cuerpo.append(p);
    }
    // muestra los cambios con CONTEXTO líneas alrededor; el resto se pliega en un botón
    const visible = ops.map(() => false);
    ops.forEach((o, i) => {
      if (o.tipo !== "=") for (let k = Math.max(0, i - CONTEXTO); k <= Math.min(ops.length - 1, i + CONTEXTO); k++) visible[k] = true;
    });
    let i = 0;
    while (i < ops.length) {
      if (visible[i] || (!mas && !menos)) { cuerpo.append(fila(ops[i])); i++; continue; }
      let j = i;
      while (j < ops.length && !visible[j]) j++;
      const tramo = ops.slice(i, j);
      const pliegue = document.createElement("button");
      pliegue.type = "button";
      pliegue.className = "dv-pliegue";
      pliegue.textContent = `⋯ ${tramo.length} ${tramo.length === 1 ? "línea" : "líneas"} sin cambios`;
      pliegue.onclick = () => pliegue.replaceWith(...tramo.map(fila));
      cuerpo.append(pliegue);
      i = j;
    }
    caja.append(resumen, cuerpo);
    return caja;
  };
  window.vistaDiff.operaciones = operaciones;
  window.vistaDiff.tamano = tamano;
})();
