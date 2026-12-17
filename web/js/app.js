// s8s: arranque y rutas.
import { api, h, avisar, LOGO } from "./util.js";
import * as vistas from "./vistas.js";
import { abrirEditor } from "./editor.js";
import { paginaChat } from "./chat.js";

const raiz = document.getElementById("app");
const oscuro = matchMedia("(prefers-color-scheme: dark)");
let limpiar = null;

const app = {
  yo: null,
  catalogo: null,
  async recargarYo() {
    this.yo = (await api("GET", "/api/yo")).usuario;
    if (this.yo && !this.catalogo) {
      const c = await api("GET", "/api/catalogo");
      c.porTipo = Object.fromEntries(c.nodos.map((n) => [n.tipo, n]));
      this.catalogo = c;
    }
  },
  navegar(ruta, reemplazar = false) {
    if (ruta !== location.pathname) history[reemplazar ? "replaceState" : "pushState"]({}, "", ruta);
    mostrar();
  },
  ponerTema(tema) {
    localStorage.setItem("s8s-tema", tema);
    // «como el sistema» también deja el tema real en el atributo, para que los retoques de cada tema se apliquen
    document.documentElement.dataset.tema = tema === "sistema" ? (oscuro.matches ? "oscuro" : "claro") : tema;
  },
};

async function mostrar() {
  if (limpiar) { limpiar(); limpiar = null; }
  const ruta = location.pathname.replace(/\/+$/, "") || "/";
  try {
    if (!app.yo) {
      if (ruta === "/registro") return vistas.acceso(raiz, "registro", app);
      if (ruta !== "/entrar") history.replaceState({}, "", "/entrar");
      return vistas.acceso(raiz, "entrar", app);
    }
    if (ruta === "/" || ruta === "/entrar" || ruta === "/registro") return app.navegar("/flujos", true);
    const m = ruta.match(/^\/flujo\/(\d+)$/);
    if (m) { limpiar = await abrirEditor(raiz, Number(m[1]), app); return; }
    const c = ruta.match(/^\/chat\/(\d+)$/);
    if (c) return await paginaChat(raiz, Number(c[1]), app);
    if (ruta === "/flujos") return await vistas.flujos(raiz, app);
    if (ruta === "/credenciales") return await vistas.credenciales(raiz, app);
    if (ruta === "/ordenadores") return await vistas.ordenadores(raiz, app);
    if (ruta === "/cuenta") return vistas.cuenta(raiz, app);
    app.navegar("/flujos", true);
  } catch (e) {
    if (e.estado === 404) { avisar(e.message, "error"); return app.navegar("/flujos", true); }
    if (e.estado === 401) return;
    raiz.replaceChildren(h("main.contenido", h("div.vacio.cristal", h("h2.titulo", "No se ha podido cargar"), h("p", e.message),
      h("button.boton.boton-principal", { type: "button", onclick: mostrar }, "Volver a probar"))));
  }
}

document.addEventListener("click", (e) => {
  const a = e.target.closest("a[data-enlace]");
  if (!a || e.ctrlKey || e.metaKey || e.shiftKey || e.button !== 0) return;
  e.preventDefault();
  app.navegar(a.getAttribute("href"));
});
window.addEventListener("popstate", mostrar);
window.addEventListener("s8s:sin-sesion", () => {
  if (!app.yo) return;
  app.yo = null;
  avisar("Tu sesión ha caducado. Vuelve a entrar.", "error");
  app.navegar("/entrar");
});

app.ponerTema(localStorage.getItem("s8s-tema") || "sistema");
oscuro.addEventListener("change", () => { if ((localStorage.getItem("s8s-tema") || "sistema") === "sistema") app.ponerTema("sistema"); });
raiz.innerHTML = `<div class="arranque">${LOGO}</div>`;
app.recargarYo().catch(() => { app.yo = null; }).finally(mostrar);
