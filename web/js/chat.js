// El chat con serena: un flujo que empieza por el disparador «Chat». Sirve en el editor (panel) y a pantalla completa (/chat/N).
import { api, enDirecto, h, icono, avisar, caraSerena, escapar, LOGO } from "./util.js";
import { confirmar } from "./vistas.js";

const clave = (fid) => `s8s-chat-${fid}`;
const nuevaSesion = () => Array.from(crypto.getRandomValues(new Uint8Array(12)), (b) => b.toString(16).padStart(2, "0")).join("");

// **negrita**, `código` y saltos de línea; todo lo demás, escapado
function formato(texto) {
  return escapar(texto)
    .replace(/`([^`\n]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>");
}

const NOMBRES_HERRAMIENTA = {
  calculadora: "calculadora", fecha_hora: "fecha y hora", leer_web: "leer una web", memoria_leer: "su memoria", memoria_guardar: "guardar en memoria",
  info_sistema: "estado del equipo", procesos: "procesos", listar_archivos: "tus archivos", buscar_archivos: "buscar archivos",
  leer_archivo: "leer un archivo", escribir_archivo: "escribir un archivo", crear_carpeta: "crear una carpeta", mover_archivo: "mover",
  borrar_archivo: "la papelera", ejecutar_comando: "un comando", abrir: "abrir algo",
  aviso: "un aviso", leer_portapapeles: "el portapapeles", escribir_portapapeles: "el portapapeles",
};

export function montarChat(caja, fid, opciones = {}) {
  let sesion = localStorage.getItem(clave(fid)) || nuevaSesion();
  localStorage.setItem(clave(fid), sesion);
  let ocupado = false;

  const subtitulo = h("small", "Cargando…");
  const lista = h("ol.chat-mensajes", { "aria-live": "polite", "aria-label": "Conversación con serena" });
  const entrada = h("textarea.chat-entrada", { rows: 1, maxlength: "4000", placeholder: "Escribe a serena…", "aria-label": "Mensaje para serena" });
  const enviar = h("button.chat-enviar", { type: "submit", "aria-label": "Enviar", title: "Enviar (Intro)", html: icono("enviar") });
  const form = h("form.chat-pie", entrada, enviar);
  const cabeza = h("div.chat-cabeza",
    h("div.chat-quien", caraSerena("chat-cara"), h("div", h("strong", "serena"), subtitulo)),
    h("div.chat-botones",
      h("button.boton-icono", { type: "button", "aria-label": "Conversación nueva", title: "Conversación nueva", html: icono("mas"), onclick: nueva }),
      h("button.boton-icono", { type: "button", "aria-label": "Borrar esta conversación", title: "Borrar esta conversación", html: icono("papelera"), onclick: borrar }),
      opciones.alCerrar ? h("button.boton-icono", { type: "button", "aria-label": "Cerrar el chat", html: icono("cerrar"), onclick: opciones.alCerrar }) : null));
  caja.append(cabeza, lista, form);

  function burbuja(rol, texto, { pasos = [], saludo = false, error = false } = {}) {
    const li = h(`li.msg.msg-${rol}${error ? ".msg-error" : ""}${saludo ? ".msg-saludo" : ""}`);
    if (rol === "serena") li.append(caraSerena("msg-cara"));
    const cuerpo = h("div.msg-cuerpo", h("div.msg-texto", { html: formato(texto) }));
    if (pasos?.length) {
      cuerpo.append(h("ul.msg-pasos", { "aria-label": "Lo que ha usado" }, ...pasos.map((p) => h("li", { class: p.ok === false ? "mal" : "" },
        h("span", { html: icono(p.ok === false ? "alerta" : "check") }), NOMBRES_HERRAMIENTA[p.herramienta] || p.herramienta))));
    }
    li.append(cuerpo);
    return li;
  }

  function bajar() { lista.scrollTop = lista.scrollHeight; }

  async function cargar() {
    try {
      const r = await api("GET", `/api/flujos/${fid}/chat/${sesion}`);
      subtitulo.textContent = r.flujo.nombre;
      lista.replaceChildren(burbuja("serena", r.bienvenida, { saludo: true }),
        ...r.mensajes.map((m) => burbuja(m.rol, m.texto, { pasos: m.pasos })));
      bajar();
      opciones.alCargar?.(r);
    } catch (e) {
      lista.replaceChildren(burbuja("serena", e.message, { error: true }));
    }
  }

  async function nueva() {
    sesion = nuevaSesion();
    localStorage.setItem(clave(fid), sesion);
    await cargar();
    entrada.focus();
  }

  async function borrar() {
    if (!(await confirmar("¿Borrar esta conversación?", "serena olvidará lo hablado en ella. Las ejecuciones del flujo se quedan.", "Borrar"))) return;
    try {
      await api("DELETE", `/api/flujos/${fid}/chat/${sesion}`);
      await cargar();
    } catch (e) { avisar(e.message, "error"); }
  }

  function ajustarAlto() {
    entrada.style.height = "auto";
    entrada.style.height = `${Math.min(entrada.scrollHeight, 160)}px`;
  }

  async function mandar() {
    const texto = entrada.value.trim();
    if (!texto || ocupado) return;
    ocupado = true;
    enviar.disabled = true;
    entrada.value = "";
    ajustarAlto();
    lista.append(burbuja("persona", texto));
    const estado = h("small.msg-estado", "Pensando…");
    const escribiendo = h("li.msg.msg-serena.escribiendo", caraSerena("msg-cara"),
      h("div.msg-cuerpo", h("span.puntitos", h("i"), h("i"), h("i")), estado));
    lista.append(escribiendo);
    bajar();
    let respondido = false;
    try {
      await enDirecto(`/api/flujos/${fid}/chat`, { mensaje: texto, sesion, definicion: opciones.definicion?.() ?? undefined }, (ev) => {
        opciones.alEvento?.(ev);
        if (ev.tipo === "agente") estado.textContent = ev.estado === "pensando" ? `Pensando · paso ${ev.paso}` : `Usa ${NOMBRES_HERRAMIENTA[ev.herramienta] || ev.herramienta}…`;
        else if (ev.tipo === "serena") estado.textContent = "En tu ordenador…";
        else if (ev.tipo === "subflujo") estado.textContent = `En «${ev.flujo}»…`;
        else if (ev.tipo === "respuesta") {
          respondido = true;
          escribiendo.replaceWith(burbuja("serena", ev.texto, { pasos: ev.pasos, error: ev.estado !== "bien" }));
        } else if (ev.tipo === "error") {
          respondido = true;
          escribiendo.replaceWith(burbuja("serena", ev.error, { error: true }));
        }
        bajar();
      });
    } catch (e) {
      respondido = true;
      escribiendo.replaceWith(burbuja("serena", e.message, { error: true }));
    }
    if (!respondido) escribiendo.replaceWith(burbuja("serena", "Se ha cortado la conexión antes de que terminara.", { error: true }));
    ocupado = false;
    enviar.disabled = false;
    bajar();
    entrada.focus();
  }

  form.addEventListener("submit", (e) => { e.preventDefault(); mandar(); });
  entrada.addEventListener("input", ajustarAlto);
  entrada.addEventListener("keydown", (e) => {
    e.stopPropagation();
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); mandar(); }
  });
  cargar();
  return { enfocar: () => entrada.focus(), recargar: cargar };
}

// La página del chat, para hablar con serena desde el móvil
export async function paginaChat(raiz, fid, app) {
  document.title = "serena · s8s";
  const caja = h("section.chat-caja.cristal", { "aria-label": "Chat con serena" });
  const nombre = h("p.chat-retrato-flujo", "Cargando…");
  raiz.replaceChildren(h("main.chat-pagina", { id: "principal" },
    h("header.chat-pagina-cabeza",
      h("a.logo", { href: "/flujos", "data-enlace": "", "aria-label": "s8s, tus flujos", html: `${LOGO}<em>s8s</em>` }),
      h("a.boton.boton-secundario", { href: `/flujo/${fid}`, "data-enlace": "", html: `${icono("rama")} Ver el flujo` })),
    h("aside.chat-retrato", { "aria-label": "Con quién hablas" },
      caraSerena(),
      h("div", h("h2", "serena"), nombre),
      h("ul",
        h("li", "Contesta ejecutando este flujo, con las herramientas que tenga."),
        h("li", "En tu ordenador, te pregunta antes de cambiar nada."),
        h("li", "Recuerda lo que habláis en esta conversación."))),
    caja));
  const chat = montarChat(caja, fid, { alCargar: (r) => { nombre.textContent = `Flujo «${r.flujo.nombre}»`; document.title = `${r.flujo.nombre} · serena`; } });
  chat.enfocar();
  void app;
}
