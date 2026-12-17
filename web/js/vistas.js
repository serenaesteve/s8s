// Pantallas fuera del editor: acceso, flujos, credenciales, ordenadores y cuenta.
import { api, h, icono, avisar, relativo, hora, plural, copiar, LOGO, colocarGota } from "./util.js";

const COLORES = { disparador: "var(--f-disparador)", ia: "var(--f-ia)", logica: "var(--f-logica)", apps: "var(--f-apps)", serena: "var(--f-serena)" };

// ── marco común ─────────────────────────────────────────────────────
export function marco(raiz, app, actual) {
  const nav = h("nav.segmentos", { "aria-label": "Secciones" },
    ...[["/flujos", "Flujos"], ["/credenciales", "Credenciales"], ["/ordenadores", "Ordenadores"]].map(([ruta, texto]) =>
      h("a", { href: ruta, "aria-current": actual === ruta ? "page" : null, "data-enlace": "" }, texto)));
  const yo = app.yo;
  const cabecera = h("header.cabecera",
    h("a.logo", { href: "/flujos", "data-enlace": "", "aria-label": "s8s, tus flujos", html: `${LOGO}<em>s8s</em>` }),
    nav,
    h("a.cuenta-boton.cristal", { href: "/cuenta", "data-enlace": "", "aria-current": actual === "/cuenta" ? "page" : null },
      h("span", yo.nombre.split(" ")[0]), h("span.inicial", { "aria-hidden": "true" }, yo.nombre.trim()[0]?.toUpperCase() || "·")));
  const contenido = h("main.contenido", { id: "principal" });
  raiz.replaceChildren(h("a.salto", { href: "#principal" }, "Saltar al contenido"), h("div.marco", cabecera, contenido));
  requestAnimationFrame(() => colocarGota(nav));
  return contenido;
}

// ── miniatura del grafo ─────────────────────────────────────────────
export function miniatura(nodos, conexiones, catalogo, ancho = 210, alto = 78) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", `0 0 ${ancho} ${alto}`);
  svg.setAttribute("aria-hidden", "true");
  if (!nodos.length) return svg;
  const xs = nodos.map((n) => n.x), ys = nodos.map((n) => n.y);
  const x0 = Math.min(...xs), y0 = Math.min(...ys), x1 = Math.max(...xs) + 224, y1 = Math.max(...ys) + 66;
  const k = Math.min((ancho - 20) / (x1 - x0), (alto - 16) / (y1 - y0), 0.22);
  const ox = (ancho - (x1 - x0) * k) / 2, oy = (alto - (y1 - y0) * k) / 2;
  const P = (n) => ({ x: ox + (n.x - x0) * k, y: oy + (n.y - y0) * k, w: 224 * k, h: 66 * k });
  const por = Object.fromEntries(nodos.map((n) => [n.id, n]));
  let d = "";
  for (const c of conexiones) {
    if (!por[c.de] || !por[c.a]) continue;
    const a = P(por[c.de]), b = P(por[c.a]);
    const ax = a.x + a.w, ay = a.y + a.h / 2, bx = b.x, by = b.y + b.h / 2, dx = Math.max(8, (bx - ax) / 2);
    d += `<path d="M${ax},${ay} C${ax + dx},${ay} ${bx - dx},${by} ${bx},${by}" fill="none" stroke="var(--cable)" stroke-width="1.4"/>`;
  }
  for (const n of nodos) {
    const p = P(n), fam = catalogo.porTipo[n.tipo]?.familia || "logica";
    d += `<rect x="${p.x}" y="${p.y}" width="${p.w}" height="${p.h}" rx="${p.h / 5}" fill="var(--superficie)" stroke="var(--cristal-borde)"/>`;
    d += `<rect x="${p.x + p.h * .2}" y="${p.y + p.h * .2}" width="${p.h * .6}" height="${p.h * .6}" rx="${p.h * .14}" fill="${COLORES[fam]}"/>`;
  }
  svg.innerHTML = d;
  return svg;
}

// ── acceso ──────────────────────────────────────────────────────────
const DEMO = `<svg viewBox="0 0 620 210" role="img" aria-label="Un flujo de ejemplo: a las 9:00, el agente revisa tus descargas con serena y te avisa.">
  <g fill="none" stroke="var(--cable)" stroke-width="2.2">
    <path id="c1" d="M150 105 C185 105 185 60 220 60"/><path id="c2" d="M150 105 C185 105 185 150 220 150"/>
    <path id="c3" d="M370 60 C405 60 405 105 440 105"/><path id="c4" d="M370 150 C405 150 405 105 440 105"/></g>
  ${[["20", "105", "f-disparador", "A las 9:00", "cada laborable", "reloj"], ["220", "60", "f-ia", "Agente", "ordena Descargas", "agente"],
     ["220", "150", "f-serena", "serena", "estado del portátil", "serena"], ["440", "105", "f-serena", "Aviso", "en tu pantalla", "chispa"]]
    .map(([x, y, c, t, s]) => `<g transform="translate(${x} ${+y - 26})">
      <rect width="150" height="52" rx="8" fill="var(--superficie)" stroke="var(--cristal-borde)"/>
      <rect x="11" y="12" width="28" height="28" rx="6" style="fill: oklch(from var(--${c}) var(--tinte-l) var(--tinte-c) h); stroke: oklch(from var(--${c}) var(--tinte-borde-l) .05 h)"/>
      <circle cx="25" cy="26" r="4" style="fill: oklch(from var(--${c}) var(--tinte-tinta-l) c h)"/>
      <text x="50" y="23" font-size="12.5" font-weight="600" fill="var(--tinta)" font-family="DM Sans">${t}</text>
      <text x="50" y="38" font-size="10.5" fill="var(--tinta-3)" font-family="DM Sans">${s}</text></g>`).join("")}
  ${["c1", "c2", "c3", "c4"].map((c, i) => `<circle class="pulso" r="4.5" visibility="hidden"><set attributeName="visibility" to="visible" begin="${i < 2 ? 0 : 1.1}s"/><animateMotion dur="2.6s" begin="${i < 2 ? 0 : 1.1}s" repeatCount="indefinite" keyPoints="0;1;1" keyTimes="0;.42;1" calcMode="spline" keySplines=".4 0 .2 1;0 0 1 1"><mpath href="#${c}"/></animateMotion></circle>`).join("")}
</svg>`;

export function acceso(raiz, modo, app) {
  const registro = modo === "registro";
  document.title = registro ? "Crear cuenta · s8s" : "Entrar · s8s";
  const error = h("p.error-campo", { role: "alert" });
  const campos = [];
  const campo = (nombre, etiqueta, tipo, auto, extra = {}) => {
    const input = h("input.entrada", { name: nombre, type: tipo, autocomplete: auto, required: true, ...extra });
    const msg = h("span.error-campo");
    campos.push({ nombre, input, msg });
    return h("label.campo", etiqueta, input, msg);
  };
  const boton = h("button.boton.boton-principal", { type: "submit" }, registro ? "Crear mi cuenta" : "Entrar");
  const form = h("form.form", { novalidate: true },
    registro ? campo("nombre", "Cómo te llamas", "text", "name", { maxlength: "80" }) : null,
    campo("correo", "Correo", "email", "email", { inputmode: "email" }),
    campo("contrasena", "Contraseña", "password", registro ? "new-password" : "current-password", registro ? { minlength: "8" } : {}),
    registro ? h("small.ayuda", "8 caracteres como mínimo.") : null,
    error, boton);
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    error.textContent = "";
    campos.forEach((c) => { c.msg.textContent = ""; c.input.removeAttribute("aria-invalid"); });
    const datos = Object.fromEntries(campos.map((c) => [c.nombre, c.input.value]));
    boton.disabled = true;
    boton.textContent = registro ? "Creando…" : "Entrando…";
    try {
      await api("POST", registro ? "/api/registro" : "/api/entrar", datos);
      await app.recargarYo();
      app.navegar("/flujos");
    } catch (err) {
      const c = campos.find((x) => x.nombre === err.campo);
      if (c) { c.msg.textContent = err.message; c.input.setAttribute("aria-invalid", "true"); c.input.focus(); } else error.textContent = err.message;
      boton.disabled = false;
      boton.textContent = registro ? "Crear mi cuenta" : "Entrar";
    }
  });
  raiz.replaceChildren(h("main.acceso", { id: "principal" },
    h("section.acceso-relato",
      h("a.logo", { href: "/", html: `${LOGO}<em>s8s</em>` }),
      h("h1.titulo", { html: "Dibuja el trabajo.<br><b>Míralo correr.</b>" }),
      h("p", "s8s une nodos con cables: un disparador, la IA que decide, tus apps y serena, que hace las tareas en tu propio ordenador. Al ejecutarlo ves los datos viajar de nodo en nodo."),
      h("div.demo.cristal", { html: DEMO }),
      h("ul.puntos-serena",
        h("li", "IA en el propio servidor (qwen2.5:7b): lo que pasa por tus flujos no sale a ninguna empresa."),
        h("li", "serena trabaja en tu ordenador y te pregunta antes de cambiar nada."),
        h("li", "Se conecta con SBD, sforms, scloud, el correo y cualquier API."))),
    h("section.acceso-caja.cristal",
      h("h2.titulo", registro ? "Crea tu cuenta" : "Hola de nuevo"),
      form,
      h("p.cambiar-modo", registro ? "¿Ya tienes cuenta? " : "¿Es tu primera vez? ",
        h("a.enlace", { href: registro ? "/entrar" : "/registro", "data-enlace": "" }, registro ? "Entra" : "Crea una cuenta")),
      h("p.cambiar-modo.ayuda", h("a.enlace", { href: "/privacidad.html" }, "Qué se guarda y dónde")))));
  (campos[0]?.input)?.focus();
}

// ── flujos ──────────────────────────────────────────────────────────
export async function flujos(raiz, app) {
  document.title = "Tus flujos · s8s";
  const cont = marco(raiz, app, "/flujos");
  const datos = await api("GET", "/api/flujos");
  const importar = h("input", { type: "file", accept: ".json,application/json", hidden: true });
  importar.addEventListener("change", async () => {
    const f = importar.files[0];
    if (!f) return;
    try {
      const d = JSON.parse(await f.text());
      const r = await api("POST", "/api/flujos", { definicion: d.definicion || d, nombre: d.nombre || f.name.replace(/\.json$/, "") });
      app.navegar(`/flujo/${r.id}`);
    } catch (e) {
      avisar(e instanceof SyntaxError ? "Ese archivo no es un JSON de s8s." : e.message, "error");
    }
  });
  cont.append(h("div.encabezado",
    h("div", h("h1.titulo", "Tus flujos"), h("p", datos.flujos.length
      ? `${plural(datos.flujos.length, "flujo", "flujos")}, ${plural(datos.flujos.filter((f) => f.activo).length, "activo", "activos")}.`
      : "Un flujo es un dibujo de lo que quieres que pase, de principio a fin.")),
    h("div.encabezado-acciones",
      h("button.boton.boton-secundario", { type: "button", html: `${icono("subir")} Importar`, onclick: () => importar.click() }),
      h("button.boton.boton-principal", { type: "button", html: `${icono("mas")} Nuevo flujo`, onclick: () => nuevoFlujo(app, datos.plantillas) })),
    importar));
  if (!datos.flujos.length) {
    cont.append(h("div.vacio.cristal", h("h2.titulo", "Aún no hay ningún flujo"),
      h("p", "Empieza con una plantilla (ordenar tus Descargas con el agente, un parte diario del portátil…) o con el lienzo en blanco."),
      h("button.boton.boton-principal", { type: "button", html: `${icono("mas")} Crear el primero`, onclick: () => nuevoFlujo(app, datos.plantillas) })));
    return;
  }
  cont.append(h("ul.flujos", ...datos.flujos.map((f) => {
    const interruptor = h("input.conmutador", { type: "checkbox", checked: f.activo, "aria-label": `Activar «${f.nombre}»` });
    const texto = h("span.activo-texto", f.activo ? "Activo" : "Pausado");
    interruptor.addEventListener("click", (e) => e.stopPropagation());
    interruptor.addEventListener("change", async () => {
      try {
        const r = await api("POST", `/api/flujos/${f.id}/activo`, { activo: interruptor.checked });
        texto.textContent = r.activo ? "Activo" : "Pausado";
      } catch (e) {
        interruptor.checked = !interruptor.checked;
        avisar(e.message, "error");
      }
    });
    const ultima = f.ultima;
    return h("li", h("a.flujo-fila.cristal", { href: `/flujo/${f.id}`, "data-enlace": "" },
      h("div.miniatura", miniatura(f.nodos, f.conexiones, app.catalogo)),
      h("div", h("h2", f.nombre), h("div.flujo-meta",
        h("span", plural(f.nodos.length, "nodo", "nodos")),
        ultima ? h("span", { class: `estado-punto ${ultima.estado}` }, `${{ bien: "Bien", error: "Falló", parada: "Parada", corriendo: "En marcha" }[ultima.estado]} ${relativo(ultima.inicio)}`)
               : h("span", "Sin ejecutar"),
        h("span", `Cambiado ${relativo(f.cambiado_en)}`))),
      h("div.flujo-acciones", { onclick: (e) => e.preventDefault() },
        f.chat ? h("button.boton.boton-secundario.boton-hablar", { type: "button", html: `${icono("chat")}<span>Hablar</span>`, title: "Hablar con serena en este flujo",
          "aria-label": `Hablar con serena en «${f.nombre}»`,
          onclick: (e) => { e.preventDefault(); e.stopPropagation(); app.navegar(`/chat/${f.id}`); } }) : null,
        texto, interruptor,
        h("button.boton-icono", { type: "button", "aria-label": `Duplicar «${f.nombre}»`, html: icono("copiar"), title: "Duplicar",
          onclick: async (e) => { e.preventDefault(); e.stopPropagation(); await api("POST", `/api/flujos/${f.id}/copia`); flujos(raiz, app); } }),
        h("button.boton-icono", { type: "button", "aria-label": `Exportar «${f.nombre}»`, html: icono("descargar"), title: "Exportar JSON",
          onclick: async (e) => { e.preventDefault(); e.stopPropagation(); exportar(f.id); } }),
        h("button.boton-icono", { type: "button", "aria-label": `Borrar «${f.nombre}»`, html: icono("papelera"), title: "Borrar",
          onclick: async (e) => {
            e.preventDefault(); e.stopPropagation();
            if (await confirmar(`¿Borrar «${f.nombre}»?`, "Se borran también sus ejecuciones y su memoria. No se puede deshacer.", "Borrar")) {
              await api("DELETE", `/api/flujos/${f.id}`);
              avisar("Flujo borrado.");
              flujos(raiz, app);
            }
          } }))));
  })));
}

async function exportar(fid) {
  const f = await api("GET", `/api/flujos/${fid}`);
  const blob = new Blob([JSON.stringify({ s8s: 1, nombre: f.nombre, definicion: f.definicion }, null, 2)], { type: "application/json" });
  const a = h("a", { href: URL.createObjectURL(blob), download: `${f.nombre.replace(/[^\w\- áéíóúñ]+/gi, "").trim() || "flujo"}.json` });
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

function nuevoFlujo(app, plantillas) {
  const dialogo = h("dialog.hoja", { "aria-labelledby": "titulo-nuevo" });
  const definiciones = {};
  const lista = h("div.plantillas");
  dialogo.append(h("div.hoja-cuerpo",
    h("div.hoja-cabeza", h("div", h("h2.titulo#titulo-nuevo", "Nuevo flujo"), h("p.ayuda", "Empieza de cero o con un ejemplo que ya funciona.")),
      h("button.boton-icono", { type: "button", "aria-label": "Cerrar", html: icono("cerrar"), onclick: () => dialogo.close() })),
    lista));
  dialogo.addEventListener("close", () => dialogo.remove());
  document.body.append(dialogo);
  dialogo.showModal();
  // las miniaturas salen de las definiciones reales de las plantillas
  api("GET", "/api/plantillas").catch(() => null).then((r) => {
    for (const p of r?.plantillas || []) definiciones[p.id] = p.definicion;
    lista.replaceChildren(...plantillas.map((p) => h("button.plantilla", { type: "button", onclick: async () => {
      try {
        const r2 = await api("POST", "/api/flujos", { plantilla: p.id });
        dialogo.close();
        app.navegar(`/flujo/${r2.id}`);
      } catch (e) { avisar(e.message, "error"); }
    } }, h("div.miniatura", definiciones[p.id] ? miniatura(definiciones[p.id].nodos, definiciones[p.id].conexiones, app.catalogo, 230, 78) : ""),
      h("strong", p.nombre), h("small", p.descripcion))));
  });
}

export function confirmar(titulo, texto, accion = "Sí") {
  return new Promise((resolver) => {
    const d = h("dialog.hoja", { estilo: "width:min(94vw,420px)" });
    d.append(h("form.hoja-cuerpo", { method: "dialog" }, h("h2.titulo", titulo), h("p", texto),
      h("div.hoja-pie", h("button.boton.boton-secundario", { value: "no" }, "Cancelar"), h("button.boton.boton-peligro", { value: "si" }, accion))));
    d.addEventListener("close", () => { resolver(d.returnValue === "si"); d.remove(); });
    document.body.append(d);
    d.showModal();
  });
}

// ── credenciales ────────────────────────────────────────────────────
const ICONO_CREDENCIAL = { soffice: "nube", sbd: "base", smtp: "sobre", cabecera: "llave" };

export function dialogoCredencial(tipos, existente, tipoInicial) {
  return new Promise((resolver) => {
    const d = h("dialog.hoja", { "aria-labelledby": "titulo-cred" });
    let tipo = existente?.tipo || tipoInicial || Object.keys(tipos)[0];
    const camposCaja = h("div.form");
    const nombre = h("input.entrada", { value: existente?.nombre || "", maxlength: "80", required: true, placeholder: "Ej.: Mi cuenta de soffice" });
    const selector = h("select.entrada", { disabled: !!existente }, ...Object.entries(tipos).map(([k, t]) => h("option", { value: k, selected: k === tipo }, t.nombre)));
    const error = h("p.error-campo", { role: "alert" });
    const pintarCampos = () => {
      camposCaja.replaceChildren(...tipos[tipo].campos.map((c) => h("label.campo", c.etiqueta,
        h("input.entrada", { name: c.nombre, type: c.tipo || "text", autocomplete: c.secreto ? "new-password" : "off",
          value: existente?.visibles?.[c.nombre] ?? c.defecto ?? "", placeholder: existente && c.secreto ? "•••••• (se queda como está)" : "" }))));
    };
    selector.addEventListener("change", () => { tipo = selector.value; pintarCampos(); });
    pintarCampos();
    const form = h("form.hoja-cuerpo",
      h("div.hoja-cabeza", h("h2.titulo#titulo-cred", existente ? "Cambiar credencial" : "Nueva credencial"),
        h("button.boton-icono", { type: "button", "aria-label": "Cerrar", html: icono("cerrar"), onclick: () => d.close() })),
      h("label.campo", "Tipo", selector), h("label.campo", "Nombre", nombre), camposCaja,
      h("p.ayuda", "Se guarda cifrada en el servidor. Las contraseñas no se vuelven a enseñar."),
      error,
      h("div.hoja-pie", h("button.boton.boton-secundario", { type: "button", onclick: () => d.close() }, "Cancelar"),
        h("button.boton.boton-principal", { type: "submit" }, "Guardar credencial")));
    let resultado = null;
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const datos = Object.fromEntries([...camposCaja.querySelectorAll("input")].map((i) => [i.name, i.value]));
      try {
        const r = existente
          ? await api("PUT", `/api/credenciales/${existente.id}`, { nombre: nombre.value, datos })
          : await api("POST", "/api/credenciales", { nombre: nombre.value, tipo, datos });
        resultado = r.id;
        avisar("Credencial guardada.");
        d.close();
      } catch (err) {
        error.textContent = err.message;
      }
    });
    d.append(form);
    d.addEventListener("close", () => { resolver(resultado); d.remove(); });
    document.body.append(d);
    d.showModal();
    nombre.focus();
  });
}

export async function credenciales(raiz, app) {
  document.title = "Credenciales · s8s";
  const cont = marco(raiz, app, "/credenciales");
  const { credenciales: lista, tipos } = await api("GET", "/api/credenciales");
  const recargar = () => credenciales(raiz, app);
  cont.append(h("div.encabezado",
    h("div", h("h1.titulo", "Credenciales"), h("p", "Las llaves con las que tus flujos entran en tus apps. Van cifradas y solo las usan tus nodos.")),
    h("button.boton.boton-principal", { type: "button", html: `${icono("mas")} Nueva credencial`,
      onclick: async () => { if (await dialogoCredencial(tipos)) recargar(); } })));
  if (!lista.length) {
    cont.append(h("div.vacio.cristal", h("h2.titulo", "Sin credenciales"),
      h("p", "Para leer respuestas de sforms, guardar en scloud, consultar tu SBD o mandar correos, guarda aquí su cuenta o su clave.")));
    return;
  }
  cont.append(h("ul.tarjetas", ...lista.map((c) => h("li.tarjeta.cristal",
    h("span.disco", { estilo: "--c: var(--f-apps)", html: icono(ICONO_CREDENCIAL[c.tipo] || "llave") }),
    h("div.tarjeta-texto", h("strong", c.nombre), h("span", `${tipos[c.tipo]?.nombre || c.tipo} · ${Object.values(c.visibles).filter(Boolean)[0] || ""}`)),
    h("button.boton.boton-secundario", { type: "button", onclick: async () => { if (await dialogoCredencial(tipos, c)) recargar(); } }, "Cambiar"),
    h("button.boton-icono", { type: "button", "aria-label": `Borrar ${c.nombre}`, html: icono("papelera"), onclick: async () => {
      if (await confirmar(`¿Borrar «${c.nombre}»?`, "Los nodos que la usan dejarán de funcionar hasta que elijas otra.", "Borrar")) {
        await api("DELETE", `/api/credenciales/${c.id}`);
        recargar();
      }
    } })))));
}

// ── ordenadores (serena) ────────────────────────────────────────────
export async function ordenadores(raiz, app) {
  document.title = "Ordenadores · s8s";
  const cont = marco(raiz, app, "/ordenadores");
  const equipos = await api("GET", "/api/equipos");
  const recargar = () => ordenadores(raiz, app);
  const origen = location.origin;
  const instalar = `curl -fsSL ${origen}/serena/instalar.sh | bash`;
  const codigoCaja = h("div");
  const pedirCodigo = async () => {
    try {
      const r = await api("POST", "/api/equipos/codigo");
      const orden = `serena emparejar ${origen} ${r.codigo}`;
      const cuenta = h("span.duracion");
      const caduca = Date.now() + 10 * 60 * 1000;
      const tic = () => {
        const s = Math.max(0, Math.round((caduca - Date.now()) / 1000));
        cuenta.textContent = s ? `Caduca en ${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}` : "Ha caducado: pide otro.";
        if (s && codigoCaja.isConnected) setTimeout(tic, 1000);
      };
      codigoCaja.replaceChildren(h("div.codigo-grande", { "aria-label": `Código ${r.codigo.split("").join(" ")}` }, r.codigo), cuenta,
        h("div.orden-copiar", h("code", orden), h("button.boton-icono", { type: "button", "aria-label": "Copiar la orden", html: icono("copiar"), onclick: () => copiar(orden) })));
      tic();
      esperarEquipo(equipos.length);
    } catch (e) { avisar(e.message, "error"); }
  };
  const esperarEquipo = async (antes) => {
    for (let i = 0; i < 120 && codigoCaja.isConnected; i++) {
      await new Promise((r) => setTimeout(r, 5000));
      try {
        const ahora = await api("GET", "/api/equipos");
        if (ahora.length > antes) {
          const nuevo = ahora.find((e) => !equipos.some((v) => v.id === e.id));
          avisar(nuevo?.conectado ? "Ordenador emparejado y serena conectada. Dale a Probar." : "Ordenador emparejado. Falta ponerla en marcha: escribe «serena» en esa terminal.");
          return recargar();
        }
      } catch { return; }
    }
  };
  const lista = equipos.length
    ? h("ul.tarjetas", ...equipos.map((e) => h("li.tarjeta.cristal",
        h("span.disco", { estilo: "--c: var(--f-serena)", html: icono("serena") }),
        h("div.tarjeta-texto", h("strong", e.nombre),
          h("span", h("span", { class: `conexion${e.conectado ? " si" : ""}` }, e.conectado ? "Conectada" : "Sin conexión"),
            ` · ${e.sistema || "sistema desconocido"}`),
          e.conectado ? null : h("p.tarjeta-pista", "serena no está en marcha en ese ordenador. Arráncala escribiendo ", h("code", "serena"),
            " en una terminal o ábrela desde las aplicaciones", e.ultimo_contacto ? ` (la última vez que llamó fue ${relativo(e.ultimo_contacto)}).` : ".")),
        h("button.boton.boton-secundario", { type: "button", onclick: async (ev) => {
          const b = ev.currentTarget;
          b.disabled = true;
          try {
            const r = await api("POST", `/api/equipos/${e.id}/probar`);
            const i = r.info;
            avisar(`${i.equipo}: CPU ${i.cpu_pct ?? "?"} %, memoria ${i.memoria?.uso_pct ?? "?"} %, disco ${i.disco?.uso_pct ?? "?"} %${i.bateria ? `, batería ${i.bateria.pct} %` : ""}.`);
          } catch (err) { avisar(err.message, "error"); }
          b.disabled = false;
        } }, "Probar"),
        h("button.boton-icono", { type: "button", "aria-label": `Quitar ${e.nombre}`, html: icono("papelera"), onclick: async () => {
          if (await confirmar(`¿Quitar «${e.nombre}»?`, "serena dejará de recibir tareas en ese ordenador. Para volver a usarla habrá que emparejarla otra vez.", "Quitar")) {
            await api("DELETE", `/api/equipos/${e.id}`);
            recargar();
          }
        } }))))
    : h("div.vacio.vacio-serena.cristal",
        h("img.cara-serena", { src: "/img/serena-cara.webp", alt: "serena", width: "256", height: "256", decoding: "async" }),
        h("h2.titulo", "serena aún no está en ningún ordenador"),
        h("p", "Instálala en tu portátil y empareja con un código: así tus flujos y el agente pueden ordenar archivos, lanzar comandos o avisarte en la pantalla."));
  cont.append(h("div.encabezado", h("div.encabezado-serena", equipos.length ? h("img.cara-serena.cara-grande", { src: "/img/serena-cara.webp", alt: "", width: "256", height: "256" }) : null,
    h("div", h("h1.titulo", "Ordenadores"),
      h("p", "Donde vive serena, tu agente personal. Ella llama a s8s y no abre ningún puerto en tu equipo.")))));
  // la tarjeta cambia a «Conectada» en cuanto serena llama, sin recargar a mano
  const firma = (l) => l.map((e) => `${e.id}:${e.conectado ? 1 : 0}`).join();
  (async () => {
    const antes = firma(equipos);
    while (equipos.length && cont.isConnected) {
      await new Promise((r) => setTimeout(r, 4000));
      if (!cont.isConnected || codigoCaja.childElementCount || document.hidden) continue;
      try { if (firma(await api("GET", "/api/equipos")) !== antes) return recargar(); } catch { return; }
    }
  })();
  cont.append(h("div.dos-columnas", h("section", { "aria-label": "Ordenadores emparejados" }, lista),
    h("ol.pasos.cristal", { "aria-label": "Instalar serena" },
      h("li", h("div", h("h3", "Instálala en tu ordenador"), h("p", "Ubuntu u otro Linux con escritorio. Abre una terminal y pega:"),
        h("div.orden-copiar", h("code", instalar), h("button.boton-icono", { type: "button", "aria-label": "Copiar la orden de instalación", html: icono("copiar"), onclick: () => copiar(instalar) })))),
      h("li", h("div", h("h3", "Emparéjala con tu cuenta"), h("p", "Pide un código (vale 10 minutos) y escribe la orden que sale en la misma terminal. serena se pone en marcha sola y vuelve a arrancar cada vez que inicias sesión."),
        h("button.boton.boton-principal", { type: "button", estilo: "margin-top:10px", html: `${icono("enchufe")} Pedir código`, onclick: pedirCodigo }), codigoCaja)),
      h("li", h("div", h("h3", "Tú decides qué hace"),
        h("p", "Listar, buscar y leer lo hace sola. Escribir, mover, borrar (a la papelera), ejecutar comandos, abrir programas y hacer capturas te lo pregunta con una ventana, salvo lo que marques como «Permitir siempre». Nunca toca .ssh, .gnupg, llaveros ni perfiles del navegador."))))));
}

// ── cuenta ──────────────────────────────────────────────────────────
export function cuenta(raiz, app) {
  document.title = "Tu cuenta · s8s";
  const cont = marco(raiz, app, "/cuenta");
  const nombre = h("input.entrada", { value: app.yo.nombre, autocomplete: "name", maxlength: "80" });
  const actual = h("input.entrada", { type: "password", autocomplete: "current-password" });
  const nueva = h("input.entrada", { type: "password", autocomplete: "new-password", minlength: "8" });
  const error = h("p.error-campo", { role: "alert" });
  const tema = localStorage.getItem("s8s-tema") || "sistema";
  const temas = h("div.segmentos.cristal", { role: "radiogroup", "aria-label": "Tema" },
    ...[["sistema", "Como el sistema"], ["claro", "Claro"], ["oscuro", "Oscuro"]].map(([k, t]) => h("button", { type: "button", role: "radio",
      "aria-selected": String(tema === k), "aria-checked": String(tema === k), onclick: () => { app.ponerTema(k); cuenta(raiz, app); } }, t)));
  requestAnimationFrame(() => colocarGota(temas));
  const form = h("form.form.cristal", { estilo: "padding:24px;border-radius:var(--radio-grande);max-width:520px" },
    h("label.campo", "Nombre", nombre),
    h("label.campo", "Contraseña actual", actual, h("small", "Solo si vas a cambiarla.")),
    h("label.campo", "Contraseña nueva", nueva, h("small", "8 caracteres como mínimo. Se cierran tus otras sesiones.")),
    error, h("button.boton.boton-principal", { type: "submit" }, "Guardar cambios"));
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    error.textContent = "";
    try {
      await api("PUT", "/api/yo", { nombre: nombre.value, actual: actual.value, nueva: nueva.value });
      await app.recargarYo();
      avisar("Guardado.");
      cuenta(raiz, app);
    } catch (err) { error.textContent = err.message; }
  });
  cont.append(h("div.encabezado", h("div", h("h1.titulo", `Hola, ${app.yo.nombre.split(" ")[0]}`), h("p", app.yo.correo)),
    h("button.boton.boton-secundario", { type: "button", html: `${icono("salir")} Salir`, onclick: async () => {
      await api("POST", "/api/salir");
      app.yo = null;
      app.navegar("/entrar");
    } })),
    h("div", { estilo: "display:grid;gap:28px" }, h("section", { estilo: "display:grid;gap:10px" }, h("h2.etiqueta-mayus", "Tema"), temas),
      h("section", { estilo: "display:grid;gap:10px" }, h("h2.etiqueta-mayus", "Datos de la cuenta"), form),
      h("section", { estilo: "display:grid;gap:10px;max-width:520px" }, h("h2.etiqueta-mayus", "Borrar la cuenta"),
        h("p.ayuda", "Se borran tus flujos, ejecuciones, conversaciones, credenciales y ordenadores. No se puede deshacer. ",
          h("a.enlace", { href: "/privacidad.html" }, "Qué se guarda y dónde")),
        h("button.boton.boton-secundario", { type: "button", estilo: "justify-self:start;color:var(--peligro)", onclick: () => borrarCuenta(app) }, "Borrar mi cuenta"))));
}

function borrarCuenta(app) {
  const pass = h("input.entrada", { type: "password", autocomplete: "current-password", required: true });
  const error = h("p.error-campo", { role: "alert" });
  const boton = h("button.boton.boton-peligro", { type: "submit" }, "Borrar para siempre");
  const d = h("dialog.hoja", { estilo: "width:min(94vw,440px)", "aria-labelledby": "titulo-borrar" });
  const form = h("form.hoja-cuerpo",
    h("h2.titulo#titulo-borrar", "¿Borrar tu cuenta?"),
    h("p", "Se borran tus flujos con sus versiones y conversaciones, las ejecuciones, las credenciales y los ordenadores emparejados. serena deja de recibir tareas. No se puede deshacer."),
    h("label.campo", "Tu contraseña", pass, h("small", "Para comprobar que eres tú.")),
    error,
    h("div.hoja-pie", h("button.boton.boton-secundario", { type: "button", onclick: () => d.close() }, "Cancelar"), boton));
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    error.textContent = "";
    boton.disabled = true;
    boton.textContent = "Borrando…";
    try {
      await api("DELETE", "/api/yo", { contrasena: pass.value });
      d.close();
      app.yo = null;
      avisar("Cuenta borrada. Gracias por probar s8s.");
      app.navegar("/registro");
    } catch (err) {
      error.textContent = err.message;
      boton.disabled = false;
      boton.textContent = "Borrar para siempre";
      pass.select();
    }
  });
  d.append(form);
  d.addEventListener("close", () => d.remove());
  document.body.append(d);
  d.showModal();
  pass.focus();
}

export { hora };
