// El editor de un flujo: lienzo + barra + paleta + ficha + chat + ajustes + ejecuciones y versiones.
import { api, enDirecto, h, icono, avisar, hora, duracion, relativo, colocarGota, ErrorApi } from "./util.js";
import { Lienzo, ANCHO } from "./lienzo.js";
import { Ficha } from "./ficha.js";
import { montarChat } from "./chat.js";
import { dialogoCredencial, confirmar, miniatura } from "./vistas.js";

const MODOS = { prueba: "En el editor", manual: "A mano", webhook: "Webhook", horario: "A su hora", intervalo: "Intervalo",
  sondeo: "Algo nuevo", chat: "Chat", subflujo: "Desde otro flujo", fallo: "Por un fallo" };

export async function abrirEditor(raiz, fid, app) {
  const [flujo, creds, equipos, lista] = await Promise.all([
    api("GET", `/api/flujos/${fid}`), api("GET", "/api/credenciales"), api("GET", "/api/equipos"), api("GET", "/api/flujos")]);
  const recursos = { credenciales: creds.credenciales, tiposCredencial: creds.tipos, equipos, flujos: lista.flujos };
  const estado = { activo: flujo.activo, nombre: flujo.nombre, corriendo: null, datos: null, viendo: null, pendiente: null, guardando: false };
  document.title = `${flujo.nombre} · s8s`;

  const editor = h("main.editor", { id: "principal" });
  raiz.replaceChildren(editor);

  // ── barra superior ──
  const nombre = h("input.nombre-flujo", { value: flujo.nombre, "aria-label": "Nombre del flujo", maxlength: "80", spellcheck: "false" });
  const guardado = h("span.guardado", { "aria-live": "polite" }, "Guardado");
  const activo = h("input.conmutador", { type: "checkbox", checked: flujo.activo, "aria-label": "Activo" });
  const botonEjecutar = h("button.boton.boton-principal.boton-ejecutar", { type: "button", html: `${icono("play")}<span>Ejecutar</span>`, title: "Ejecutar (Ctrl + Intro)" });
  const deshacer = h("button.boton-icono", { type: "button", "aria-label": "Deshacer (Ctrl + Z)", title: "Deshacer (Ctrl + Z)", html: icono("deshacer"), disabled: true });
  const rehacer = h("button.boton-icono", { type: "button", "aria-label": "Rehacer (Ctrl + Mayús + Z)", title: "Rehacer", html: icono("rehacer"), disabled: true });
  const botonHistorial = h("button.boton-icono", { type: "button", "aria-label": "Ejecuciones y versiones", title: "Ejecuciones y versiones", html: icono("historial") });
  const botonAjustes = h("button.boton-icono", { type: "button", "aria-label": "Ajustes del flujo", title: "Ajustes del flujo", html: icono("ajustes") });
  const botonChat = h("button.boton.boton-secundario.boton-chat", { type: "button", html: `${icono("chat")}<span>Chat</span>`, title: "Hablar con este flujo", hidden: true });
  editor.append(h("div.barra.barra-arriba",
    h("div.grupo.cristal",
      h("button.boton-icono", { type: "button", "aria-label": "Volver a tus flujos", html: icono("atras"), onclick: () => salir("/flujos") }),
      nombre, guardado),
    h("div.grupo.cristal",
      deshacer, rehacer, botonHistorial, botonAjustes,
      h("label.activo-control", { title: "Activo: sus webhooks, horarios y sondeos funcionan solos" }, h("span", "Activo"), activo),
      botonChat, botonEjecutar)));

  // ── zoom ──
  const porcentaje = h("span.duracion", { estilo: "min-width:44px;text-align:center" }, "100 %");
  const lienzo = new Lienzo(editor, app.catalogo, {
    alCambiar: () => programarGuardado(),
    alHistoria: (atras, adelante) => { deshacer.disabled = !atras; rehacer.disabled = !adelante; },
    alSeleccionar: (id) => {
      if (id) { cerrarPaneles("ficha"); ficha.abrir(id); } else ficha.cerrar();
    },
    alAbrir: (id) => { ficha.pestana = "ajustes"; ficha.abrir(id); },
    alPedirPaleta: (punto, desde) => abrirPaleta(punto, desde),
    alAviso: (t) => avisar(t, "error"),
    alZoom: (z) => { porcentaje.textContent = `${Math.round(z * 100)} %`; },
    alPintar: (n) => {
      ayuda.hidden = n > 0 || (lienzo?.def.notas?.length ?? 0) > 0;
      botonChat.hidden = !lienzo?.def.nodos.some((x) => x.tipo === "chat_mensaje");
      if (botonChat.hidden && chat) cerrarPaneles();
    },
  });
  editor.append(h("div.barra.barra-abajo.cristal",
    h("button.boton-icono", { type: "button", "aria-label": "Alejar", html: icono("zoomMenos"), onclick: () => lienzo.zoom(1 / 1.2) }),
    porcentaje,
    h("button.boton-icono", { type: "button", "aria-label": "Acercar", html: icono("zoomMas"), onclick: () => lienzo.zoom(1.2) }),
    h("button.boton-icono", { type: "button", "aria-label": "Ver todo el flujo (1)", title: "Ver todo (1)", html: icono("encuadrar"), onclick: () => lienzo.encuadrar() }),
    h("button.boton-icono", { type: "button", "aria-label": "Añadir una nota (N)", title: "Añadir una nota (N)", html: icono("nota"),
      onclick: () => { const c = lienzo.centro(); lienzo.anadirNota({ x: c.x - 132, y: c.y - 78 }); } })));
  const botonAnadir = h("button.boton-anadir.cristal", { type: "button", "aria-label": "Añadir un nodo (Tab)", title: "Añadir un nodo (Tab)", html: icono("mas"),
    onclick: () => abrirPaleta() });
  const ayuda = h("div.ayuda-lienzo", h("strong", "Un lienzo en blanco"), h("span", "Pulsa + o Tab para añadir el primer nodo, o N para una nota."));
  editor.append(botonAnadir, ayuda);

  const ficha = new Ficha(editor, {
    lienzo, gancho: flujo.gancho, flujoId: fid, recursos: () => recursos, activo: () => estado.activo,
    datosNodo: (id) => estado.datos?.nodos?.[id] ?? null,
    alCerrar: () => { lienzo.sel.clear(); lienzo.pintar(); ficha.cerrar(); },
    alAviso: avisar,
    ejecutar: () => ejecutar(),
    ejecutarHasta: (id) => ejecutar({ hasta: id }),
    irA: (ruta) => salir(ruta),
    alNuevaCredencial: async (tipo) => {
      const id = await dialogoCredencial(recursos.tiposCredencial, null, tipo);
      if (id) recursos.credenciales = (await api("GET", "/api/credenciales")).credenciales;
      return id;
    },
  });
  lienzo.cargar(flujo.definicion);

  // ── guardar ──
  let temporizador = null;
  function programarGuardado() {
    guardado.textContent = "Sin guardar";
    guardado.classList.remove("error");
    clearTimeout(temporizador);
    temporizador = setTimeout(guardar, 700);
  }

  async function guardar(conVersion = false) {
    clearTimeout(temporizador);
    temporizador = null;
    if (estado.guardando) { estado.pendiente = conVersion ? "version" : true; return; }
    estado.guardando = true;
    guardado.textContent = "Guardando…";
    try {
      const r = await api("PUT", `/api/flujos/${fid}`, { nombre: nombre.value.trim() || estado.nombre, definicion: lienzo.obtener(), version: conVersion || undefined });
      guardado.textContent = "Guardado";
      if (r.aviso) { avisar(r.aviso, "error"); estado.activo = r.activo; activo.checked = r.activo; }
      if (conVersion && r.version) avisar("Versión guardada: la tienes en el historial.");
      if (historial?.dataset.pestana === "versiones") pintarHistorial();
    } catch (e) {
      guardado.textContent = "No se ha guardado";
      guardado.classList.add("error");
      avisar(e.message, "error");
    } finally {
      estado.guardando = false;
      if (estado.pendiente) { const v = estado.pendiente === "version"; estado.pendiente = false; guardar(v); }
    }
  }

  nombre.addEventListener("change", () => {
    if (!nombre.value.trim()) nombre.value = estado.nombre;
    estado.nombre = nombre.value.trim();
    document.title = `${estado.nombre} · s8s`;
    guardar();
  });
  nombre.addEventListener("keydown", (e) => { if (e.key === "Enter") nombre.blur(); });
  deshacer.addEventListener("click", () => lienzo.deshacer());
  rehacer.addEventListener("click", () => lienzo.rehacer());

  activo.addEventListener("change", async () => {
    if (temporizador) await guardar();
    try {
      const r = await api("POST", `/api/flujos/${fid}/activo`, { activo: activo.checked });
      estado.activo = r.activo;
      avisar(r.activo ? "Activo: sus disparadores ya funcionan solos." : "Desactivado.");
      ficha.refrescar();
    } catch (e) {
      activo.checked = !activo.checked;
      avisar(e.message, "error");
    }
  });

  // ── paneles laterales (uno a la vez) ──
  let paleta = null, historial = null, ajustes = null, chat = null;
  function cerrarPaneles(salvo) {
    if (salvo !== "paleta" && paleta) { paleta.remove(); paleta = null; }
    if (salvo !== "historial" && historial) { historial.remove(); historial = null; }
    if (salvo !== "ajustes" && ajustes) { ajustes.remove(); ajustes = null; }
    if (salvo !== "chat" && chat) { chat.remove(); chat = null; botonChat.setAttribute("aria-pressed", "false"); }
  }

  function abrirPaleta(punto, desde) {
    cerrarPaneles("paleta");
    paleta?.remove();
    ficha.cerrar();
    const buscador = h("input.entrada", { type: "search", placeholder: "Buscar nodo…", "aria-label": "Buscar nodo" });
    const listaNodos = h("div.paleta-lista");
    const hayDisparador = lienzo.def.nodos.some((n) => app.catalogo.porTipo[n.tipo].disparador);
    const pintarLista = () => {
      const q = buscador.value.trim().toLowerCase().normalize("NFD").replace(/\p{M}/gu, "");
      const encaja = (texto) => !q || texto.toLowerCase().normalize("NFD").replace(/\p{M}/gu, "").includes(q);
      const familias = app.catalogo.familias.filter((f) => !desde || f.id !== "disparador");
      // si ya hay disparador, primero lo demás
      familias.sort((a, b) => (hayDisparador ? (a.id === "disparador") - (b.id === "disparador") : 0));
      listaNodos.replaceChildren(...familias.flatMap((f) => {
        const nodos = app.catalogo.nodos.filter((t) => t.familia === f.id && encaja(`${t.nombre} ${t.descripcion} ${t.tipo}`));
        if (!nodos.length) return [];
        return [h("h3.etiqueta-mayus", f.nombre), ...nodos.map((t) => h("button.paleta-nodo", { type: "button", "data-familia": t.familia,
          onclick: () => elegir(t.tipo) },
          h("span.disco", { html: icono(t.icono) }), h("span", h("strong", t.nombre), h("small", t.descripcion))))];
      }));
      if (!desde && encaja("nota adhesiva comentario texto")) {
        listaNodos.append(h("h3.etiqueta-mayus", "En el lienzo"), h("button.paleta-nodo.paleta-nota", { type: "button", onclick: () => {
          const p = punto || (() => { const c = lienzo.centro(); return { x: c.x - 132, y: c.y - 78 }; })();
          cerrarPaneles();
          lienzo.anadirNota(p);
        } }, h("span.disco", { html: icono("nota") }), h("span", h("strong", "Nota adhesiva"), h("small", "Un texto en el lienzo para explicar una parte del flujo (tecla N)."))));
      }
      if (!listaNodos.children.length) listaNodos.append(h("p.sin-datos", "Ningún nodo encaja con esa búsqueda."));
    };
    const elegir = (tipo) => {
      let p = punto;
      if (!p) {
        const sel = lienzo.sel.size === 1 ? lienzo.nodo([...lienzo.sel][0]) : null;
        if (sel && !desde && app.catalogo.porTipo[tipo].entradas > 0) {
          desde = { de: sel.id, salida: 0 };
          p = { x: sel.x + ANCHO + 90, y: sel.y + lienzo.alto(sel) / 2 };
        } else {
          p = lienzo.centro();
          p.x -= ANCHO / 2;
        }
      }
      const n = lienzo.anadirNodo(tipo, p, desde);
      cerrarPaneles();
      ficha.pestana = "ajustes";
      ficha.abrir(n.id);
    };
    buscador.addEventListener("input", pintarLista);
    buscador.addEventListener("keydown", (e) => {
      if (e.key === "Escape") cerrarPaneles();
      if (e.key === "Enter") listaNodos.querySelector(".paleta-nodo")?.click();
      if (e.key === "ArrowDown") { e.preventDefault(); listaNodos.querySelector(".paleta-nodo")?.focus(); }
    });
    paleta = h("aside.paleta.cristal", { "aria-label": "Añadir un nodo" },
      h("div.paleta-cabeza", h("div.hoja-cabeza", h("h2.titulo", desde ? "¿Qué va después?" : "Añadir un nodo"),
        h("button.boton-icono", { type: "button", "aria-label": "Cerrar", html: icono("cerrar"), onclick: () => cerrarPaneles() })), buscador),
      listaNodos);
    paleta.addEventListener("keydown", (e) => {
      if (e.key === "Escape") { cerrarPaneles(); lienzo.el.focus(); }
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        const botones = [...listaNodos.querySelectorAll(".paleta-nodo")];
        const i = botones.indexOf(document.activeElement);
        if (i >= 0) { e.preventDefault(); botones[Math.max(0, Math.min(botones.length - 1, i + (e.key === "ArrowDown" ? 1 : -1)))].focus(); }
      }
    });
    editor.append(paleta);
    pintarLista();
    buscador.focus();
  }

  // ── lo que pasa mientras corre (en el editor o desde el chat) ──
  function alEventoEjecucion(ev) {
    if (ev.tipo === "inicio") {
      salirDeVista();
      lienzo.limpiarEstados();
      estado.corriendo = ev.ejecucion;
    } else if (ev.tipo === "nodo_inicio") lienzo.estado(ev.nodo, { estado: "corriendo" });
    else if (ev.tipo === "nodo_fin") {
      lienzo.estado(ev.nodo, ev);
      if (ev.estado !== "error" && ev.salidas) lienzo.pulsos(ev.nodo, ev.salidas);
    } else if (ev.tipo === "agente") {
      lienzo.pensando(ev.nodo, ev.estado === "pensando" ? `pensando · paso ${ev.paso}` : `usa ${ev.herramienta}`);
    } else if (ev.tipo === "serena") {
      lienzo.pensando(ev.nodo, "en tu ordenador…");
    } else if (ev.tipo === "subflujo") {
      lienzo.pensando(ev.nodo, `en «${ev.flujo}»…`);
    }
  }

  async function cargarDatos(eid) {
    if (!eid) return;
    try {
      estado.datos = (await api("GET", `/api/ejecuciones/${eid}`)).datos;
      ficha.refrescar();
      if (historial) pintarHistorial();
    } catch { /* sin datos */ }
  }

  // ── ejecutar ──
  async function ejecutar({ hasta } = {}) {
    if (estado.corriendo) {
      try { await api("POST", `/api/ejecuciones/${estado.corriendo}/parar`); } catch (e) { avisar(e.message, "error"); }
      return;
    }
    if (temporizador) await guardar();
    salirDeVista();
    lienzo.limpiarEstados();
    estado.datos = null;
    botonEjecutar.dataset.corriendo = "";
    botonEjecutar.innerHTML = `${icono("parar")}<span>Parar</span>`;
    let fin = null;
    try {
      await enDirecto(`/api/flujos/${fid}/ejecutar`, { definicion: lienzo.obtener(), hasta }, (ev) => {
        if (ev.tipo === "fin" || ev.tipo === "error") fin = ev;
        else alEventoEjecucion(ev);
      });
    } catch (e) {
      fin = { tipo: "error", error: e.message };
    }
    const eid = estado.corriendo ?? fin?.ejecucion;
    estado.corriendo = null;
    delete botonEjecutar.dataset.corriendo;
    botonEjecutar.innerHTML = `${icono("play")}<span>Ejecutar</span>`;
    if (fin?.estado === "bien") avisar(hasta ? `Hecho hasta «${lienzo.nodo(hasta)?.nombre ?? "ahí"}» en ${duracion(fin.ms)}.` : `Hecho en ${duracion(fin.ms)}.`);
    else if (fin?.estado === "parada") avisar("Ejecución parada.", "error");
    else if (fin) avisar(fin.error || "El flujo ha fallado.", "error");
    await cargarDatos(eid);
  }
  botonEjecutar.addEventListener("click", () => ejecutar());

  // ── chat ──
  botonChat.addEventListener("click", () => {
    if (chat) return cerrarPaneles();
    cerrarPaneles("chat");
    ficha.cerrar();
    chat = h("aside.chat-panel.cristal", { "aria-label": "Chat con serena" });
    editor.append(chat);
    botonChat.setAttribute("aria-pressed", "true");
    let eid = null;
    montarChat(chat, fid, {
      definicion: () => lienzo.obtener(),
      alCerrar: () => cerrarPaneles(),
      alEvento: (ev) => {
        if (ev.tipo === "inicio") eid = ev.ejecucion;
        if (ev.tipo === "fin") { estado.corriendo = null; cargarDatos(eid); } else alEventoEjecucion(ev);
      },
    }).enfocar();
    // que el panel no tape el flujo que vas a ver correr
    if (innerWidth > 720) requestAnimationFrame(() => lienzo.encuadrar(chat.offsetWidth + 32));
  });

  // ── ajustes del flujo ──
  botonAjustes.addEventListener("click", () => {
    if (ajustes) return cerrarPaneles();
    cerrarPaneles("ajustes");
    ficha.cerrar();
    const a = lienzo.def.ajustes || {};
    const elegirEquipo = h("select.entrada", { "aria-label": "Avisarme en el ordenador" },
      h("option", { value: "" }, "No, gracias"),
      ...recursos.equipos.map((e) => h("option", { value: e.id, selected: String(e.id) === String(a.avisar_equipo) }, `Sí, en ${e.nombre}`)));
    const deErrores = recursos.flujos.filter((f) => f.errores && f.id !== fid);
    const elegirFlujo = h("select.entrada", { "aria-label": "Flujo de errores" },
      h("option", { value: "" }, "Ninguno"),
      ...deErrores.map((f) => h("option", { value: f.id, selected: String(f.id) === String(a.flujo_errores) }, f.nombre)));
    const cambiar = (clave, valor) => lienzo.cambiarAjustes({ [clave]: valor ? Number(valor) : null });
    elegirEquipo.addEventListener("change", () => cambiar("avisar_equipo", elegirEquipo.value));
    elegirFlujo.addEventListener("change", () => cambiar("flujo_errores", elegirFlujo.value));
    const atajos = [["Tab", "Añadir un nodo"], ["N", "Añadir una nota"], ["Ctrl + Intro", "Ejecutar"], ["Ctrl + S", "Guardar una versión"],
      ["Ctrl + Z", "Deshacer"], ["Ctrl + C / V / D", "Copiar, pegar, duplicar"], ["Supr", "Quitar lo elegido"], ["1", "Ver todo el flujo"],
      ["Mayús + arrastrar", "Elegir varios"]];
    ajustes = h("aside.ajustes-flujo.cristal", { "aria-label": "Ajustes del flujo" },
      h("div.hoja-cabeza", h("h2.titulo", "Ajustes del flujo"),
        h("button.boton-icono", { type: "button", "aria-label": "Cerrar", html: icono("cerrar"), onclick: () => cerrarPaneles() })),
      h("section", h("h3.etiqueta-mayus", "Si falla cuando arranca solo"),
        h("p.ayuda", "Para los webhooks, horarios y sondeos. Lo que pruebas en el editor ya lo ves aquí."),
        h("label.campo", "Avisarme en el ordenador", elegirEquipo,
          recursos.equipos.length ? h("small", "serena te enseña un aviso con el flujo, el nodo y el error.")
                                  : h("small", "Aún no tienes ningún ordenador con serena. ", h("button.enlace", { type: "button", onclick: () => salir("/ordenadores") }, "Instalarla"))),
        h("label.campo", "Lanzar mi flujo de errores", elegirFlujo,
          h("small", deErrores.length ? "Recibe el flujo, el nodo que falló y el error, y hace con ello lo que quieras."
                                      : "Un flujo que empiece por «Cuando falla un flujo». Hay una plantilla: «Avisos de fallos»."))),
      h("section", h("h3.etiqueta-mayus", "Atajos"),
        h("dl.atajos", ...atajos.flatMap(([k, v]) => [h("dt", h("kbd", k)), h("dd", v)]))));
    editor.append(ajustes);
    elegirEquipo.focus();
  });

  // ── ejecuciones y versiones ──
  async function pintarHistorial() {
    if (!historial) return;
    const listaHist = historial.querySelector(".historial-lista");
    const pestana = historial.dataset.pestana;
    try {
      if (pestana === "versiones") {
        const filas = await api("GET", `/api/flujos/${fid}/versiones`);
        if (!filas.length) {
          listaHist.replaceChildren(h("li.sin-datos", "Todavía no hay versiones. Se guarda una sola cada 10 minutos de cambios, al activarlo y con Ctrl + S."));
          return;
        }
        listaHist.replaceChildren(...filas.map((v) => h("li", h("button.version", { type: "button", onclick: () => restaurar(v) },
          h("div.miniatura", miniatura(v.nodos, v.conexiones, app.catalogo, 96, 40)),
          h("span", h("time", hora(v.creado_en)), h("small", `${v.motivo} · ${v.nodos.length} nodos`))))));
        return;
      }
      const filas = await api("GET", `/api/flujos/${fid}/ejecuciones`);
      if (!filas.length) {
        listaHist.replaceChildren(h("li.sin-datos", "Todavía no se ha ejecutado."));
        return;
      }
      listaHist.replaceChildren(...filas.map((f) => h("li", h("button", { type: "button", "aria-current": String(estado.viendo === f.id), onclick: () => verEjecucion(f.id) },
        h("span", { class: `estado-punto ${f.estado}` }, f.estado),
        h("span", h("time", hora(f.inicio)), " · ", MODOS[f.modo] || f.modo),
        h("span.duracion", duracion(f.duracion_ms)),
        h("small", f.error || (f.estado === "corriendo" ? "En marcha…" : `#${f.id} · ${relativo(f.inicio)}`))))));
    } catch (e) {
      listaHist.replaceChildren(h("li.sin-datos", e.message));
    }
  }

  async function restaurar(v) {
    if (!(await confirmar(`¿Volver a la versión de ${hora(v.creado_en)}?`,
      "Lo que tienes ahora se guarda antes como versión. También puedes deshacerlo con Ctrl + Z.", "Volver a esta versión"))) return;
    try {
      if (temporizador) await guardar();
      const r = await api("POST", `/api/flujos/${fid}/versiones/${v.id}/restaurar`);
      salirDeVista();
      lienzo.reemplazar(r.definicion);
      estado.activo = r.activo;
      activo.checked = r.activo;
      avisar(`Has vuelto a la versión de ${hora(r.desde)}.`);
      pintarHistorial();
    } catch (e) { avisar(e.message, "error"); }
  }

  botonHistorial.addEventListener("click", () => {
    if (historial) return cerrarPaneles();
    cerrarPaneles("historial");
    ficha.cerrar();
    const pestanas = h("div.segmentos", { role: "tablist", "aria-label": "Historial" },
      ...[["ejecuciones", "Ejecuciones"], ["versiones", "Versiones"]].map(([k, t]) => h("button", { type: "button", role: "tab", "data-k": k,
        "aria-selected": String(k === "ejecuciones"), onclick: (e) => {
          historial.dataset.pestana = k;
          pestanas.querySelectorAll("button").forEach((b) => b.setAttribute("aria-selected", String(b === e.currentTarget)));
          colocarGota(pestanas);
          pintarHistorial();
        } }, t)));
    historial = h("aside.historial.cristal", { "aria-label": "Ejecuciones y versiones", "data-pestana": "ejecuciones" },
      h("div.hoja-cabeza", { estilo: "padding:12px 8px 10px 14px;align-items:center" }, h("h2.titulo", "Historial"),
        h("button.boton-icono", { type: "button", "aria-label": "Cerrar", html: icono("cerrar"), onclick: () => cerrarPaneles() })),
      h("div", { estilo: "padding:0 10px 8px" }, pestanas),
      h("ul.historial-lista"));
    editor.append(historial);
    requestAnimationFrame(() => colocarGota(pestanas));
    pintarHistorial();
  });

  let banda = null;
  async function verEjecucion(eid) {
    try {
      const e = await api("GET", `/api/ejecuciones/${eid}`);
      estado.viendo = eid;
      estado.datos = e.datos;
      lienzo.limpiarEstados();
      for (const [id, d] of Object.entries(e.datos?.nodos || {})) {
        const totales = (d.salidas || []).map((s) => s.total);
        lienzo.estado(id, { estado: d.estado, salidas: totales, ms: d.ms });
        if (d.estado !== "error") lienzo.pulsos(id, totales, false);
      }
      banda?.remove();
      banda = h("div.viendo.cristal", h("span", `Viendo la ejecución #${e.id} · ${hora(e.inicio)}`),
        h("button.boton.boton-secundario", { type: "button", estilo: "min-height:32px", onclick: salirDeVista }, "Volver al lienzo"));
      editor.append(banda);
      pintarHistorial();
      ficha.refrescar();
    } catch (err) {
      avisar(err.message, "error");
    }
  }

  function salirDeVista() {
    if (!estado.viendo) return;
    estado.viendo = null;
    estado.datos = null;
    banda?.remove();
    banda = null;
    lienzo.limpiarEstados();
    ficha.refrescar();
    if (historial) pintarHistorial();
  }

  // ── teclado y salida ──
  const teclas = (e) => {
    const mod = e.ctrlKey || e.metaKey;
    if (mod && e.key === "Enter") { e.preventDefault(); ejecutar(); }
    else if (mod && e.key.toLowerCase() === "s") { e.preventDefault(); guardar(true); }
    else if (mod && e.key.toLowerCase() === "v" && document.activeElement === lienzo.el) {
      if (lienzo.portapapeles) lienzo.pegar(lienzo.portapapeles);
      else navigator.clipboard?.readText().then((t) => { try { const d = JSON.parse(t); if (d.s8s) lienzo.pegar(d); } catch { /* no es nuestro */ } }).catch(() => {});
    }
  };
  document.addEventListener("keydown", teclas);
  const antesDeSalir = (e) => { if (temporizador || estado.guardando) { e.preventDefault(); e.returnValue = ""; } };
  window.addEventListener("beforeunload", antesDeSalir);

  async function salir(ruta) {
    if (temporizador) await guardar();
    app.navegar(ruta);
  }

  lienzo.el.focus();
  return () => {
    document.removeEventListener("keydown", teclas);
    window.removeEventListener("beforeunload", antesDeSalir);
    if (temporizador) guardar();
  };
}

export { ErrorApi };
