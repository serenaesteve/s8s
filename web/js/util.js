// Utilidades comunes: API, DOM, iconos, avisos y fechas.

export class ErrorApi extends Error {
  constructor(mensaje, estado, campo) { super(mensaje); this.estado = estado; this.campo = campo; }
}

export async function api(metodo, ruta, datos) {
  const opciones = { method: metodo, headers: { "X-S8s": "1" }, credentials: "same-origin" };
  if (datos !== undefined) {
    opciones.headers["Content-Type"] = "application/json";
    opciones.body = JSON.stringify(datos);
  }
  let r;
  try {
    r = await fetch(ruta, opciones);
  } catch {
    throw new ErrorApi("No hay conexión con s8s. Revisa tu red y vuelve a probar.", 0);
  }
  let cuerpo = {};
  try { cuerpo = await r.json(); } catch { /* respuesta sin JSON */ }
  if (!r.ok) {
    if (r.status === 401 && ruta !== "/api/entrar") window.dispatchEvent(new CustomEvent("s8s:sin-sesion"));
    throw new ErrorApi(cuerpo.error || `Algo ha fallado (${r.status}).`, r.status, cuerpo.campo);
  }
  return cuerpo;
}

// Respuesta en directo (una línea JSON por evento)
export async function enDirecto(ruta, datos, alEvento) {
  const r = await fetch(ruta, { method: "POST", headers: { "X-S8s": "1", "Content-Type": "application/json" }, body: JSON.stringify(datos) });
  if (!r.ok) {
    let e = {};
    try { e = await r.json(); } catch { /* nada */ }
    throw new ErrorApi(e.error || `Algo ha fallado (${r.status}).`, r.status);
  }
  const lector = r.body.getReader();
  const deco = new TextDecoder();
  let resto = "";
  for (;;) {
    const { value, done } = await lector.read();
    if (done) break;
    resto += deco.decode(value, { stream: true });
    let i;
    while ((i = resto.indexOf("\n")) >= 0) {
      const linea = resto.slice(0, i).trim();
      resto = resto.slice(i + 1);
      if (linea) alEvento(JSON.parse(linea));
    }
  }
  if (resto.trim()) alEvento(JSON.parse(resto));
}

// h("div.clase#id", {atributos}, hijos…)
export function h(etiqueta, atributos, ...hijos) {
  const [base, ...resto] = etiqueta.split(/(?=[.#])/);
  const el = document.createElement(base || "div");
  for (const r of resto) {
    if (r[0] === ".") el.classList.add(r.slice(1));
    else el.id = r.slice(1);
  }
  if (atributos && (typeof atributos !== "object" || atributos instanceof Node || Array.isArray(atributos))) {
    hijos.unshift(atributos);
    atributos = null;
  }
  for (const [k, v] of Object.entries(atributos || {})) {
    if (v === false || v == null) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "html") el.innerHTML = v;
    else if (k === "estilo") el.style.cssText = v;
    else if (k in el && typeof v !== "string" && k !== "list") el[k] = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const hijo of hijos.flat(Infinity)) {
    if (hijo == null || hijo === false) continue;
    el.append(hijo instanceof Node ? hijo : document.createTextNode(String(hijo)));
  }
  return el;
}

export const $ = (sel, raiz = document) => raiz.querySelector(sel);

export function escapar(t) {
  return String(t ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
}

// ── iconos (24×24, trazo) ───────────────────────────────────────────
const TRAZOS = {
  mano: '<path d="M8 13V5.5a1.5 1.5 0 0 1 3 0V11"/><path d="M11 10V4.5a1.5 1.5 0 0 1 3 0V11"/><path d="M14 10.5V6a1.5 1.5 0 0 1 3 0v6.5"/><path d="M17 9.5a1.5 1.5 0 0 1 3 0V14a7 7 0 0 1-7 7h-1.2a6 6 0 0 1-4.6-2.2L4 15.6a1.6 1.6 0 0 1 2.3-2.2L8 15"/>',
  gancho: '<path d="M18 16.5a4.5 4.5 0 1 1-4-7.2"/><path d="m9.5 13.5 3-5.2a3.4 3.4 0 1 0-5.5-.6"/><path d="M6 17.5h7.6"/><circle cx="6" cy="17.5" r="2"/><circle cx="12.3" cy="6.8" r="1.6"/>',
  reloj: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
  vuelta: '<path d="M20 11a8 8 0 0 0-14.3-4.9L4 8"/><path d="M4 3.5V8h4.5"/><path d="M4 13a8 8 0 0 0 14.3 4.9L20 16"/><path d="M20 20.5V16h-4.5"/>',
  formulario: '<rect x="5" y="3.5" width="14" height="17" rx="3"/><path d="M9 8.5h6M9 12h6M9 15.5h3.5"/>',
  carpeta: '<path d="M3.5 7.5a2 2 0 0 1 2-2h3.8l2 2.2h7.2a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2Z"/>',
  rama: '<circle cx="6" cy="12" r="2"/><path d="M8 12h3c2 0 2.5-5 6-5"/><path d="M11 12c2 0 2.5 5 6 5"/><path d="m15 4.5 2.5 2.5L15 9.5"/><path d="m15 14.5 2.5 2.5-2.5 2.5"/>',
  ramas: '<circle cx="5" cy="12" r="2"/><path d="M7 12h12"/><path d="M10 12c1.5 0 2-6 7-6h2M10 12c1.5 0 2 6 7 6h2"/>',
  embudo: '<path d="M4 5h16l-6 7.5V19l-4-2v-4.5Z"/>',
  lapiz: '<path d="M15.5 5.5 18.5 8.5"/><path d="M5 19l1-4L16.5 4.5a2.1 2.1 0 0 1 3 3L9 18Z"/>',
  codigo: '<path d="m8.5 8-4 4 4 4M15.5 8l4 4-4 4M13.5 5.5l-3 13"/>',
  union: '<circle cx="5.5" cy="7" r="1.8"/><circle cx="5.5" cy="17" r="1.8"/><path d="M7.3 7c4.2 0 4.7 5 8.7 5h3M7.3 17c4.2 0 4.7-5 8.7-5"/>',
  separar: '<path d="M4 12h5c3 0 4-6 8-6h3M9 12c3 0 4 6 8 6h3M14 12h6"/>',
  juntar: '<path d="M4 6h3c4 0 5 6 9 6h4M4 18h3c4 0 5-6 9-6M4 12h12"/>',
  ordenar: '<path d="M7 4v16M4 7l3-3 3 3M14 6h6M14 12h4.5M14 18h3"/>',
  pausa: '<circle cx="12" cy="12" r="8.5"/><path d="M10 9v6M14 9v6"/>',
  responder: '<path d="M9 7 4 12l5 5"/><path d="M4 12h10a6 6 0 0 1 6 6v1"/>',
  alto: '<path d="M8.2 3.5h7.6l5.2 5.2v7.6l-5.2 5.2H8.2L3 16.3V8.7Z"/><path d="M12 8v5M12 16.2v.1"/>',
  chispa: '<path d="M12 3c.6 4.6 2.6 6.9 7 7.5-4.4.7-6.4 3-7 7.5-.6-4.5-2.6-6.8-7-7.5 4.4-.6 6.4-2.9 7-7.5Z"/><path d="M19 3.5v3M17.5 5h3"/>',
  pinza: '<path d="M6 4.5 12 12l6-7.5"/><path d="M12 12v8"/><circle cx="12" cy="20" r="1"/><path d="M8.5 15.5h7"/>',
  etiqueta: '<path d="M3.5 12.2V5a1.5 1.5 0 0 1 1.5-1.5h7.2l8.3 8.3a1.5 1.5 0 0 1 0 2.1l-6.4 6.4a1.5 1.5 0 0 1-2.1 0Z"/><circle cx="8" cy="8" r="1.4"/>',
  tarro: '<path d="M7 6h10"/><path d="M8 3.5h8v2.5H8z"/><path d="M7 6c-1.2 1.4-2 3-2 5v6a3.5 3.5 0 0 0 3.5 3.5h7A3.5 3.5 0 0 0 19 17v-6c0-2-.8-3.6-2-5"/><path d="M8.5 13.5h7"/>',
  agente: '<rect x="5" y="7.5" width="14" height="11" rx="4"/><path d="M12 7.5V4.5M10.5 4h3"/><circle cx="9.5" cy="13" r="1.1"/><circle cx="14.5" cy="13" r="1.1"/><path d="M3 12v3M21 12v3"/>',
  globo: '<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c2.4 2.4 3.5 5.2 3.5 8.5s-1.1 6.1-3.5 8.5c-2.4-2.4-3.5-5.2-3.5-8.5S9.6 5.9 12 3.5Z"/>',
  base: '<ellipse cx="12" cy="6" rx="7" ry="2.6"/><path d="M5 6v6c0 1.4 3.1 2.6 7 2.6s7-1.2 7-2.6V6"/><path d="M5 12v6c0 1.4 3.1 2.6 7 2.6s7-1.2 7-2.6v-6"/>',
  nube: '<path d="M7 18.5a4.5 4.5 0 0 1-.6-9 6 6 0 0 1 11.4 1.6 3.8 3.8 0 0 1-.3 7.4Z"/>',
  sobre: '<rect x="3.5" y="5.5" width="17" height="13" rx="3"/><path d="m4.5 7.5 7.5 5.5 7.5-5.5"/>',
  serena: '<rect x="4" y="5" width="16" height="11" rx="2.5"/><path d="M2.5 19h19"/><circle cx="9" cy="10.5" r="1.6"/><path d="M10.6 10.5c2 0 2-2 4-2"/><circle cx="15.6" cy="8.5" r="1"/>',
  mas: '<path d="M12 5v14M5 12h14"/>',
  play: '<path d="M8 5.8v12.4a1 1 0 0 0 1.5.9l9.6-6.2a1 1 0 0 0 0-1.7L9.5 4.9A1 1 0 0 0 8 5.8Z"/>',
  parar: '<rect x="6.5" y="6.5" width="11" height="11" rx="2.5"/>',
  atras: '<path d="M15 5l-7 7 7 7"/>',
  cerrar: '<path d="M6 6l12 12M18 6 6 18"/>',
  papelera: '<path d="M4.5 7h15M10 11v6M14 11v6M6 7l1 11.5A2 2 0 0 0 9 20.5h6a2 2 0 0 0 2-2L18 7M9 7V4.5h6V7"/>',
  copiar: '<rect x="8.5" y="8.5" width="11" height="11" rx="3"/><path d="M15.5 8.5V6.5a2 2 0 0 0-2-2h-7a2 2 0 0 0-2 2v7a2 2 0 0 0 2 2h2"/>',
  check: '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
  alerta: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5v5.5M12 16.2v.1"/>',
  llave: '<circle cx="8" cy="15" r="4"/><path d="m11 12 8.5-8.5M16.5 6.5l2.5 2.5M14 9l2 2"/>',
  usuario: '<circle cx="12" cy="8.5" r="3.8"/><path d="M4.5 20c.8-4 3.8-6 7.5-6s6.7 2 7.5 6"/>',
  zoomMas: '<circle cx="11" cy="11" r="6.5"/><path d="m20 20-4.2-4.2M11 8.5v5M8.5 11h5"/>',
  zoomMenos: '<circle cx="11" cy="11" r="6.5"/><path d="m20 20-4.2-4.2M8.5 11h5"/>',
  encuadrar: '<path d="M4 9V5.5A1.5 1.5 0 0 1 5.5 4H9M15 4h3.5A1.5 1.5 0 0 1 20 5.5V9M20 15v3.5a1.5 1.5 0 0 1-1.5 1.5H15M9 20H5.5A1.5 1.5 0 0 1 4 18.5V15"/>',
  deshacer: '<path d="M9 14 4 9l5-5"/><path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11"/>',
  rehacer: '<path d="m15 14 5-5-5-5"/><path d="M20 9H9.5a5.5 5.5 0 0 0 0 11H13"/>',
  historial: '<path d="M3.5 12a8.5 8.5 0 1 0 2.5-6L3.5 8.5"/><path d="M3.5 4v4.5H8M12 8v4l3 2"/>',
  salir: '<path d="M14 4.5h3.5a2 2 0 0 1 2 2v11a2 2 0 0 1-2 2H14"/><path d="M10 16.5 5.5 12 10 7.5M5.5 12H15"/>',
  luna: '<path d="M19.5 14.5A8 8 0 0 1 9.5 4.5a8 8 0 1 0 10 10Z"/>',
  ojo: '<path d="M2.5 12s3.5-6.5 9.5-6.5 9.5 6.5 9.5 6.5-3.5 6.5-9.5 6.5S2.5 12 2.5 12Z"/><circle cx="12" cy="12" r="2.8"/>',
  descargar: '<path d="M12 4v11M7 10.5l5 5 5-5M5 19.5h14"/>',
  subir: '<path d="M12 15.5v-11M7 9l5-5 5 5M5 19.5h14"/>',
  enchufe: '<path d="M9 3.5v4M15 3.5v4M7 7.5h10v3a5 5 0 0 1-10 0Z"/><path d="M12 15.5v5"/>',
  chat: '<path d="M5 5.5h14a1.5 1.5 0 0 1 1.5 1.5v8.5a1.5 1.5 0 0 1-1.5 1.5h-7.5L7 20.5V17H5a1.5 1.5 0 0 1-1.5-1.5V7A1.5 1.5 0 0 1 5 5.5Z"/><path d="M8 10h8M8 13h5"/>',
  subflujo: '<rect x="3.5" y="4" width="7" height="6" rx="2"/><rect x="13.5" y="14" width="7" height="6" rx="2"/><path d="M7 10v2.5a2 2 0 0 0 2 2h4.5"/><path d="m11.5 12.5 2 2-2 2"/>',
  chincheta: '<path d="M14.5 3.5 20.5 9.5"/><path d="m16 5-5.5 4-3.5-.5L5.5 10l8.5 8.5 1.5-1.5-.5-3.5L19 8"/><path d="M9.5 14.5 4 20"/>',
  nota: '<path d="M5.5 4h13A1.5 1.5 0 0 1 20 5.5V14l-6 6H5.5A1.5 1.5 0 0 1 4 18.5v-13A1.5 1.5 0 0 1 5.5 4Z"/><path d="M14 20v-4.5a1.5 1.5 0 0 1 1.5-1.5H20M8 9h8M8 12.5h4"/>',
  ajustes: '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2.2"/><circle cx="9" cy="17" r="2.2"/>',
  enviar: '<path d="M5 12 3.8 5.2a.8.8 0 0 1 1.1-.9l15 7a.8.8 0 0 1 0 1.4l-15 7a.8.8 0 0 1-1.1-.9Z"/><path d="M5 12h7"/>',
  hasta: '<path d="M5 5.8v12.4a1 1 0 0 0 1.5.9l8.1-5.2a1 1 0 0 0 0-1.8L6.5 4.9A1 1 0 0 0 5 5.8Z"/><path d="M19 5v14"/>',
};

// La cara de serena (la ilustración recortada)
export function caraSerena(clase = "cara-serena") {
  return h(`img.${clase}`, { src: "/img/serena-cara.webp", alt: "", width: "256", height: "256", decoding: "async" });
}

export function icono(nombre, clase = "icono") {
  return `<svg class="${clase}" viewBox="0 0 24 24" aria-hidden="true">${TRAZOS[nombre] || TRAZOS.chispa}</svg>`;
}

export function iconoEl(nombre, clase) {
  const t = document.createElement("template");
  t.innerHTML = icono(nombre, clase);
  return t.content.firstChild;
}

export const LOGO = `<svg viewBox="0 0 32 32" aria-hidden="true">
  <path d="M11.5 16c5 0 4.5-8 9.5-8M11.5 16c5 0 4.5 8 9.5 8" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" opacity=".4"/>
  <rect x="2.5" y="11.5" width="9" height="9" rx="2.6" fill="var(--marca)"/>
  <rect x="21" y="4" width="8" height="8" rx="2.2" fill="none" stroke="currentColor" stroke-width="1.8"/>
  <rect x="21" y="20" width="8" height="8" rx="2.2" fill="none" stroke="currentColor" stroke-width="1.8"/></svg>`;

// ── avisos ──────────────────────────────────────────────────────────
export function avisar(texto, tipo = "bien") {
  let caja = $(".avisos");
  if (!caja) {
    caja = h("div.avisos", { role: "status", "aria-live": "polite" });
    document.body.append(caja);
  }
  const el = h(`div.aviso.cristal${tipo === "error" ? ".error" : ""}`, { html: icono(tipo === "error" ? "alerta" : "check") });
  el.append(texto);
  caja.append(el);
  setTimeout(() => { el.style.transition = "opacity .3s"; el.style.opacity = "0"; setTimeout(() => el.remove(), 320); }, tipo === "error" ? 6000 : 3200);
}

// ── fechas ──────────────────────────────────────────────────────────
export function fechaDe(texto) {
  return texto ? new Date(String(texto).replace(" ", "T")) : null;
}

export function relativo(texto) {
  const d = fechaDe(texto);
  if (!d || Number.isNaN(+d)) return "";
  const s = (Date.now() - d) / 1000;
  if (s < 50) return "hace un momento";
  if (s < 3600) return `hace ${Math.round(s / 60)} min`;
  if (s < 86400) return `hace ${Math.round(s / 3600)} h`;
  if (s < 7 * 86400) return `hace ${Math.round(s / 86400)} d`;
  return d.toLocaleDateString("es-ES", { day: "numeric", month: "short" });
}

export function hora(texto) {
  const d = fechaDe(texto);
  return d ? d.toLocaleString("es-ES", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "";
}

export function duracion(ms) {
  if (ms == null) return "";
  if (ms < 1000) return `${ms} ms`;
  if (ms < 60000) return `${(ms / 1000).toFixed(1).replace(".", ",")} s`;
  return `${Math.floor(ms / 60000)} min ${Math.round((ms % 60000) / 1000)} s`;
}

export function plural(n, uno, varios) {
  return `${n.toLocaleString("es-ES")} ${n === 1 ? uno : varios}`;
}

// Gota que se desliza bajo el elemento marcado de un grupo de segmentos
export function colocarGota(grupo) {
  let gota = grupo.querySelector(".gota-selector");
  if (!gota) {
    gota = h("span.gota-selector");
    grupo.prepend(gota);
  }
  const activo = grupo.querySelector('[aria-current="page"], [aria-selected="true"]');
  if (!activo) { gota.style.opacity = "0"; return; }
  gota.style.opacity = "1";
  gota.style.width = `${activo.offsetWidth}px`;
  gota.style.transform = `translateX(${activo.offsetLeft}px)`;
}

// JSON coloreado
export function jsonBonito(valor) {
  const texto = JSON.stringify(valor, null, 2) ?? "null";
  return escapar(texto).replace(/(&quot;(?:[^&]|&(?!quot;))*?&quot;)(\s*:)?|\b(true|false|null)\b|(-?\d+(?:\.\d+)?(?:e[+-]?\d+)?)/g,
    (m, cadena, dosPuntos, logico, numero) => {
      if (cadena) return dosPuntos ? `<span class="k">${cadena}</span>${dosPuntos}` : `<span class="s">${cadena}</span>`;
      if (logico) return `<span class="b">${logico}</span>`;
      return `<span class="n">${numero}</span>`;
    });
}

export async function copiar(texto) {
  try {
    await navigator.clipboard.writeText(texto);
    avisar("Copiado");
  } catch {
    avisar("No se ha podido copiar: selecciónalo y cópialo a mano.", "error");
  }
}
