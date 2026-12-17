// El lienzo del editor: nodos, cables curvos y pulsos que recorren los cables al ejecutar.
import { h, icono, escapar } from "./util.js";

export const ANCHO = 224;
const REJILLA = 12;
const SVG = "http://www.w3.org/2000/svg";
export const COLORES_NOTA = { melocoton: "Melocotón", lila: "Lila", menta: "Menta", agua: "Agua", rosa: "Rosa" };

export function alturaNodo(entradas, salidas) {
  return Math.max(66, 18 + Math.max(entradas, salidas) * 26);
}

export class Lienzo {
  constructor(contenedor, catalogo, eventos = {}) {
    this.cat = catalogo;
    this.ev = eventos;
    this.def = { nodos: [], conexiones: [] };
    this.vista = { x: 120, y: 80, z: 1 };
    this.sel = new Set();
    this.cableSel = null;
    this.notaSel = null;
    this.historia = [];
    this.futuro = [];
    this.estados = {};
    this.cuentas = {};
    this.punteros = new Map();

    this.el = h("div.lienzo", { tabindex: "0", "aria-label": "Lienzo del flujo. Arrastra para moverte, rueda para desplazarte y Ctrl + rueda para acercar." });
    this.capa = h("div.capa");
    this.svg = document.createElementNS(SVG, "svg");
    this.svg.classList.add("cables");
    this.gCables = document.createElementNS(SVG, "g");
    this.gPulsos = document.createElementNS(SVG, "g");
    this.temporal = document.createElementNS(SVG, "path");
    this.temporal.classList.add("cable-temporal");
    this.temporal.style.display = "none";
    this.svg.append(this.gCables, this.temporal, this.gPulsos);
    this.capaNodos = h("div");
    this.capaNotas = h("div.capa-notas");
    this.capa.append(this.capaNotas, this.svg, this.capaNodos);
    this.el.append(this.capa);
    contenedor.append(this.el);

    this.el.addEventListener("pointerdown", (e) => this.alPulsar(e));
    this.el.addEventListener("wheel", (e) => this.alRueda(e), { passive: false });
    this.el.addEventListener("dblclick", (e) => {
      const nota = e.target.closest(".nota-lienzo");
      if (nota) return this.editarNota(nota.dataset.nota);
      const n = e.target.closest(".nodo");
      if (n) this.ev.alAbrir?.(n.dataset.id);
      else if (e.target === this.el || e.target === this.capa) this.ev.alPedirPaleta?.(this.aLienzo(e.clientX, e.clientY));
    });
    this.el.addEventListener("keydown", (e) => this.alTecla(e));
    this.aplicarVista();
  }

  // ── datos ──────────────────────────────────────────────────────────
  cargar(definicion, encuadrar = true) {
    this.def = structuredClone(definicion);
    this.sel.clear();
    this.cableSel = null;
    this.historia = [];
    this.futuro = [];
    this.pintar();
    if (encuadrar) requestAnimationFrame(() => this.encuadrar());
  }

  obtener() { return structuredClone(this.def); }
  nodo(id) { return this.def.nodos.find((n) => n.id === id); }
  tipo(n) { return this.cat.porTipo[n.tipo]; }

  entradas(n) { return this.tipo(n)?.entradas ?? 1; }

  salidas(n) {
    const t = this.tipo(n);
    if (!t) return [];
    if (t.salidas_de) {
      const filas = n.params?.[t.salidas_de] ?? t.params.find((p) => p.nombre === t.salidas_de)?.defecto ?? [];
      return [...filas.map((f, i) => (f?.nombre || "").trim() || `${i + 1}`), ...(t.salida_extra ? [t.salida_extra] : [])];
    }
    return t.salidas;
  }

  alto(n) { return alturaNodo(this.entradas(n), this.salidas(n).length); }

  puntoEntrada(n, i) {
    const ne = Math.max(1, this.entradas(n));
    return { x: n.x, y: n.y + (this.alto(n) * (i + 1)) / (ne + 1) };
  }

  puntoSalida(n, i) {
    const ns = Math.max(1, this.salidas(n).length);
    return { x: n.x + ANCHO, y: n.y + (this.alto(n) * (i + 1)) / (ns + 1) };
  }

  guardarHistoria() {
    this.historia.push(JSON.stringify(this.def));
    if (this.historia.length > 120) this.historia.shift();
    this.futuro = [];
  }

  cambio() {
    this.ev.alCambiar?.(this.obtener());
    this.ev.alHistoria?.(this.historia.length > 0, this.futuro.length > 0);
  }

  deshacer() {
    if (!this.historia.length) return;
    this.futuro.push(JSON.stringify(this.def));
    this.def = JSON.parse(this.historia.pop());
    this.limpiarSeleccionInvalida();
    this.pintar();
    this.cambio();
  }

  rehacer() {
    if (!this.futuro.length) return;
    this.historia.push(JSON.stringify(this.def));
    this.def = JSON.parse(this.futuro.pop());
    this.limpiarSeleccionInvalida();
    this.pintar();
    this.cambio();
  }

  limpiarSeleccionInvalida() {
    for (const id of [...this.sel]) if (!this.nodo(id)) this.sel.delete(id);
    if (this.notaSel && !this.nota(this.notaSel)) this.notaSel = null;
    this.ev.alSeleccionar?.(this.sel.size === 1 ? [...this.sel][0] : null);
  }

  nombreLibre(base) {
    const usados = new Set(this.def.nodos.map((n) => n.nombre));
    if (!usados.has(base)) return base;
    for (let i = 2; ; i++) if (!usados.has(`${base} ${i}`)) return `${base} ${i}`;
  }

  idLibre() {
    let id;
    do id = "n" + Math.random().toString(36).slice(2, 8); while (this.nodo(id));
    return id;
  }

  anadirNodo(tipo, punto, desde) {
    const t = this.cat.porTipo[tipo];
    const params = {};
    for (const p of t.params) if (p.defecto !== null && p.defecto !== undefined) params[p.nombre] = structuredClone(p.defecto);
    this.guardarHistoria();
    const n = { id: this.idLibre(), tipo, nombre: this.nombreLibre(t.nombre), x: punto.x, y: punto.y, params };
    n.x = Math.round(n.x / REJILLA) * REJILLA;
    n.y = Math.round((n.y - this.alto(n) / 2) / REJILLA) * REJILLA;
    this.def.nodos.push(n);
    if (desde && t.entradas > 0) this.def.conexiones.push({ de: desde.de, salida: desde.salida, a: n.id, entrada: 0 });
    this.sel = new Set([n.id]);
    this.pintar();
    this.cambio();
    this.ev.alSeleccionar?.(n.id);
    return n;
  }

  cambiarNodo(id, cambios, conHistoria = true) {
    const n = this.nodo(id);
    if (!n) return;
    if (conHistoria) this.guardarHistoria();
    Object.assign(n, cambios);
    // si se quitan salidas (reglas, categorías), los cables que salían de ellas sobran
    const ns = this.salidas(n).length;
    this.def.conexiones = this.def.conexiones.filter((c) => c.de !== id || c.salida < ns);
    this.pintar();
    this.cambio();
  }

  quitar(ids) {
    if (!ids.length) return;
    this.guardarHistoria();
    const fuera = new Set(ids);
    this.def.nodos = this.def.nodos.filter((n) => !fuera.has(n.id));
    this.def.conexiones = this.def.conexiones.filter((c) => !fuera.has(c.de) && !fuera.has(c.a));
    for (const id of ids) this.sel.delete(id);
    this.pintar();
    this.cambio();
    this.ev.alSeleccionar?.(null);
  }

  quitarCable(c) {
    this.guardarHistoria();
    this.def.conexiones = this.def.conexiones.filter((x) => !(x.de === c.de && x.salida === c.salida && x.a === c.a && x.entrada === c.entrada));
    this.cableSel = null;
    this.pintarCables();
    this.cambio();
  }

  llega(desde, hasta) {
    // ¿se llega de «desde» a «hasta» siguiendo cables? (para no cerrar bucles)
    const pila = [desde], vistos = new Set();
    while (pila.length) {
      const x = pila.pop();
      if (x === hasta) return true;
      if (vistos.has(x)) continue;
      vistos.add(x);
      for (const c of this.def.conexiones) if (c.de === x) pila.push(c.a);
    }
    return false;
  }

  conectar(de, salida, a, entrada) {
    if (de === a) return "Un nodo no se puede conectar consigo mismo.";
    if (this.def.conexiones.some((c) => c.de === de && c.salida === salida && c.a === a && c.entrada === entrada)) return null;
    if (this.llega(a, de)) return "Ese cable cerraría un bucle. En s8s cada nodo ya recorre todos los elementos.";
    this.guardarHistoria();
    this.def.conexiones.push({ de, salida, a, entrada });
    this.pintarCables();
    this.cambio();
    return null;
  }

  copiarSeleccion() {
    const ids = new Set(this.sel);
    if (!ids.size) return null;
    return {
      nodos: this.def.nodos.filter((n) => ids.has(n.id)).map((n) => structuredClone(n)),
      conexiones: this.def.conexiones.filter((c) => ids.has(c.de) && ids.has(c.a)).map((c) => ({ ...c })),
    };
  }

  pegar(trozo, desplazar = 36) {
    if (!trozo?.nodos?.length) return;
    this.guardarHistoria();
    const cambio = {};
    for (const n of trozo.nodos) {
      if (!this.cat.porTipo[n.tipo]) continue;
      const nuevo = { ...structuredClone(n), id: this.idLibre(), nombre: this.nombreLibre(n.nombre), x: n.x + desplazar, y: n.y + desplazar };
      cambio[n.id] = nuevo.id;
      this.def.nodos.push(nuevo);
    }
    for (const c of trozo.conexiones || []) {
      if (cambio[c.de] && cambio[c.a]) this.def.conexiones.push({ ...c, de: cambio[c.de], a: cambio[c.a] });
    }
    this.sel = new Set(Object.values(cambio));
    this.pintar();
    this.cambio();
  }

  // Cambia el flujo entero (p. ej. al volver a una versión) sin perder el deshacer
  reemplazar(definicion) {
    this.guardarHistoria();
    this.def = structuredClone(definicion);
    this.limpiarSeleccionInvalida();
    this.pintar();
    this.cambio();
  }

  // Ajustes del flujo entero (avisos si falla, flujo de errores)
  cambiarAjustes(cambios) {
    this.guardarHistoria();
    const a = { ...(this.def.ajustes || {}), ...cambios };
    for (const k of Object.keys(a)) if (a[k] == null || a[k] === "") delete a[k];
    if (Object.keys(a).length) this.def.ajustes = a; else delete this.def.ajustes;
    this.cambio();
  }

  // ── notas adhesivas ────────────────────────────────────────────────
  notas() { return (this.def.notas ||= []); }
  nota(id) { return this.def.notas?.find((x) => x.id === id); }

  anadirNota(punto) {
    this.guardarHistoria();
    const x = { id: `t${Math.random().toString(36).slice(2, 8)}`, x: Math.round(punto.x / REJILLA) * REJILLA,
      y: Math.round(punto.y / REJILLA) * REJILLA, ancho: 264, alto: 156, texto: "", color: "melocoton" };
    // si pisaría un nodo, sube por encima de él (una nota debajo de un nodo no se puede ni pulsar)
    for (let i = 0; i < 6; i++) {
      const pisados = this.def.nodos.filter((n) => x.x < n.x + ANCHO && x.x + x.ancho > n.x && x.y < n.y + this.alto(n) + 24 && x.y + x.alto > n.y - 24);
      if (!pisados.length) break;
      x.y = Math.round((Math.min(...pisados.map((n) => n.y)) - x.alto - 40) / REJILLA) * REJILLA;
    }
    this.notas().push(x);
    this.notaSel = x.id;
    this.sel.clear();
    this.pintar();
    this.cambio();
    this.ev.alSeleccionar?.(null);
    requestAnimationFrame(() => this.editarNota(x.id));
    return x;
  }

  cambiarNota(id, cambios, conHistoria = true) {
    const x = this.nota(id);
    if (!x) return;
    if (conHistoria) this.guardarHistoria();
    Object.assign(x, cambios);
    this.pintarNotas();
    this.cambio();
  }

  quitarNota(id) {
    if (!this.nota(id)) return;
    this.guardarHistoria();
    this.def.notas = this.notas().filter((x) => x.id !== id);
    if (this.notaSel === id) this.notaSel = null;
    this.pintarNotas();
    this.cambio();
  }

  editarNota(id) {
    const el = this.capaNotas.querySelector(`[data-nota="${CSS.escape(id)}"]`);
    const x = this.nota(id);
    if (!el || !x) return;
    this.notaSel = id;
    el.classList.add("seleccionada", "editando");
    const area = h("textarea.nota-area", { "aria-label": "Texto de la nota", maxlength: "3000", placeholder: "Escribe aquí lo que quieras recordar de esta parte del flujo…" });
    area.value = x.texto;
    const texto = el.querySelector(".nota-texto");
    texto.replaceWith(area);
    area.focus();
    area.setSelectionRange(area.value.length, area.value.length);
    const terminar = () => {
      el.classList.remove("editando");
      if (area.value !== x.texto) this.cambiarNota(id, { texto: area.value });
      else this.pintarNotas();
    };
    area.addEventListener("blur", terminar, { once: true });
    area.addEventListener("keydown", (e) => {
      e.stopPropagation();
      if (e.key === "Escape") { e.preventDefault(); area.blur(); this.el.focus(); }
    });
    area.addEventListener("pointerdown", (e) => e.stopPropagation());
  }

  pintarNotas() {
    this.capaNotas.replaceChildren(...this.notas().map((x) => {
      const el = h("div.nota-lienzo", { "data-nota": x.id, "data-color": x.color,
        estilo: `left:${x.x}px;top:${x.y}px;width:${x.ancho}px;height:${x.alto}px` });
      if (this.notaSel === x.id) el.classList.add("seleccionada");
      const colores = h("div.nota-colores", ...Object.entries(COLORES_NOTA).map(([k, nombre]) => h("button", {
        type: "button", "data-color": k, "aria-label": `Color ${nombre}`, "aria-pressed": String(x.color === k),
        onclick: (e) => { e.stopPropagation(); this.cambiarNota(x.id, { color: k }); } })),
        h("button.nota-quitar", { type: "button", "aria-label": "Quitar la nota", html: icono("papelera"),
          onclick: (e) => { e.stopPropagation(); this.quitarNota(x.id); } }));
      el.append(colores, h("div.nota-texto", x.texto || h("span.nota-vacia", "Nota vacía · doble clic para escribir")),
        h("span.nota-tirador", { "aria-hidden": "true" }));
      return el;
    }));
  }

  // ── pintar ─────────────────────────────────────────────────────────
  resumen(n) {
    const t = this.tipo(n);
    const p = n.params || {};
    const op = (nombre) => {
      const def = t.params.find((x) => x.nombre === nombre);
      return def?.opciones?.find((o) => o.valor === (p[nombre] ?? def.defecto))?.etiqueta;
    };
    switch (n.tipo) {
      case "horario": {
        const f = p.frecuencia || "cada_dia";
        if (f === "cada_hora") return `Cada hora, en el minuto ${p.minuto ?? 0}`;
        if (f === "cron") return `cron ${p.cron || ""}`;
        if (f === "dias") return `${(p.dias || []).length} días a las ${p.hora || "09:00"}`;
        return `Cada día a las ${p.hora || "09:00"}`;
      }
      case "intervalo": return `Cada ${p.minutos ?? 15} min`;
      case "webhook": return `${p.metodo || "POST"} /${p.ruta || "entrada"}`;
      case "http": {
        let host = "";
        try { host = new URL(p.url).host; } catch { host = (p.url || "").slice(0, 30); }
        return `${p.metodo || "GET"} ${host}`;
      }
      case "serena": return op("accion") || "serena";
      case "agente": return `${(p.herramientas || []).length} herramientas`;
      case "si": case "filtrar": return `${(p.condiciones || []).length} condiciones`;
      case "codigo": return p.modo === "cada" ? "Python · por elemento" : "Python";
      case "esperar": return `${p.segundos ?? 5} s`;
      default: return op("accion") || op("modo") || t.descripcion;
    }
  }

  pintar() {
    this.pintarNotas();
    this.capaNodos.replaceChildren(...this.def.nodos.map((n) => this.pintarNodo(n)));
    this.pintarCables();
    this.ev.alPintar?.(this.def.nodos.length);
  }

  pintarNodo(n) {
    const t = this.tipo(n);
    const alto = this.alto(n);
    const el = h(`div.nodo${t.disparador ? ".disparador" : ""}`, {
      "data-id": n.id, "data-familia": t.familia, estilo: `left:${n.x}px;top:${n.y}px;height:${alto}px`,
      role: "button", tabindex: "-1", "aria-label": `${n.nombre} (${t.nombre})`,
    });
    if (this.sel.has(n.id)) el.classList.add("seleccionado");
    if (n.desactivado) el.classList.add("desactivado");
    if (n.fijado) {
      el.classList.add("fijado");
      el.append(h("span.marca-fijado", { title: "Datos fijados: al probar, no se ejecuta y saca lo fijado", html: icono("chincheta") }));
    }
    el.append(
      h("span.insignia"),
      h("span.disco", { html: icono(t.icono) }),
      h("div.nodo-texto", h("div.nodo-nombre", n.nombre), h("div.nodo-resumen", this.resumen(n))),
      h("span.pensando"),
    );
    if (n.nota) el.append(h("span.nota-nodo", n.nota));
    const ne = this.entradas(n);
    for (let i = 0; i < ne; i++) {
      const y = (alto * (i + 1)) / (ne + 1);
      el.append(h("span.puerto.p-entrada", { "data-entrada": i, estilo: `top:${y}px`, title: ne > 1 ? `Entrada ${"AB"[i]}` : "Entrada" }));
      if (ne > 1) el.append(h("span.puerto-entrada-nombre", { estilo: `top:${y}px` }, "AB"[i]));
    }
    const salidas = this.salidas(n);
    salidas.forEach((nombre, i) => {
      const y = (alto * (i + 1)) / (salidas.length + 1);
      el.append(h("span.puerto.p-salida", { "data-salida": i, estilo: `top:${y}px`, title: `Salida «${nombre}»: arrastra para conectar` }));
      if (salidas.length > 1) el.append(h("span.puerto-nombre", { estilo: `top:${y}px` }, nombre));
    });
    const estado = this.estados[n.id];
    if (estado) this.ponerEstado(el, estado);
    return el;
  }

  camino(a, b) {
    const dx = Math.max(56, Math.abs(b.x - a.x) * 0.5);
    return `M${a.x},${a.y} C${a.x + dx},${a.y} ${b.x - dx},${b.y} ${b.x},${b.y}`;
  }

  pintarCables() {
    const grupos = [];
    for (const c of this.def.conexiones) {
      const de = this.nodo(c.de), a = this.nodo(c.a);
      if (!de || !a) continue;
      const p1 = this.puntoSalida(de, c.salida), p2 = this.puntoEntrada(a, c.entrada);
      const d = this.camino(p1, p2);
      const g = document.createElementNS(SVG, "g");
      g.classList.add("cable-grupo");
      g.dataset.clave = `${c.de}|${c.salida}|${c.a}|${c.entrada}`;
      if (this.cableSel === g.dataset.clave) g.classList.add("seleccionado");
      const cuenta = this.cuentas[`${c.de}|${c.salida}`];
      if (cuenta != null) g.classList.add(cuenta > 0 ? "vivo" : "apagado");
      const toque = document.createElementNS(SVG, "path");
      toque.setAttribute("d", d);
      toque.classList.add("cable-toque");
      const linea = document.createElementNS(SVG, "path");
      linea.setAttribute("d", d);
      linea.classList.add("cable");
      g.append(toque, linea);
      const mx = (p1.x + p2.x) / 2, my = (p1.y + p2.y) / 2;
      if (cuenta > 0) {
        const t = document.createElementNS(SVG, "text");
        t.classList.add("cuenta-cable");
        t.setAttribute("x", mx);
        t.setAttribute("y", my - 8);
        t.setAttribute("text-anchor", "middle");
        t.textContent = cuenta === 1 ? "1 elemento" : `${cuenta.toLocaleString("es-ES")} elementos`;
        g.append(t);
      }
      const borrar = document.createElementNS(SVG, "g");
      borrar.classList.add("borrar-cable");
      borrar.setAttribute("transform", `translate(${mx},${my + (cuenta > 0 ? 8 : 0)})`);
      borrar.innerHTML = `<circle r="10" fill="var(--cristal-fuerte)" stroke="var(--linea-fuerte)"/><path d="M-3.5-3.5 3.5 3.5M3.5-3.5-3.5 3.5" stroke="var(--peligro)" stroke-width="1.8" stroke-linecap="round"/><title>Quitar cable</title>`;
      g.append(borrar);
      grupos.push(g);
    }
    this.gCables.replaceChildren(...grupos);
  }

  // ── vista ──────────────────────────────────────────────────────────
  aplicarVista() {
    const { x, y, z } = this.vista;
    this.capa.style.transform = `translate(${x}px, ${y}px) scale(${z})`;
    this.el.style.backgroundPosition = `${x}px ${y}px`;
    this.el.style.setProperty("--z", z);
    this.ev.alZoom?.(z);
  }

  aLienzo(cx, cy) {
    const r = this.el.getBoundingClientRect();
    return { x: (cx - r.left - this.vista.x) / this.vista.z, y: (cy - r.top - this.vista.y) / this.vista.z };
  }

  centro() {
    const r = this.el.getBoundingClientRect();
    return this.aLienzo(r.left + r.width / 2, r.top + r.height / 2);
  }

  zoom(factor, cx, cy) {
    const r = this.el.getBoundingClientRect();
    cx ??= r.left + r.width / 2;
    cy ??= r.top + r.height / 2;
    const z = Math.min(2, Math.max(0.25, this.vista.z * factor));
    const k = z / this.vista.z;
    this.vista.x = cx - r.left - (cx - r.left - this.vista.x) * k;
    this.vista.y = cy - r.top - (cy - r.top - this.vista.y) * k;
    this.vista.z = z;
    this.aplicarVista();
  }

  // tapado: lo que ocupa un panel a la derecha (el chat), para que el flujo quede a la vista
  encuadrar(tapado = 0) {
    const caja = this.el.getBoundingClientRect();
    const r = { width: Math.max(320, caja.width - tapado), height: caja.height };
    if (tapado) {
      this.capa.classList.add("suave");
      setTimeout(() => this.capa.classList.remove("suave"), 500);
    }
    if (!this.def.nodos.length || !r.width) {
      this.vista = { x: r.width / 2 - ANCHO / 2, y: r.height / 2 - 40, z: 1 };
      return this.aplicarVista();
    }
    const cajas = [...this.def.nodos.map((n) => ({ x: n.x, y: n.y, x2: n.x + ANCHO, y2: n.y + this.alto(n) })),
      ...this.notas().map((x) => ({ x: x.x, y: x.y, x2: x.x + x.ancho, y2: x.y + x.alto }))];
    const x0 = Math.min(...cajas.map((c) => c.x)) - 60, x1 = Math.max(...cajas.map((c) => c.x2)) + 90;
    const y0 = Math.min(...cajas.map((c) => c.y)) - 70, y1 = Math.max(...cajas.map((c) => c.y2)) + 70;
    const margen = r.width < 720 ? 24 : 120;
    const z = Math.min(1.15, Math.max(0.3, Math.min((r.width - margen) / (x1 - x0), (r.height - 150) / (y1 - y0))));
    this.vista = { z, x: (r.width - (x1 - x0) * z) / 2 - x0 * z, y: (r.height - (y1 - y0) * z) / 2 - y0 * z + 20 };
    if (r.width < 720 && z < 0.62) {
      // en el móvil no se encoge hasta lo ilegible: se ve el principio del flujo y se arrastra para seguir
      const zm = 0.62;
      this.vista = { z: zm, x: 16 - x0 * zm, y: (r.height - (y1 - y0) * zm) / 2 - y0 * zm + 20 };
    }
    this.aplicarVista();
  }

  // ── gestos ─────────────────────────────────────────────────────────
  alRueda(e) {
    e.preventDefault();
    if (e.ctrlKey || e.metaKey) {
      this.zoom(Math.exp(-e.deltaY * 0.0025), e.clientX, e.clientY);
    } else {
      this.vista.x -= e.deltaX;
      this.vista.y -= e.deltaY;
      this.aplicarVista();
    }
  }

  alPulsar(e) {
    if (e.button === 2) return;
    this.punteros.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (this.punteros.size === 2) return this.empezarPellizco();
    this.el.focus({ preventScroll: true });
    const notaEl = e.target.closest(".nota-lienzo");
    if (notaEl) {
      if (e.target.closest("button, textarea")) return;
      return e.target.closest(".nota-tirador") ? this.redimensionarNota(e, notaEl.dataset.nota) : this.arrastrarNota(e, notaEl.dataset.nota);
    }
    if (this.notaSel) { this.notaSel = null; this.pintarNotas(); }
    const puerto = e.target.closest(".puerto.p-salida");
    const nodoEl = e.target.closest(".nodo");
    const borrarCable = e.target.closest(".borrar-cable");
    const cable = e.target.closest(".cable-grupo");
    if (borrarCable && cable) {
      const [de, salida, a, entrada] = cable.dataset.clave.split("|");
      this.quitarCable({ de, salida: +salida, a, entrada: +entrada });
      return;
    }
    if (puerto && nodoEl) return this.arrastrarCable(e, nodoEl.dataset.id, +puerto.dataset.salida);
    if (nodoEl) return this.arrastrarNodo(e, nodoEl.dataset.id);
    if (cable) {
      this.cableSel = cable.dataset.clave;
      this.sel.clear();
      this.pintar();
      this.ev.alSeleccionar?.(null);
      return;
    }
    if (e.shiftKey) return this.seleccionarCaja(e);
    this.mover(e);
  }

  seguir(e, alMover, alSoltar) {
    const id = e.pointerId;
    const mover = (ev) => { if (ev.pointerId === id) alMover(ev); };
    const soltar = (ev) => {
      if (ev.pointerId !== id) return;
      this.punteros.delete(id);
      window.removeEventListener("pointermove", mover);
      window.removeEventListener("pointerup", soltar);
      window.removeEventListener("pointercancel", soltar);
      alSoltar(ev);
    };
    window.addEventListener("pointermove", mover);
    window.addEventListener("pointerup", soltar);
    window.addEventListener("pointercancel", soltar);
  }

  mover(e) {
    const inicio = { x: e.clientX, y: e.clientY, vx: this.vista.x, vy: this.vista.y };
    let movido = false;
    this.el.classList.add("moviendo");
    this.seguir(e, (ev) => {
      if (this.pellizco) return;
      const dx = ev.clientX - inicio.x, dy = ev.clientY - inicio.y;
      if (Math.abs(dx) + Math.abs(dy) > 3) movido = true;
      this.vista.x = inicio.vx + dx;
      this.vista.y = inicio.vy + dy;
      this.aplicarVista();
    }, () => {
      this.el.classList.remove("moviendo");
      if (!movido && !this.pellizco) {
        const habia = this.sel.size || this.cableSel;
        this.sel.clear();
        this.cableSel = null;
        if (habia) this.pintar();
        this.ev.alSeleccionar?.(null);
      }
    });
  }

  empezarPellizco() {
    const [a, b] = [...this.punteros.values()];
    this.pellizco = { d: Math.hypot(a.x - b.x, a.y - b.y), z: this.vista.z };
    const mover = (ev) => {
      if (!this.punteros.has(ev.pointerId)) return;
      this.punteros.set(ev.pointerId, { x: ev.clientX, y: ev.clientY });
      const [p, q] = [...this.punteros.values()];
      if (!q) return;
      const d = Math.hypot(p.x - q.x, p.y - q.y);
      this.zoom((this.pellizco.z * d) / this.pellizco.d / this.vista.z, (p.x + q.x) / 2, (p.y + q.y) / 2);
    };
    const fin = (ev) => {
      this.punteros.delete(ev.pointerId);
      if (this.punteros.size < 2) {
        window.removeEventListener("pointermove", mover);
        window.removeEventListener("pointerup", fin);
        setTimeout(() => { this.pellizco = null; }, 50);
      }
    };
    window.addEventListener("pointermove", mover);
    window.addEventListener("pointerup", fin);
  }

  arrastrarNodo(e, id) {
    if (e.shiftKey) {
      this.sel.has(id) ? this.sel.delete(id) : this.sel.add(id);
    } else if (!this.sel.has(id)) {
      this.sel = new Set([id]);
    }
    this.cableSel = null;
    this.capaNodos.querySelectorAll(".nodo").forEach((el) => el.classList.toggle("seleccionado", this.sel.has(el.dataset.id)));
    const inicio = this.aLienzo(e.clientX, e.clientY);
    const originales = [...this.sel].map((sid) => ({ n: this.nodo(sid), x: this.nodo(sid).x, y: this.nodo(sid).y }));
    let movido = false;
    this.seguir(e, (ev) => {
      const p = this.aLienzo(ev.clientX, ev.clientY);
      const dx = p.x - inicio.x, dy = p.y - inicio.y;
      if (!movido && Math.abs(dx) + Math.abs(dy) < 3 / this.vista.z) return;
      if (!movido) { this.guardarHistoria(); movido = true; }
      for (const o of originales) {
        o.n.x = Math.round((o.x + dx) / REJILLA) * REJILLA;
        o.n.y = Math.round((o.y + dy) / REJILLA) * REJILLA;
        const el = this.capaNodos.querySelector(`[data-id="${CSS.escape(o.n.id)}"]`);
        if (el) { el.style.left = `${o.n.x}px`; el.style.top = `${o.n.y}px`; }
      }
      this.pintarCables();
    }, () => {
      if (movido) this.cambio();
      this.ev.alSeleccionar?.(this.sel.size === 1 ? [...this.sel][0] : null);
    });
  }

  arrastrarNota(e, id) {
    const x = this.nota(id);
    this.notaSel = id;
    this.sel.clear();
    this.capaNodos.querySelectorAll(".seleccionado").forEach((el) => el.classList.remove("seleccionado"));
    this.capaNotas.querySelectorAll(".nota-lienzo").forEach((el) => el.classList.toggle("seleccionada", el.dataset.nota === id));
    this.ev.alSeleccionar?.(null);
    const inicio = this.aLienzo(e.clientX, e.clientY), ox = x.x, oy = x.y;
    const el = e.target.closest(".nota-lienzo");
    let movido = false;
    this.seguir(e, (ev) => {
      const p = this.aLienzo(ev.clientX, ev.clientY);
      const dx = p.x - inicio.x, dy = p.y - inicio.y;
      if (!movido && Math.abs(dx) + Math.abs(dy) < 3 / this.vista.z) return;
      if (!movido) { this.guardarHistoria(); movido = true; }
      x.x = Math.round((ox + dx) / REJILLA) * REJILLA;
      x.y = Math.round((oy + dy) / REJILLA) * REJILLA;
      el.style.left = `${x.x}px`;
      el.style.top = `${x.y}px`;
    }, () => { if (movido) this.cambio(); });
  }

  redimensionarNota(e, id) {
    const x = this.nota(id);
    const inicio = this.aLienzo(e.clientX, e.clientY), w = x.ancho, hh = x.alto;
    const el = e.target.closest(".nota-lienzo");
    this.guardarHistoria();
    this.seguir(e, (ev) => {
      const p = this.aLienzo(ev.clientX, ev.clientY);
      x.ancho = Math.max(144, Math.min(900, Math.round((w + p.x - inicio.x) / REJILLA) * REJILLA));
      x.alto = Math.max(84, Math.min(900, Math.round((hh + p.y - inicio.y) / REJILLA) * REJILLA));
      el.style.width = `${x.ancho}px`;
      el.style.height = `${x.alto}px`;
    }, () => this.cambio());
  }

  arrastrarCable(e, de, salida) {
    e.stopPropagation();
    const n = this.nodo(de);
    const p1 = this.puntoSalida(n, salida);
    this.temporal.style.display = "";
    let objetivo = null;
    this.seguir(e, (ev) => {
      const p = this.aLienzo(ev.clientX, ev.clientY);
      const bajo = document.elementFromPoint(ev.clientX, ev.clientY)?.closest(".puerto.p-entrada, .nodo");
      this.capaNodos.querySelectorAll(".objetivo").forEach((x) => x.classList.remove("objetivo"));
      objetivo = null;
      let p2 = p;
      if (bajo) {
        const nodoEl = bajo.closest(".nodo");
        const destino = this.nodo(nodoEl.dataset.id);
        if (destino && destino.id !== de && this.entradas(destino) > 0) {
          const i = bajo.classList.contains("puerto") ? +bajo.dataset.entrada : 0;
          objetivo = { a: destino.id, entrada: i };
          nodoEl.querySelector(`.puerto.p-entrada[data-entrada="${i}"]`)?.classList.add("objetivo");
          p2 = this.puntoEntrada(destino, i);
        }
      }
      this.temporal.setAttribute("d", this.camino(p1, p2));
    }, (ev) => {
      this.temporal.style.display = "none";
      this.capaNodos.querySelectorAll(".objetivo").forEach((x) => x.classList.remove("objetivo"));
      if (objetivo) {
        const error = this.conectar(de, salida, objetivo.a, objetivo.entrada);
        if (error) this.ev.alAviso?.(error);
      } else if (ev.target.closest?.(".lienzo")) {
        this.ev.alPedirPaleta?.(this.aLienzo(ev.clientX, ev.clientY), { de, salida });
      }
    });
  }

  seleccionarCaja(e) {
    const inicio = this.aLienzo(e.clientX, e.clientY);
    const caja = h("div.caja-seleccion");
    this.capa.append(caja);
    this.seguir(e, (ev) => {
      const p = this.aLienzo(ev.clientX, ev.clientY);
      const x0 = Math.min(p.x, inicio.x), y0 = Math.min(p.y, inicio.y), x1 = Math.max(p.x, inicio.x), y1 = Math.max(p.y, inicio.y);
      Object.assign(caja.style, { left: `${x0}px`, top: `${y0}px`, width: `${x1 - x0}px`, height: `${y1 - y0}px` });
      this.sel = new Set(this.def.nodos.filter((n) => n.x + ANCHO > x0 && n.x < x1 && n.y + this.alto(n) > y0 && n.y < y1).map((n) => n.id));
      this.capaNodos.querySelectorAll(".nodo").forEach((el) => el.classList.toggle("seleccionado", this.sel.has(el.dataset.id)));
    }, () => {
      caja.remove();
      this.ev.alSeleccionar?.(this.sel.size === 1 ? [...this.sel][0] : null);
    });
  }

  alTecla(e) {
    if (e.target !== this.el) return;
    const mod = e.ctrlKey || e.metaKey;
    if ((e.key === "Delete" || e.key === "Backspace") && (this.sel.size || this.cableSel || this.notaSel)) {
      e.preventDefault();
      if (this.notaSel) this.quitarNota(this.notaSel);
      else if (this.sel.size) this.quitar([...this.sel]);
      else {
        const [de, salida, a, entrada] = this.cableSel.split("|");
        this.quitarCable({ de, salida: +salida, a, entrada: +entrada });
      }
    } else if (mod && e.key.toLowerCase() === "z") {
      e.preventDefault();
      e.shiftKey ? this.rehacer() : this.deshacer();
    } else if (mod && e.key.toLowerCase() === "y") {
      e.preventDefault();
      this.rehacer();
    } else if (mod && e.key.toLowerCase() === "a") {
      e.preventDefault();
      this.sel = new Set(this.def.nodos.map((n) => n.id));
      this.pintar();
    } else if (mod && e.key.toLowerCase() === "c") {
      const trozo = this.copiarSeleccion();
      if (trozo) { this.portapapeles = trozo; navigator.clipboard?.writeText(JSON.stringify({ s8s: 1, ...trozo })).catch(() => {}); }
    } else if (mod && e.key.toLowerCase() === "d") {
      e.preventDefault();
      this.pegar(this.copiarSeleccion());
    } else if (e.key.toLowerCase() === "n" && !mod) {
      e.preventDefault();
      const c = this.centro();
      this.anadirNota({ x: c.x - 132, y: c.y - 78 });
    } else if (e.key === "Enter" && this.notaSel) {
      e.preventDefault();
      this.editarNota(this.notaSel);
    } else if (e.key === "1" && !mod) {
      this.encuadrar();
    } else if (e.key === "+" || e.key === "=") {
      this.zoom(1.2);
    } else if (e.key === "-") {
      this.zoom(1 / 1.2);
    } else if (e.key === "Escape") {
      this.sel.clear();
      this.cableSel = null;
      this.notaSel = null;
      this.pintar();
      this.ev.alSeleccionar?.(null);
    } else if (e.key === "Enter" && this.sel.size === 1) {
      this.ev.alAbrir?.([...this.sel][0]);
    } else if (e.key === "Tab" && !mod) {
      e.preventDefault();
      this.ev.alPedirPaleta?.(this.centro());
    }
  }

  // ── la ejecución en directo ────────────────────────────────────────
  limpiarEstados() {
    this.estados = {};
    this.cuentas = {};
    this.gPulsos.replaceChildren();
    this.capaNodos.querySelectorAll(".nodo").forEach((el) => {
      delete el.dataset.estado;
      el.querySelector(".insignia").textContent = "";
      el.querySelector(".pensando").replaceChildren();
    });
    this.pintarCables();
  }

  ponerEstado(el, estado) {
    el.dataset.estado = estado.estado;
    const ins = el.querySelector(".insignia");
    if (estado.estado === "corriendo") ins.innerHTML = `<span class="puntitos"><i></i><i></i><i></i></span>`;
    else if (estado.estado === "error") ins.innerHTML = `${icono("alerta")} Error`;
    else if (estado.estado === "sin_datos") ins.textContent = "Sin datos";
    else {
      const total = (estado.salidas || []).reduce((a, b) => a + b, 0);
      ins.innerHTML = `${icono("check")} ${total.toLocaleString("es-ES")}`;
      ins.title = `${total} elementos · ${estado.ms ?? 0} ms`;
    }
    if (estado.estado !== "corriendo") el.querySelector(".pensando").replaceChildren();
  }

  estado(id, estado) {
    this.estados[id] = estado;
    const el = this.capaNodos.querySelector(`[data-id="${CSS.escape(id)}"]`);
    if (el) this.ponerEstado(el, estado);
  }

  pensando(id, texto) {
    const el = this.capaNodos.querySelector(`[data-id="${CSS.escape(id)}"] .pensando`);
    if (el) el.innerHTML = `<span class="puntitos"><i></i><i></i><i></i></span> ${escapar(texto)}`;
  }

  // Los elementos que salen de un nodo viajan por sus cables como pulsos de luz
  pulsos(id, salidas, animar = true) {
    salidas.forEach((cuenta, i) => { this.cuentas[`${id}|${i}`] = cuenta; });
    this.pintarCables();
    if (!animar || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    salidas.forEach((cuenta, i) => {
      if (!cuenta) return;
      for (const c of this.def.conexiones.filter((x) => x.de === id && x.salida === i)) {
        const camino = this.gCables.querySelector(`[data-clave="${CSS.escape(`${c.de}|${c.salida}|${c.a}|${c.entrada}`)}"] .cable`);
        if (!camino) continue;
        const largo = camino.getTotalLength();
        const n = Math.min(cuenta, 3);
        for (let k = 0; k < n; k++) {
          const punto = document.createElementNS(SVG, "circle");
          punto.classList.add("pulso");
          punto.setAttribute("r", k === 0 ? 5 : 3.5);
          this.gPulsos.append(punto);
          const t0 = performance.now() + k * 140;
          const dur = Math.min(1100, 420 + largo * 0.9);
          const paso = (ahora) => {
            const t = Math.min(1, Math.max(0, (ahora - t0) / dur));
            const e = t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2;
            const p = camino.getPointAtLength(e * largo);
            punto.setAttribute("cx", p.x);
            punto.setAttribute("cy", p.y);
            punto.style.opacity = t <= 0 ? 0 : t > 0.9 ? (1 - t) * 10 : 1;
            if (t < 1) requestAnimationFrame(paso);
            else punto.remove();
          };
          requestAnimationFrame(paso);
        }
      }
    });
  }
}
