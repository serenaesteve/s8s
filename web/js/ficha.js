// La ficha de un nodo: sus ajustes (generados desde el catálogo) y lo que entró y salió en la última ejecución.
import { api, h, icono, iconoEl, colocarGota, jsonBonito, copiar, plural, escapar } from "./util.js";

// Python del nodo Código, coloreado (debajo de un textarea transparente)
const PALABRAS = "def|return|if|elif|else|for|while|in|not|and|or|is|None|True|False|try|except|finally|raise|lambda|continue|break|pass|del|with|as|import|from";
const FUNCIONES = "len|str|int|float|bool|list|dict|set|tuple|range|print|sorted|sum|min|max|round|abs|enumerate|zip|any|all|isinstance|numero|fecha|ahora|hoy|json_leer|json_texto|nodo|raiz|techo|suelo";
const RE_PYTHON = new RegExp(`(#[^\\n]*)|([fFrRbB]?(?:"""[\\s\\S]*?"""|'\'\'[\\s\\S]*?'\'\'|"(?:\\\\.|[^"\\\\\\n])*"|'(?:\\\\.|[^'\\\\\\n])*'))|\\b(\\d+(?:\\.\\d+)?)\\b|\\b(${PALABRAS})\\b|\\b(${FUNCIONES})(?=\\s*\\()|\\b(json|items|entrada|indice)\\b`, "g");

export function resaltarPython(texto) {
  let html = "", i = 0;
  for (const m of texto.matchAll(RE_PYTHON)) {
    html += escapar(texto.slice(i, m.index));
    const clase = m[1] ? "c" : m[2] ? "s" : m[3] ? "n" : m[4] ? "k" : m[5] ? "f" : "v";
    html += `<span class="${clase}">${escapar(m[0])}</span>`;
    i = m.index + m[0].length;
  }
  return html + escapar(texto.slice(i)) + "\n";
}

// Rutas de un elemento para el autocompletado: json.cuerpo.importe, json.lista[0].nombre…
function rutas(valor, base, profundidad = 0, salida = []) {
  if (salida.length > 60 || profundidad > 3 || valor == null || typeof valor !== "object") return salida;
  const entradas = Array.isArray(valor) ? (valor.length ? [[0, valor[0]]] : []) : Object.entries(valor);
  for (const [k, v] of entradas) {
    const ruta = Array.isArray(valor) ? `${base}[0]` : /^[A-Za-z_]\w*$/.test(k) ? `${base}.${k}` : `${base}[${JSON.stringify(k)}]`;
    const muestra = v !== null && typeof v === "object" ? (Array.isArray(v) ? `lista · ${v.length}` : "objeto") : JSON.stringify(v);
    salida.push({ texto: ruta, detalle: String(muestra).slice(0, 40), tipo: "campo" });
    rutas(v, ruta, profundidad + 1, salida);
  }
  return salida;
}

const VARIABLES = [
  { texto: "json", detalle: "el elemento que llega", tipo: "variable" },
  { texto: "indice", detalle: "su posición (0, 1, 2…)", tipo: "variable" },
  { texto: "entrada", detalle: "todos los elementos", tipo: "variable" },
  { texto: "flujo.nombre", detalle: "el nombre del flujo", tipo: "variable" },
  { texto: "ejecucion.id", detalle: "el número de la ejecución", tipo: "variable" },
  { texto: "ahora()", detalle: "fecha y hora de Madrid", tipo: "funcion" },
  { texto: "hoy()", detalle: "la fecha de hoy", tipo: "funcion" },
  { texto: "numero(", detalle: "«1.234,50» → 1234.5", tipo: "funcion" },
  { texto: "fecha(", detalle: "texto → fecha", tipo: "funcion" },
  { texto: "len(", detalle: "cuántos hay", tipo: "funcion" },
  { texto: "round(", detalle: "redondear", tipo: "funcion" },
  { texto: "json_texto(", detalle: "a texto JSON", tipo: "funcion" },
];

export class Ficha {
  constructor(contenedor, opciones) {
    this.o = opciones;     // { lienzo, catalogo, recursos(), gancho, alCerrar, alNuevaCredencial, irA }
    this.el = h("aside.ficha.cristal", { "aria-label": "Ajustes del nodo" });
    this.el.hidden = true;
    contenedor.append(this.el);
    this.pestana = "ajustes";
    this.ultimoCampo = null;
    this.salidaVista = 0;
    this.modoDatos = "tabla";
  }

  get lienzo() { return this.o.lienzo; }

  abrir(id) {
    if (this.id !== id) { this.salidaVista = 0; }
    this.id = id;
    this.el.hidden = false;
    this.pintar();
  }

  cerrar() {
    this.id = null;
    this.el.hidden = true;
  }

  refrescar() { if (this.id && !this.el.hidden) this.pintar(); }

  nodo() { return this.lienzo.nodo(this.id); }

  pintar() {
    const n = this.nodo();
    if (!n) return this.cerrar();
    const t = this.lienzo.tipo(n);
    this.el.dataset.familia = t.familia;
    this.el.style.setProperty("--familia", `var(--f-${t.familia})`);
    const nombre = h("input", { value: n.nombre, "aria-label": "Nombre del nodo", maxlength: "60", spellcheck: "false" });
    nombre.addEventListener("change", () => {
      const v = nombre.value.trim();
      if (!v) { nombre.value = n.nombre; return; }
      if (this.lienzo.def.nodos.some((x) => x.id !== n.id && x.nombre === v)) {
        this.o.alAviso?.(`Ya hay un nodo que se llama «${v}».`);
        nombre.value = n.nombre;
        return;
      }
      this.lienzo.cambiarNodo(n.id, { nombre: v });
    });
    const cabeza = h("div.ficha-cabeza",
      h("span.disco", { estilo: `--c: var(--f-${t.familia})`, html: icono(t.icono) }),
      h("div", { estilo: "flex:1;min-width:0" }, nombre, h("small", t.nombre)),
      h("button.boton-icono", { type: "button", "aria-label": t.disparador ? "Ejecutar solo el disparador" : "Ejecutar hasta aquí",
        title: t.disparador ? "Ejecutar solo el disparador" : "Ejecutar hasta aquí (solo lo necesario)", html: icono("hasta"),
        onclick: () => this.o.ejecutarHasta?.(n.id) }),
      h("button.boton-icono", { type: "button", "aria-label": "Cerrar la ficha", html: icono("cerrar"), onclick: () => this.o.alCerrar?.() }));

    const datos = this.o.datosNodo?.(n.id) ?? (n.fijado ? { estado: "bien", fijado: true, entradas: [],
      salidas: n.fijado.map((x) => ({ total: x.length, muestra: x })) } : null);
    const pestanas = h("div.segmentos", { role: "tablist", "aria-label": "Secciones de la ficha" },
      ...[["ajustes", "Ajustes"], ["entrada", "Entrada"], ["salida", "Salida"]].map(([k, texto]) =>
        h("button", { type: "button", role: "tab", "aria-selected": String(this.pestana === k),
                      onclick: () => { this.pestana = k; this.pintar(); } }, texto,
          k !== "ajustes" && datos ? h("span.duracion", ` ${this.totalLado(datos, k)}`) : null)));
    const cuerpo = h("div.ficha-cuerpo", { role: "tabpanel" });
    if (this.pestana === "ajustes") this.pintarAjustes(cuerpo, n, t);
    else this.pintarDatos(cuerpo, n, t, datos, this.pestana);
    this.el.replaceChildren(cabeza, pestanas, cuerpo);
    requestAnimationFrame(() => colocarGota(pestanas));
  }

  totalLado(datos, lado) {
    const grupos = lado === "entrada" ? datos.entradas : datos.salidas;
    return (grupos || []).reduce((a, g) => a + (g.total || 0), 0);
  }

  // ── ajustes ─────────────────────────────────────────────────────────
  actualizar(params, reconstruir = false) {
    const n = this.nodo();
    this.lienzo.cambiarNodo(n.id, { params: { ...n.params, ...params } }, this.historiaPendiente !== false);
    this.historiaPendiente = false;
    if (reconstruir) this.pintar();
  }

  visible(def, valores) {
    if (!def.visible) return true;
    return Object.entries(def.visible).every(([k, permitidos]) => {
      const v = valores[k];
      return Array.isArray(v) ? v.some((x) => permitidos.includes(x)) : permitidos.includes(v);
    });
  }

  pintarAjustes(cuerpo, n, t) {
    const valores = {};
    for (const p of t.params) valores[p.nombre] = n.params?.[p.nombre] ?? p.defecto;
    cuerpo.append(h("p.ayuda", t.descripcion));
    if (t.tipo === "webhook") {
      const url = `${location.origin}/w/${this.o.gancho}/${valores.ruta || "entrada"}`;
      cuerpo.append(h("div.url-webhook",
        h("span.etiqueta-mayus", this.o.activo?.() ? "Escuchando en" : "Su dirección (activa el flujo para que escuche)"),
        h("code", url),
        h("button.boton.boton-secundario", { type: "button", estilo: "justify-self:start;min-height:32px", onclick: () => copiar(url), html: `${icono("copiar")} Copiar` })));
    }
    for (const p of t.params) {
      if (!this.visible(p, valores)) continue;
      cuerpo.append(this.control(p, valores[p.nombre], (v, reconstruir) => this.actualizar({ [p.nombre]: v }, reconstruir), n));
    }
    if (t.params.some((p) => p.expr)) {
      cuerpo.append(h("p.expr-ayuda", { html: 'En los campos de texto puedes usar <code>{{ json.campo }}</code> para coger datos del elemento que llega, o <code>{{ nodo("Nombre").json.campo }}</code> para los de otro nodo. En «Entrada», pulsa una columna para insertarla.' }));
    }
    cuerpo.append(h("div.separador"));
    const conmutar = (texto, clave) => {
      const c = h("input.conmutador", { type: "checkbox", checked: !!n[clave] });
      c.addEventListener("change", () => this.lienzo.cambiarNodo(n.id, { [clave]: c.checked || undefined }));
      return h("label.ajuste-fila", h("span", texto), c);
    };
    if (!t.disparador) cuerpo.append(conmutar("Si falla, seguir (el error sale como un campo)", "seguir_si_falla"));
    cuerpo.append(conmutar("Desactivado (los datos pasan sin tocar)", "desactivado"));
    const nota = h("input.entrada", { value: n.nota || "", placeholder: "Una nota para acordarte de qué hace", maxlength: "500" });
    nota.addEventListener("change", () => this.lienzo.cambiarNodo(n.id, { nota: nota.value.trim() || undefined }));
    cuerpo.append(h("label.campo", "Nota", nota));
    cuerpo.append(h("div.hoja-pie", { estilo: "justify-content:space-between" },
      h("button.boton.boton-fantasma", { type: "button", html: `${icono("copiar")} Duplicar`,
        onclick: () => this.lienzo.pegar({ nodos: [structuredClone(n)], conexiones: [] }, 48) }),
      h("button.boton.boton-fantasma", { type: "button", estilo: "color:var(--peligro)", html: `${icono("papelera")} Quitar nodo`,
        onclick: () => this.lienzo.quitar([n.id]) })));
  }

  entradaTexto(valor, alCambiar, { largo = false, codigo = false, placeholder = "", etiqueta, expr = false } = {}) {
    const el = largo || codigo
      ? h("textarea.entrada", { rows: codigo ? 12 : 3, spellcheck: codigo ? "false" : "true", "aria-label": etiqueta })
      : h("input.entrada", { type: "text", spellcheck: "false", "aria-label": etiqueta });
    el.value = valor == null ? "" : typeof valor === "string" ? valor : JSON.stringify(valor, null, 2);
    if (placeholder) el.placeholder = placeholder;
    if (codigo) el.classList.add("codigo");
    const marcar = () => el.classList.toggle("expresion", !codigo && el.value.includes("{{"));
    marcar();
    el.addEventListener("focus", () => { this.ultimoCampo = el; this.historiaPendiente = true; if (expr) this.vistaPrevia(el); });
    el.addEventListener("input", () => { marcar(); alCambiar(el.value); if (expr) { this.sugerir(el); this.vistaPrevia(el); } });
    if (expr) {
      el.addEventListener("keydown", (e) => this.teclaSugerencias(e, el));
      el.addEventListener("blur", () => setTimeout(() => this.cerrarSugerencias(), 120));
      el.addEventListener("click", () => this.sugerir(el));
    }
    if (codigo) {
      el.addEventListener("keydown", (e) => {
        if (e.key === "Tab" && !e.shiftKey) {
          e.preventDefault();
          el.setRangeText("    ", el.selectionStart, el.selectionEnd, "end");
          el.dispatchEvent(new Event("input"));
        }
      });
    }
    return el;
  }

  control(p, valor, alCambiar, n) {
    const etiqueta = p.etiqueta;
    const expr = !!p.expr;
    const envolver = (control, ayuda) => h("label.campo", etiqueta, control, ayuda || p.ayuda ? h("small", ayuda || p.ayuda) : null);
    switch (p.tipo) {
      case "textolargo": return envolver(this.entradaTexto(valor, alCambiar, { largo: true, etiqueta, expr }));
      case "codigo": return envolver(this.editorCodigo(valor, alCambiar, etiqueta));
      case "flujo": return this.selectorFlujo(p, valor, alCambiar);
      case "json": {
        const el = this.entradaTexto(valor, alCambiar, { largo: true, etiqueta, expr, placeholder: '{"campo": "valor"}' });
        el.classList.add("mono");
        return envolver(el);
      }
      case "numero": {
        const el = this.entradaTexto(valor, (v) => alCambiar(/^-?\d+([.,]\d+)?$/.test(v.trim()) ? Number(v.replace(",", ".")) : v), { etiqueta, expr });
        el.inputMode = "decimal";
        return envolver(el);
      }
      case "logico": {
        const c = h("input.conmutador", { type: "checkbox", checked: !!valor });
        c.addEventListener("change", () => { this.historiaPendiente = true; alCambiar(c.checked, true); });
        return h("label.ajuste-fila", h("span", etiqueta), c);
      }
      case "opciones": {
        const s = h("select.entrada", { "aria-label": etiqueta }, ...p.opciones.map((o) => h("option", { value: o.valor, selected: o.valor === valor }, o.etiqueta)));
        s.addEventListener("change", () => { this.historiaPendiente = true; alCambiar(s.value, true); });
        return etiqueta ? envolver(s) : s;
      }
      case "multiple": {
        const actual = new Set(valor || []);
        const grupo = h("div.pastillas", { role: "group", "aria-label": etiqueta }, ...p.opciones.map((o) => {
          const c = h("input", { type: "checkbox", checked: actual.has(o.valor) });
          c.addEventListener("change", () => {
            c.checked ? actual.add(o.valor) : actual.delete(o.valor);
            this.historiaPendiente = true;
            alCambiar(p.opciones.map((x) => x.valor).filter((v) => actual.has(v)), true);
          });
          return h("label.pastilla-opcion", c, h("span", o.etiqueta));
        }));
        return h("div.campo", h("span", etiqueta), grupo, p.ayuda ? h("small", p.ayuda) : null);
      }
      case "credencial": return this.selectorCredencial(p, valor, alCambiar);
      case "equipo": return this.selectorEquipo(p, valor, alCambiar);
      case "clave_valor": return this.paresClave(p, valor || [], alCambiar);
      case "lista": return this.lista(p, valor || [], alCambiar, n);
      default: return envolver(this.entradaTexto(valor, alCambiar, { etiqueta, expr }));
    }
  }

  editorCodigo(valor, alCambiar, etiqueta) {
    const area = this.entradaTexto(valor, alCambiar, { codigo: true, etiqueta });
    const pre = h("pre.codigo-resaltado", { "aria-hidden": "true" });
    const pintar = () => { pre.innerHTML = resaltarPython(area.value); pre.scrollTop = area.scrollTop; pre.scrollLeft = area.scrollLeft; };
    area.addEventListener("input", pintar);
    area.addEventListener("scroll", () => { pre.scrollTop = area.scrollTop; pre.scrollLeft = area.scrollLeft; });
    area.wrap = "off";
    pintar();
    return h("div.editor-codigo", pre, area);
  }

  selectorFlujo(p, valor, alCambiar) {
    const flujos = (this.o.recursos().flujos || []).filter((f) => f.id !== this.o.flujoId);
    const llamables = flujos.filter((f) => f.llamable);
    if (!llamables.length) {
      return h("div.campo", h("span", p.etiqueta),
        h("p.ayuda", "Ninguno de tus flujos empieza por «Al llamarlo desde otro flujo». Crea uno con ese disparador y elígelo aquí."));
    }
    const s = h("select.entrada", { "aria-label": p.etiqueta },
      h("option", { value: "" }, "Elige un flujo…"),
      ...llamables.map((f) => h("option", { value: f.id, selected: String(f.id) === String(valor) }, f.nombre)));
    s.addEventListener("change", () => { this.historiaPendiente = true; alCambiar(s.value ? Number(s.value) : null, true); });
    const abrir = valor ? h("button.enlace", { type: "button", onclick: () => this.o.irA?.(`/flujo/${valor}`) }, "Abrir ese flujo") : null;
    return h("label.campo", p.etiqueta, s, h("small", "Solo salen los que empiezan por «Al llamarlo desde otro flujo». ", abrir));
  }

  // ── autocompletado y vista previa de {{ }} ──────────────────────────
  muestraEntrada(n) {
    const propios = this.o.datosNodo?.(n.id)?.entradas?.[0]?.muestra;
    if (propios?.length) return propios;
    for (const c of this.lienzo.def.conexiones.filter((x) => x.a === n.id && (x.entrada ?? 0) === 0)) {
      const previo = this.o.datosNodo?.(c.de)?.salidas?.[c.salida]?.muestra ?? this.lienzo.nodo(c.de)?.fijado?.[c.salida];
      if (previo?.length) return previo;
    }
    return [];
  }

  datosDeNodos() {
    const salida = {};
    for (const x of this.lienzo.def.nodos) {
      const items = this.o.datosNodo?.(x.id)?.salidas?.[0]?.muestra ?? x.fijado?.[0];
      if (items?.length) salida[x.nombre] = { items: items.slice(0, 25) };
    }
    return salida;
  }

  opcionesExpr() {
    const n = this.nodo();
    const muestra = this.muestraEntrada(n);
    const opciones = [...VARIABLES.slice(0, 1), ...rutas(muestra[0] || {}, "json"), ...VARIABLES.slice(1)];
    const otros = this.datosDeNodos();
    for (const x of this.lienzo.def.nodos) {
      if (x.id === n.id) continue;
      const base = `nodo(${JSON.stringify(x.nombre)}).json`;
      opciones.push({ texto: base, detalle: "otro nodo", tipo: "nodo" });
      opciones.push(...rutas(otros[x.nombre]?.items?.[0] || {}, base).slice(0, 8).map((o) => ({ ...o, tipo: "nodo" })));
    }
    return opciones;
  }

  sugerir(el) {
    const pos = el.selectionStart ?? el.value.length;
    const antes = el.value.slice(0, pos);
    const abre = antes.lastIndexOf("{{");
    if (abre < 0 || antes.lastIndexOf("}}") > abre) return this.cerrarSugerencias();
    const token = antes.slice(abre + 2).match(/[\w.\[\]"'()]*$/)[0];
    const q = token.toLowerCase();
    const lista = this.opcionesExpr().filter((o) => o.texto.toLowerCase().startsWith(q) && o.texto !== token).slice(0, 8);
    if (!lista.length) return this.cerrarSugerencias();
    this.cerrarSugerencias();
    this.sugerencias = { el, token, lista, activa: 0 };
    const ul = h("ul.sugerencias", { role: "listbox", "aria-label": "Sugerencias" }, ...lista.map((o, i) => h("li", {
      role: "option", "aria-selected": String(i === 0), "data-tipo": o.tipo,
      onpointerdown: (e) => { e.preventDefault(); this.sugerencias.activa = i; this.aceptarSugerencia(); } },
      h("code", o.texto), h("small", o.detalle))));
    this.sugerencias.ul = ul;
    el.after(ul);
  }

  teclaSugerencias(e, el) {
    const s = this.sugerencias;
    if (!s || s.el !== el) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      s.activa = (s.activa + (e.key === "ArrowDown" ? 1 : s.lista.length - 1)) % s.lista.length;
      [...s.ul.children].forEach((li, i) => li.setAttribute("aria-selected", String(i === s.activa)));
    } else if (e.key === "Enter" || e.key === "Tab") {
      e.preventDefault();
      this.aceptarSugerencia();
    } else if (e.key === "Escape") {
      e.stopPropagation();
      this.cerrarSugerencias();
    }
  }

  aceptarSugerencia() {
    const { el, token, lista, activa } = this.sugerencias;
    const elegida = lista[activa].texto;
    const pos = el.selectionStart ?? el.value.length;
    const despues = el.value.slice(pos);
    const cierra = /^[^{]*}}/.test(despues) ? "" : elegida.endsWith("(") ? "" : " }}";
    el.value = el.value.slice(0, pos - token.length) + elegida + cierra + despues;
    const cursor = pos - token.length + elegida.length;
    el.setSelectionRange(cursor, cursor);
    this.cerrarSugerencias();
    el.dispatchEvent(new Event("input"));
    this.cerrarSugerencias();
  }

  cerrarSugerencias() {
    this.sugerencias?.ul?.remove();
    this.sugerencias = null;
  }

  vistaPrevia(el) {
    clearTimeout(this.temporizadorPrevia);
    let caja = el.nextElementSibling?.classList.contains("vista-previa") ? el.nextElementSibling
      : el.nextElementSibling?.nextElementSibling?.classList.contains("vista-previa") ? el.nextElementSibling.nextElementSibling : null;
    if (!el.value.includes("{{")) { caja?.remove(); return; }
    if (!caja) {
      caja = h("output.vista-previa", { "aria-live": "polite" });
      (this.sugerencias?.el === el ? this.sugerencias.ul : el).after(caja);
    }
    this.temporizadorPrevia = setTimeout(async () => {
      const n = this.nodo();
      if (!n) return;
      const muestra = this.muestraEntrada(n);
      try {
        const r = await api("POST", "/api/expresion", { valor: el.value, json: muestra[0] || {}, entrada: muestra.slice(0, 25), nodos: this.datosDeNodos() });
        const sinDatos = !muestra.length ? " · sin datos de ejecución" : "";
        if (r.error) {
          caja.className = "vista-previa mal";
          caja.textContent = `${r.error}${sinDatos}`;
        } else {
          const v = r.resultado;
          caja.className = "vista-previa";
          caja.replaceChildren(h("span", "→ "), h("code", (typeof v === "string" ? v : JSON.stringify(v)).slice(0, 240)), h("small", sinDatos));
        }
      } catch { caja.remove(); }
    }, 350);
  }

  // ── datos fijados ───────────────────────────────────────────────────
  fijar(n, grupos) {
    const recortado = grupos.some((g) => g.total > (g.muestra || []).length);
    this.lienzo.cambiarNodo(n.id, { fijado: grupos.map((g) => structuredClone(g.muestra || [])) });
    this.o.alAviso?.(recortado ? "Fijados los 25 primeros elementos de cada salida." : "Salida fijada: al probar, este nodo ya no se ejecuta.", "bien");
    this.pintar();
  }

  editarFijado(n) {
    const d = h("dialog.hoja", { "aria-labelledby": "titulo-fijado" });
    const area = h("textarea.entrada.mono", { rows: 16, spellcheck: "false", "aria-label": "Datos fijados en JSON" });
    area.value = JSON.stringify(n.fijado?.length === 1 ? n.fijado[0] : n.fijado || [[]], null, 2);
    const error = h("p.error-campo", { role: "alert" });
    const form = h("form.hoja-cuerpo",
      h("div.hoja-cabeza", h("div", h("h2.titulo#titulo-fijado", "Datos fijados"),
        h("p.ayuda", "Una lista de elementos (objetos JSON). Si el nodo tiene varias salidas, una lista por salida.")),
        h("button.boton-icono", { type: "button", "aria-label": "Cerrar", html: icono("cerrar"), onclick: () => d.close() })),
      area, error,
      h("div.hoja-pie", h("button.boton.boton-secundario", { type: "button", onclick: () => d.close() }, "Cancelar"),
        h("button.boton.boton-principal", { type: "submit" }, "Guardar")));
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      let v;
      try { v = JSON.parse(area.value); } catch { error.textContent = "No es un JSON válido."; return; }
      if (!Array.isArray(v)) v = [v];
      const porSalida = v.length && v.every((x) => Array.isArray(x)) ? v : [v];
      const limpio = porSalida.map((s) => s.map((x) => (x && typeof x === "object" && !Array.isArray(x) ? x : { valor: x })));
      this.lienzo.cambiarNodo(n.id, { fijado: limpio });
      d.close();
      this.pintar();
    });
    d.append(form);
    d.addEventListener("close", () => d.remove());
    document.body.append(d);
    d.showModal();
    area.focus();
  }

  selectorCredencial(p, valor, alCambiar) {
    const { credenciales, tiposCredencial } = this.o.recursos();
    const validas = credenciales.filter((c) => !p.tipos || p.tipos.includes(c.tipo));
    const s = h("select.entrada", { "aria-label": p.etiqueta },
      h("option", { value: "" }, validas.length ? "Elige una…" : "Todavía no tienes ninguna"),
      ...validas.map((c) => h("option", { value: c.id, selected: String(c.id) === String(valor) }, c.nombre)),
      h("option", { value: "__nueva" }, `＋ Nueva: ${tiposCredencial[p.tipos?.[0]]?.nombre || "credencial"}…`));
    s.addEventListener("change", async () => {
      if (s.value === "__nueva") {
        s.value = valor ?? "";
        const id = await this.o.alNuevaCredencial?.(p.tipos?.[0]);
        if (id) { this.historiaPendiente = true; alCambiar(id, true); }
        return;
      }
      this.historiaPendiente = true;
      alCambiar(s.value ? Number(s.value) : null, true);
    });
    return h("label.campo", p.etiqueta, s, h("small", "Se guarda cifrada. La gestionas en «Credenciales»."));
  }

  selectorEquipo(p, valor, alCambiar) {
    const { equipos } = this.o.recursos();
    if (!equipos.length) {
      return h("div.campo", h("span", p.etiqueta),
        h("p.ayuda", "Aún no has emparejado ningún ordenador con serena. ",
          h("button.enlace", { type: "button", onclick: () => this.o.irA?.("/ordenadores") }, "Instalar serena")));
    }
    const s = h("select.entrada", { "aria-label": p.etiqueta },
      h("option", { value: "" }, "Elige un ordenador…"),
      ...equipos.map((e) => h("option", { value: e.id, selected: String(e.id) === String(valor) }, `${e.nombre}${e.conectado ? " · conectado" : " · sin conexión"}`)));
    s.addEventListener("change", () => { this.historiaPendiente = true; alCambiar(s.value ? Number(s.value) : null, true); });
    return h("label.campo", p.etiqueta, s, h("small", "Lo que cambie algo en tu ordenador, serena te lo preguntará allí."));
  }

  paresClave(p, filas, alCambiar) {
    const caja = h("div.lista-campos");
    const pintar = () => {
      caja.replaceChildren(...filas.map((f, i) => {
        const k = this.entradaTexto(f.clave, (v) => { filas[i] = { ...filas[i], clave: v }; alCambiar([...filas]); }, { etiqueta: "Nombre", placeholder: "nombre", expr: true });
        const v = this.entradaTexto(f.valor, (x) => { filas[i] = { ...filas[i], valor: x }; alCambiar([...filas]); }, { etiqueta: "Valor", placeholder: "valor", expr: true });
        return h("div.par-clave", k, v, h("button.boton-icono", { type: "button", "aria-label": "Quitar", html: icono("cerrar"),
          onclick: () => { filas.splice(i, 1); this.historiaPendiente = true; alCambiar([...filas]); pintar(); } }));
      }));
    };
    pintar();
    return h("div.campo", h("span", p.etiqueta), caja,
      h("button.boton.boton-secundario.anadir-fila", { type: "button", html: `${icono("mas")} Añadir`,
        onclick: () => { filas.push({ clave: "", valor: "" }); this.historiaPendiente = true; alCambiar([...filas]); pintar(); } }));
  }

  lista(p, filas, alCambiar) {
    filas = structuredClone(filas);
    const caja = h("div.lista-campos");
    const nueva = () => Object.fromEntries(p.campos.map((c) => [c.nombre, structuredClone(c.defecto ?? "")]));
    const pintar = () => {
      caja.replaceChildren(...filas.map((fila, i) => {
        const caja_fila = h("div.fila-lista");
        for (const c of p.campos) {
          if (!this.visible(c, fila)) continue;
          caja_fila.append(this.control(c, fila[c.nombre], (v, reconstruir) => {
            filas[i] = { ...filas[i], [c.nombre]: v };
            alCambiar(structuredClone(filas));
            if (reconstruir) pintar();
          }));
        }
        caja_fila.append(h("button.boton-icono.quitar-fila", { type: "button", "aria-label": "Quitar esta fila", html: icono("cerrar"),
          onclick: () => { filas.splice(i, 1); this.historiaPendiente = true; alCambiar(structuredClone(filas)); pintar(); } }));
        return caja_fila;
      }));
    };
    pintar();
    return h("div.campo", h("span", p.etiqueta), caja,
      h("button.boton.boton-secundario.anadir-fila", { type: "button", html: `${icono("mas")} Añadir`,
        onclick: () => { filas.push(nueva()); this.historiaPendiente = true; alCambiar(structuredClone(filas)); pintar(); } }));
  }

  // ── datos ───────────────────────────────────────────────────────────
  pintarDatos(cuerpo, n, t, datos, lado) {
    if (!datos) {
      cuerpo.append(h("div.sin-datos", iconoEl("play"), h("p", "Ejecuta el flujo para ver aquí lo que entra y sale de este nodo."),
        h("button.boton.boton-secundario", { type: "button", html: `${icono("play")} Ejecutar`, onclick: () => this.o.ejecutar?.() })));
      return;
    }
    if (datos.error) cuerpo.append(h("div.error-nodo", datos.error));
    const grupos = lado === "entrada" ? datos.entradas || [] : datos.salidas || [];
    if (lado === "salida" && n.fijado) {
      cuerpo.append(h("div.aviso-fijado", h("span", { html: icono("chincheta") }),
        h("p", h("strong", "Salida fijada. "), "Al probar en el editor, este nodo no se ejecuta y saca esto. Los flujos activos no lo usan."),
        h("div.aviso-fijado-botones",
          h("button.boton.boton-secundario", { type: "button", onclick: () => this.editarFijado(n) }, "Editar"),
          h("button.boton.boton-fantasma", { type: "button", onclick: () => { this.lienzo.cambiarNodo(n.id, { fijado: undefined }); this.pintar(); } }, "Quitar"))));
    } else if (lado === "salida" && datos.estado !== "error" && grupos.some((g) => g.total)) {
      cuerpo.append(h("button.boton.boton-secundario.boton-fijar", { type: "button", html: `${icono("chincheta")} Fijar esta salida`,
        title: "Al probar, este nodo no se volverá a ejecutar: sacará estos datos (útil para no repetir llamadas a la IA o a una API)",
        onclick: () => this.fijar(n, grupos) }));
    }
    const nombres = lado === "entrada"
      ? grupos.map((_, i) => (grupos.length > 1 ? `Entrada ${"AB"[i]}` : "Entrada"))
      : this.lienzo.salidas(n);
    if (!grupos.length || grupos.every((g) => !g.total)) {
      cuerpo.append(h("div.sin-datos", h("p", datos.estado === "sin_datos" ? "No le llegó ningún elemento: no se ejecutó." : lado === "entrada" ? "No entró nada." : "No salió nada.")));
    } else {
      if (this.salidaVista >= grupos.length) this.salidaVista = 0;
      const grupo = grupos[this.salidaVista];
      const selector = grupos.length > 1
        ? h("div.segmentos", { role: "tablist", "aria-label": "Salida" }, ...grupos.map((g, i) => h("button", { type: "button", role: "tab",
            "aria-selected": String(i === this.salidaVista), onclick: () => { this.salidaVista = i; this.pintar(); } }, `${nombres[i] ?? i + 1} · ${g.total}`)))
        : h("span.ayuda", plural(grupo.total, "elemento", "elementos"));
      const modo = h("div.segmentos", { role: "tablist", "aria-label": "Vista" },
        ...[["tabla", "Tabla"], ["json", "JSON"]].map(([k, texto]) => h("button", { type: "button", role: "tab", "aria-selected": String(this.modoDatos === k),
          onclick: () => { this.modoDatos = k; this.pintar(); } }, texto)));
      cuerpo.append(h("div.datos-barra", selector, modo));
      requestAnimationFrame(() => { cuerpo.querySelectorAll(".segmentos").forEach(colocarGota); });
      const muestra = grupo.muestra || [];
      if (this.modoDatos === "json") cuerpo.append(h("pre.json", { html: jsonBonito(muestra) }));
      else cuerpo.append(this.tabla(muestra, lado === "entrada"));
      if (grupo.total > muestra.length) cuerpo.append(h("p.ayuda", `Se ven los ${muestra.length} primeros de ${grupo.total}.`));
      const pasos = lado === "salida" && muestra[0]?.pasos;
      if (Array.isArray(pasos) && pasos.length) {
        cuerpo.append(h("h3.etiqueta-mayus", "Lo que hizo el agente"),
          h("ol.pasos-agente", ...pasos.map((p) => h("li", h("b", p.herramienta), ` ${JSON.stringify(p.argumentos)}`,
            h("div", { class: p.ok ? "" : "mal" }, (p.resultado || "").slice(0, 220))))));
      }
    }
    if (datos.registro?.length) cuerpo.append(h("h3.etiqueta-mayus", "Registro (print)"), h("pre.registro", datos.registro.join("\n")));
    cuerpo.append(h("p.ayuda", `${datos.ms ?? 0} ms`));
  }

  tabla(filas, insertables) {
    const columnas = [];
    for (const f of filas) for (const k of Object.keys(f || {})) if (!columnas.includes(k)) columnas.push(k);
    if (!columnas.length) return h("div.sin-datos", h("p", `${filas.length} elementos vacíos`));
    const celda = (v) => (v == null ? "" : typeof v === "object" ? JSON.stringify(v) : String(v));
    const cabeza = h("tr", ...columnas.map((c) => h("th", insertables
      ? h("button", { type: "button", title: `Insertar {{ json.${c} }} en el campo`, onclick: () => this.insertar(c) }, c)
      : c)));
    const cuerpo = filas.map((f) => h("tr", ...columnas.map((c) => h("td", { title: celda(f?.[c]).slice(0, 500) }, celda(f?.[c]).slice(0, 120)))));
    return h("div.tabla-datos-caja", h("table.tabla-datos", h("thead", cabeza), h("tbody", ...cuerpo)));
  }

  insertar(campo) {
    const expresion = /^[A-Za-z_]\w*$/.test(campo) ? `{{ json.${campo} }}` : `{{ json[${JSON.stringify(campo)}] }}`;
    const destino = this.ultimoCampo;
    if (!destino || !destino.isConnected && this.pestana !== "entrada") {
      copiar(expresion);
      return;
    }
    this.pestana = "ajustes";
    const valor = destino.value, ini = destino.selectionStart ?? valor.length, fin = destino.selectionEnd ?? valor.length;
    const etiqueta = destino.getAttribute("aria-label");
    destino.value = valor.slice(0, ini) + expresion + valor.slice(fin);
    this.historiaPendiente = true;
    destino.dispatchEvent(new Event("input"));
    this.pintar();
    const nuevo = [...this.el.querySelectorAll(".entrada")].find((x) => x.getAttribute("aria-label") === etiqueta);
    nuevo?.focus();
    this.o.alAviso?.(`Insertado ${expresion}`, "bien");
  }
}
