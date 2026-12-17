#!/usr/bin/env python3
"""s8s: orquestador visual de flujos y agentes (tipo n8n), con serena para hacer tareas en tu ordenador.

    python3 servidor.py                          # http://127.0.0.1:8112, datos en ./datos
    python3 servidor.py --datos /srv/s8s/datos --publico

Necesita Python 3.10+, el paquete «cryptography», SBD (copiado en ./sbd) y Ollama con qwen2.5:7b para
los nodos de IA.
"""

import argparse
import json
import mimetypes
import os
import re
import signal
import sys
import threading
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

RAIZ = Path(__file__).resolve().parent
WEB = RAIZ / "web"
SERENA = RAIZ / "serena"
sys.path.insert(0, str(RAIZ))

from api import nodos  # noqa: E402
from api.app import ErrorApi, S8s  # noqa: E402
from api.bd import BaseDatos  # noqa: E402
from api.plantillas import PLANTILLAS  # noqa: E402
from sbd import SBDError  # noqa: E402

COOKIE = "s8s_sesion"
MAX_JSON = 768 * 1024
MAX_WEBHOOK = 1024 * 1024
MAX_SERENA = 12 * 1024 * 1024
ITERACIONES = int(os.environ.get("S8S_ITERACIONES", "0")) or None
ESTATICOS = ("index.html", "css", "js", "fuentes", "img", "favicon.svg", "og.png", "404.html", "privacidad.html")
ARCHIVOS_SERENA = ("serena.py", "instalar.sh", "LEEME.md", "serena.png")

mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("font/woff2", ".woff2")
mimetypes.add_type("image/svg+xml", ".svg")
mimetypes.add_type("image/webp", ".webp")


class Manejador(BaseHTTPRequestHandler):
    server_version = "s8s/1"
    app: S8s = None
    publico = False
    protocol_version = "HTTP/1.1"

    def log_message(self, formato, *args):
        if os.environ.get("S8S_SILENCIO"):
            return
        sys.stderr.write(f"{self.log_date_time_string()} {formato % args}\n")

    def ip(self):
        if self.publico:
            reenviada = self.headers.get("X-Forwarded-For", "")
            if reenviada:
                return reenviada.split(",")[-1].strip()
        return self.client_address[0]

    def origen(self):
        """La dirección pública de s8s, para el instalador de serena."""
        host = re.sub(r"[^A-Za-z0-9.:\-\[\]]", "", self.headers.get("Host") or "127.0.0.1:8112")
        return f"{'https' if self.publico else 'http'}://{host}"

    def galleta(self, nombre):
        cookie = SimpleCookie()
        try:
            cookie.load(self.headers.get("Cookie", ""))
        except Exception:  # noqa: BLE001
            return None
        return cookie[nombre].value if nombre in cookie else None

    def cabeceras_seguridad(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'; "
                         "font-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")

    def responder(self, estado, datos, tipo, cookies=(), cache="no-store", extra=None):
        self.send_response(estado)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(datos)))
        self.send_header("Cache-Control", cache)
        self.cabeceras_seguridad()
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        for c in cookies:
            self.send_header("Set-Cookie", c)
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(datos)
            except (BrokenPipeError, ConnectionResetError):
                self.close_connection = True

    def json(self, estado, cuerpo, cookies=()):
        self.responder(estado, json.dumps(cuerpo, ensure_ascii=False, default=str).encode("utf-8"),
                       "application/json; charset=utf-8", cookies)

    def flujo(self, trabajo):
        """Respuesta en directo: una línea JSON por evento (lo que va pasando en la ejecución)."""
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
        self.send_header("Cache-Control", "no-store, no-transform")
        self.send_header("X-Accel-Buffering", "no")
        self.send_header("Connection", "close")
        self.cabeceras_seguridad()
        self.end_headers()
        self.close_connection = True
        cerrojo = threading.Lock()

        def enviar(evento):
            with cerrojo:
                self.wfile.write((json.dumps(evento, ensure_ascii=False, default=str) + "\n").encode("utf-8"))
                self.wfile.flush()
        try:
            enviar({**(trabajo(enviar) or {}), "tipo": "fin"})
        except (BrokenPipeError, ConnectionResetError):
            pass
        except ErrorApi as err:
            try:
                enviar({"tipo": "error", "error": err.mensaje})
            except OSError:
                pass

    def cookie_sesion(self, token):
        segura = "; Secure" if self.publico else ""
        if token is None:
            return f"{COOKIE}=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax{segura}"
        return f"{COOKIE}={token}; Path=/; Max-Age={30 * 86400}; HttpOnly; SameSite=Lax{segura}"

    def crudo(self, maximo):
        try:
            largo = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            largo = 0
        if largo > maximo:
            self.close_connection = True
            raise ErrorApi(413, "La petición es demasiado grande.")
        return self.rfile.read(largo) if largo > 0 else b""

    def cuerpo(self, maximo=MAX_JSON):
        datos = self.crudo(maximo)
        if not datos:
            return {}
        try:
            v = json.loads(datos.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise ErrorApi(400, "La petición no trae un JSON válido.") from None
        if not isinstance(v, dict):
            raise ErrorApi(400, "La petición no trae un JSON válido.")
        return v

    # ── rutas ─────────────────────────────────────────────────────────

    def _despachar(self, metodo):
        partes = urlsplit(self.path)
        if partes.path.startswith("/w/"):
            return self.webhook(metodo, partes)
        if partes.path.startswith("/api/serena/"):
            return self.envolver(lambda: self._serena(metodo, partes.path))
        if partes.path.startswith("/api/"):
            return self.envolver(lambda: self._api(metodo, partes.path))
        if metodo in ("GET", "HEAD"):
            return self.estatico(partes.path)
        return self.json(405, {"error": "Método no permitido."})

    def do_GET(self):
        self._despachar("GET")

    def do_HEAD(self):
        self._despachar("HEAD")

    def do_POST(self):
        self._despachar("POST")

    def do_PUT(self):
        self._despachar("PUT")

    def do_PATCH(self):
        self._despachar("PATCH")

    def do_DELETE(self):
        self._despachar("DELETE")

    def envolver(self, trabajo):
        try:
            trabajo()
        except ErrorApi as err:
            self.json(err.estado, {"error": err.mensaje, **({"campo": err.campo} if err.campo else {})})
        except SBDError as err:
            self.log_message("SBD: %s", err)
            self.json(500, {"error": "La base de datos no ha podido hacer el cambio. No se ha guardado nada."})

    def _api(self, metodo, ruta):
        app = self.app
        # Lo que cambia algo lleva una cabecera propia: un formulario de otra web no puede ponerla.
        if metodo != "GET" and self.headers.get("X-S8s") != "1":
            raise ErrorApi(403, "Petición rechazada.")
        datos = self.cuerpo() if metodo in ("POST", "PUT", "DELETE") else {}

        if ruta == "/api/estado" and metodo == "GET":
            return self.json(200, {"ok": True, "registro": app.registro})
        if ruta == "/api/registro" and metodo == "POST":
            if not app.limite_registro.permitir(self.ip(), anotar=False):
                raise ErrorApi(429, "Se han creado varias cuentas desde aquí. Prueba dentro de un rato.")
            token = app.registrar(datos)
            app.limite_registro.anotar(self.ip())
            return self.json(200, {"ok": True}, [self.cookie_sesion(token)])
        if ruta == "/api/entrar" and metodo == "POST":
            if not app.limite_acceso.permitir(self.ip()):
                raise ErrorApi(429, "Demasiados intentos. Espera unos minutos.")
            return self.json(200, {"ok": True}, [self.cookie_sesion(app.entrar(datos))])
        if ruta == "/api/salir" and metodo == "POST":
            app.salir(self.galleta(COOKIE))
            return self.json(200, {"ok": True}, [self.cookie_sesion(None)])

        token = self.galleta(COOKIE)
        yo = app.usuario_de(token)
        if ruta == "/api/yo" and metodo == "GET":
            return self.json(200, {"usuario": yo, "registro": app.registro})
        if not yo:
            raise ErrorApi(401, "Tienes que entrar en tu cuenta.")
        if ruta == "/api/yo" and metodo == "PUT":
            return self.json(200, app.cambiar_cuenta(yo, datos, token))
        if ruta == "/api/yo" and metodo == "DELETE":
            return self.json(200, app.borrar_cuenta(yo, datos), [self.cookie_sesion(None)])
        if ruta == "/api/catalogo" and metodo == "GET":
            return self.json(200, nodos.catalogo())
        if ruta == "/api/plantillas" and metodo == "GET":
            return self.json(200, {"plantillas": PLANTILLAS})

        # ---- flujos ----
        if ruta == "/api/flujos":
            if metodo == "GET":
                return self.json(200, app.flujos(yo))
            if metodo == "POST":
                return self.json(200, app.crear_flujo(yo, datos))
        m = re.fullmatch(r"/api/flujos/(\d+)/versiones(?:/(\d+)/restaurar)?", ruta)
        if m:
            if m.group(2) and metodo == "POST":
                return self.json(200, app.restaurar_version(yo, int(m.group(1)), int(m.group(2))))
            if not m.group(2) and metodo == "GET":
                return self.json(200, app.versiones(yo, int(m.group(1))))
        m = re.fullmatch(r"/api/flujos/(\d+)/chat(?:/([A-Za-z0-9_-]{1,40}))?", ruta)
        if m:
            fid, sesion = int(m.group(1)), m.group(2)
            if sesion and metodo == "GET":
                return self.json(200, app.conversacion(yo, fid, sesion))
            if sesion and metodo == "DELETE":
                return self.json(200, app.olvidar_conversacion(yo, fid, sesion))
            if not sesion and metodo == "POST":
                return self.flujo(lambda al_evento: app.chatear(yo, fid, datos, al_evento))
        if ruta == "/api/expresion" and metodo == "POST":
            return self.json(200, app.probar_expresion(yo, datos))
        m = re.fullmatch(r"/api/flujos/(\d+)(/copia|/activo|/ejecutar|/ejecuciones)?", ruta)
        if m:
            fid, sub = int(m.group(1)), m.group(2)
            if sub is None:
                if metodo == "GET":
                    return self.json(200, app.flujo(yo, fid))
                if metodo == "PUT":
                    return self.json(200, app.guardar_flujo(yo, fid, datos))
                if metodo == "DELETE":
                    return self.json(200, app.borrar_flujo(yo, fid))
            if sub == "/copia" and metodo == "POST":
                return self.json(200, app.duplicar_flujo(yo, fid))
            if sub == "/activo" and metodo == "POST":
                return self.json(200, app.activar(yo, fid, datos))
            if sub == "/ejecutar" and metodo == "POST":
                return self.flujo(lambda al_evento: app.ejecutar_en_editor(yo, fid, datos, al_evento))
            if sub == "/ejecuciones":
                if metodo == "GET":
                    return self.json(200, app.ejecuciones(yo, fid))
                if metodo == "DELETE":
                    return self.json(200, app.borrar_ejecuciones(yo, fid))
        m = re.fullmatch(r"/api/ejecuciones/(\d+)(/parar)?", ruta)
        if m:
            if m.group(2) and metodo == "POST":
                return self.json(200, app.parar(yo, int(m.group(1))))
            if not m.group(2) and metodo == "GET":
                return self.json(200, app.ejecucion(yo, int(m.group(1))))

        # ---- credenciales ----
        if ruta == "/api/credenciales":
            if metodo == "GET":
                return self.json(200, app.credenciales(yo))
            if metodo == "POST":
                return self.json(200, app.guardar_credencial(yo, datos))
        m = re.fullmatch(r"/api/credenciales/(\d+)", ruta)
        if m:
            if metodo == "PUT":
                return self.json(200, app.guardar_credencial(yo, datos, int(m.group(1))))
            if metodo == "DELETE":
                return self.json(200, app.borrar_credencial(yo, int(m.group(1))))

        # ---- ordenadores con serena ----
        if ruta == "/api/equipos" and metodo == "GET":
            return self.json(200, app.equipos(yo))
        if ruta == "/api/equipos/codigo" and metodo == "POST":
            return self.json(200, app.codigo_emparejar(yo))
        m = re.fullmatch(r"/api/equipos/(\d+)(/probar)?", ruta)
        if m:
            eid = int(m.group(1))
            if m.group(2) and metodo == "POST":
                return self.json(200, app.probar_equipo(yo, eid))
            if metodo == "PUT":
                return self.json(200, app.renombrar_equipo(yo, eid, datos))
            if metodo == "DELETE":
                return self.json(200, app.quitar_equipo(yo, eid))
        raise ErrorApi(404, "Esa dirección de la API no existe.")

    def _serena(self, metodo, ruta):
        """Lo que llama serena desde el ordenador: con su token (Authorization: Bearer srn_…), sin galletas."""
        app = self.app
        if metodo != "POST":
            raise ErrorApi(405, "Método no permitido.")
        if ruta == "/api/serena/emparejar":
            return self.json(200, app.emparejar(self.cuerpo(), self.ip()))
        token = (self.headers.get("Authorization") or "").removeprefix("Bearer ").strip()
        equipo = app.equipo_de(token)
        if not equipo:
            raise ErrorApi(401, "Este ordenador ya no está emparejado con s8s. Vuelve a emparejarlo.")
        if ruta == "/api/serena/esperar":
            datos = self.cuerpo()
            app.tocar_equipo(equipo, datos if datos.get("sistema") else None)
            tareas = app.puente.esperar(equipo["id"])
            return self.json(200, {"tareas": tareas, "equipo": equipo["nombre"]})
        if ruta == "/api/serena/resultado":
            datos = self.cuerpo(MAX_SERENA)
            ok = app.puente.resultado(equipo["id"], datos.get("id"), datos)
            return self.json(200, {"ok": ok})
        raise ErrorApi(404, "Esa dirección de la API no existe.")

    def webhook(self, metodo, partes):
        m = re.fullmatch(r"/w/([A-Za-z0-9_-]{10,40})/([A-Za-z0-9_-]{1,60})/?", partes.path)
        try:
            if not m:
                raise ErrorApi(404, "Esa dirección no existe.")
            crudo = self.crudo(MAX_WEBHOOK) if metodo in ("POST", "PUT", "PATCH", "DELETE") else b""
            tipo = self.headers.get("Content-Type", "")
            cuerpo = {}
            if crudo:
                texto = crudo.decode("utf-8", errors="replace")
                if "json" in tipo or texto.lstrip().startswith(("{", "[")):
                    try:
                        cuerpo = json.loads(texto)
                    except ValueError:
                        raise ErrorApi(400, "El cuerpo no es un JSON válido.") from None
                elif "x-www-form-urlencoded" in tipo:
                    cuerpo = {k: v[0] if len(v) == 1 else v for k, v in parse_qs(texto).items()}
                else:
                    cuerpo = {"texto": texto}
            consulta = {k: v[0] if len(v) == 1 else v for k, v in parse_qs(partes.query).items()}
            estado, respuesta = self.app.webhook(m.group(1), m.group(2), "HEAD" if metodo == "HEAD" else metodo,
                                                 cuerpo, consulta, dict(self.headers.items()), self.ip())
            if isinstance(respuesta, str):
                return self.responder(estado, respuesta.encode("utf-8"), "text/plain; charset=utf-8")
            return self.json(estado, respuesta)
        except ErrorApi as err:
            return self.json(err.estado, {"error": err.mensaje})
        except SBDError as err:
            self.log_message("SBD: %s", err)
            return self.json(500, {"error": "Fallo interno."})

    def estatico(self, ruta):
        if ruta.startswith("/serena/"):
            nombre = ruta.removeprefix("/serena/")
            if nombre in ARCHIVOS_SERENA and (SERENA / nombre).is_file():
                datos = (SERENA / nombre).read_bytes()
                if nombre.endswith(".png"):
                    return self.responder(200, datos, "image/png", cache="public, max-age=86400")
                tipo = "text/x-python" if nombre.endswith(".py") else "text/plain"
                if nombre == "instalar.sh":
                    datos = datos.replace(b"__S8S__", self.origen().encode())
                return self.responder(200, datos, tipo + "; charset=utf-8", cache="no-cache")
        if ruta in ("/", "") or re.fullmatch(r"/(flujos|flujo/\d+|chat/\d+|credenciales|ordenadores|cuenta|entrar|registro)/?", ruta):
            ruta = "/index.html"
        partes = [p for p in ruta.split("/") if p]
        destino = None
        if partes and not any(p in ("..", ".") or "\\" in p for p in partes):
            destino = (WEB / Path(*partes)).resolve()
        valido = destino is not None and WEB in destino.parents and destino.is_file() and destino.relative_to(WEB).parts[0] in ESTATICOS
        if not valido:
            pagina = WEB / "404.html"
            return self.responder(404, pagina.read_bytes() if pagina.exists() else b"No encontrado", "text/html; charset=utf-8")
        tipo = mimetypes.guess_type(destino.name)[0] or "application/octet-stream"
        if tipo.startswith("text/") or tipo in ("image/svg+xml", "text/javascript"):
            tipo += "; charset=utf-8"
        cache = "public, max-age=604800" if partes[0] == "fuentes" else "no-cache"
        self.responder(200, destino.read_bytes(), tipo, cache=cache)


def crear_servidor(dir_datos, host="127.0.0.1", puerto=8112, publico=False):
    Path(dir_datos).mkdir(parents=True, exist_ok=True)
    bd = BaseDatos(dir_datos)
    bd.preparar()
    app = S8s(bd, dir_datos, iteraciones=ITERACIONES)
    manejador = type("ManejadorS8s", (Manejador,), {"app": app, "publico": publico})
    servidor = ThreadingHTTPServer((host, puerto), manejador)
    servidor.daemon_threads = True
    return servidor, app, bd


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--puerto", type=int, default=8112)
    parser.add_argument("--datos", default=str(RAIZ / "datos"), help="carpeta de datos (la base SBD, la clave y sus copias)")
    parser.add_argument("--publico", action="store_true", help="detrás de un proxy con HTTPS: cookies Secure y X-Forwarded-For")
    parser.add_argument("--sin-registro", action="store_true", help="no deja crear cuentas nuevas desde la web")
    parser.add_argument("--sin-copias", action="store_true", help="no hace la copia diaria de la base")
    parser.add_argument("--sin-planificador", action="store_true", help="no arranca los flujos activos solos")
    args = parser.parse_args()

    servidor, app, bd = crear_servidor(args.datos, args.host, args.puerto, args.publico)
    app.registro = not args.sin_registro
    parar = threading.Event()

    def copias():
        while not parar.is_set():
            try:
                bd.copia_diaria(14)
            except Exception as err:  # noqa: BLE001
                print(f"No se pudo hacer la copia diaria: {err}", file=sys.stderr, flush=True)
            parar.wait(6 * 3600)

    if not args.sin_copias:
        threading.Thread(target=copias, daemon=True).start()
    if not args.sin_planificador:
        app.planificador.arrancar()

    def al_parar(*_):
        parar.set()
        app.planificador.parar.set()
        threading.Thread(target=servidor.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, al_parar)
    signal.signal(signal.SIGINT, al_parar)
    print(f"s8s en http://{args.host}:{args.puerto} · {bd.descripcion}", flush=True)
    try:
        servidor.serve_forever()
    finally:
        bd.cerrar()


if __name__ == "__main__":
    main()
