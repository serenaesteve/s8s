#!/usr/bin/env python3
"""serena · tu agente personal en el ordenador, a las órdenes de tus flujos de s8s.

    python3 serena.py emparejar https://s8s.serenaesteve.com 123456 [--nombre "Portátil"]   # y se pone en marcha
    python3 serena.py                 # con icono en la bandeja (si hay escritorio)
    python3 serena.py --sin-bandeja   # solo terminal (las preguntas salen con zenity si lo hay)
    python3 serena.py estado | registro [N] | confiar <acción> | desconfiar <acción> | olvidar
    python3 serena.py desinstalar [--sin-preguntar]   # quita el programa, el arranque y sus ajustes

serena no abre puertos: llama ella a s8s y espera tareas. Lo que solo lee (listar, buscar, leer
archivos, estado del equipo, portapapeles) lo hace sola. Lo que cambia algo (escribir, mover, borrar,
comandos, abrir programas) y las capturas de pantalla te las pregunta, salvo que las marques «de
confianza». Solo toca las carpetas permitidas (tu carpeta personal, por defecto) y nunca las de claves
(.ssh, .gnupg, llaveros, perfiles del navegador) ni su propia configuración.
"""

import argparse
import base64
import fcntl
import fnmatch
import json
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path

VERSION = "1.0"
CASA = Path.home()
CONFIG = Path(os.environ.get("SERENA_CONFIG") or (CASA / ".config" / "serena" / "ajustes.json"))
PROHIBIDAS = [".ssh", ".gnupg", ".password-store", ".config/serena", ".local/share/keyrings", ".mozilla",
              ".config/google-chrome", ".config/chromium", ".config/BraveSoftware", ".pki", ".aws", ".kube", ".docker"]

LEER = {"archivos.listar", "archivos.buscar", "archivos.leer", "sistema.info", "sistema.procesos",
        "portapapeles.leer", "escritorio.aviso"}
DESCRIPCION = {
    "archivos.escribir": "escribir el archivo {ruta}", "archivos.carpeta": "crear la carpeta {ruta}",
    "archivos.mover": "mover {de} a {a}", "archivos.copiar": "copiar {de} a {a}", "archivos.borrar": "mandar a la papelera {ruta}",
    "archivos.comprimir": "comprimir en {destino}", "comando": "ejecutar:\n\n{orden}",
    "escritorio.abrir": "abrir {objetivo}", "portapapeles.escribir": "copiar un texto al portapapeles",
    "pantalla.captura": "hacer una captura de tu pantalla",
}
MAX_LEER = 200_000
MAX_ESCRIBIR = 5_000_000
REGISTRO = CONFIG.parent / "registro.jsonl"
MAX_REGISTRO = 1000
NOMBRES = {
    "archivos.listar": "Listar archivos", "archivos.buscar": "Buscar archivos", "archivos.leer": "Leer archivos",
    "archivos.escribir": "Escribir archivos", "archivos.carpeta": "Crear carpetas", "archivos.mover": "Mover",
    "archivos.copiar": "Copiar", "archivos.borrar": "Mandar a la papelera", "archivos.comprimir": "Comprimir",
    "comando": "Ejecutar comandos", "escritorio.abrir": "Abrir programas, archivos o webs", "escritorio.aviso": "Avisos",
    "portapapeles.leer": "Leer el portapapeles", "portapapeles.escribir": "Copiar al portapapeles",
    "pantalla.captura": "Capturas de pantalla", "sistema.info": "Estado del equipo", "sistema.procesos": "Procesos",
}
DECISIONES = {"sola": "Sola (solo lee)", "confianza": "De confianza", "permitido": "Permitido", "siempre": "Permitido siempre",
              "rechazado": "Rechazado", "no permitido": "No permitido", "fallo": "Ha fallado"}


class Rechazo(Exception):
    pass


class Rechazado(Rechazo):
    """La persona ha dicho que no (o no ha contestado a tiempo)."""


# ═══ ajustes ═════════════════════════════════════════════════════════

def cargar():
    if not CONFIG.exists():
        return {}
    try:
        return json.loads(CONFIG.read_text(encoding="utf-8") or "{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        sys.exit(f"{CONFIG} está estropeado. Bórralo y vuelve a emparejar con «serena emparejar».")


def cerrojo():
    """Abre el cerrojo de «una sola serena por usuario». Devuelve el archivo (hay que tenerlo abierto) o None si ya hay otra."""
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    f = open(CONFIG.parent / "serena.pid", "a+")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    f.seek(0)
    f.truncate()
    f.write(str(os.getpid()))
    f.flush()
    return f


def en_marcha():
    c = cerrojo()
    if c is None:
        return True
    c.close()
    return False


def arrancar_en_segundo_plano():
    """Lanza serena aparte (con su icono si hay escritorio) y deja lo que diga en serena.log."""
    registro = open(CONFIG.parent / "serena.log", "a")
    subprocess.Popen([sys.executable, str(Path(__file__).resolve())], stdin=subprocess.DEVNULL, stdout=registro,
                     stderr=subprocess.STDOUT, start_new_session=True, close_fds=True)
    registro.close()


def guardar(ajustes):
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(CONFIG.parent, 0o700)
    tmp = CONFIG.with_suffix(".tmp")
    tmp.write_text(json.dumps(ajustes, ensure_ascii=False, indent=2), encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(CONFIG)


# ═══ registro de lo que ha hecho ═════════════════════════════════════

_cerrojo_registro = threading.Lock()


def resumen_args(args):
    """Lo esencial de una tarea en una línea: la ruta, la orden, lo que se mueve…"""
    if args.get("de") and args.get("a"):
        texto = f"{args['de']} → {args['a']}"
    else:
        texto = next((str(args[k]) for k in ("ruta", "orden", "objetivo", "carpeta", "destino", "titulo") if args.get(k)), "")
    return texto.replace("\n", " ")[:200]


def anotar(accion, args, flujo, decision, error=None):
    entrada = {"cuando": datetime.now().isoformat(timespec="seconds"), "accion": accion, "detalle": resumen_args(args or {}),
               "flujo": str(flujo or "")[:80], "decision": decision, **({"error": str(error)[:300]} if error else {})}
    with _cerrojo_registro:
        try:
            REGISTRO.parent.mkdir(parents=True, exist_ok=True)
            with open(REGISTRO, "a", encoding="utf-8") as f:
                f.write(json.dumps(entrada, ensure_ascii=False) + "\n")
            os.chmod(REGISTRO, 0o600)
            lineas = REGISTRO.read_text(encoding="utf-8").splitlines()
            if len(lineas) > MAX_REGISTRO + 300:
                REGISTRO.write_text("\n".join(lineas[-MAX_REGISTRO:]) + "\n", encoding="utf-8")
        except OSError as e:
            print(f"No se puede escribir el registro: {e}", file=sys.stderr, flush=True)


def leer_registro(cuantas=300):
    try:
        lineas = REGISTRO.read_text(encoding="utf-8").splitlines()[-cuantas:]
    except OSError:
        return []
    salida = []
    for linea in reversed(lineas):
        try:
            salida.append(json.loads(linea))
        except ValueError:
            pass
    return salida


def ajustes_por_defecto(a):
    a.setdefault("carpetas", ["~"])
    a.setdefault("confianza", [])
    a.setdefault("comandos_confianza", [])
    a.setdefault("pausada", False)
    return a


# ═══ rutas permitidas ════════════════════════════════════════════════

def _resolver(ruta):
    if not ruta or not str(ruta).strip():
        raise Rechazo("Falta la ruta.")
    return Path(os.path.expanduser(str(ruta).strip())).resolve()


def permitida(ruta, ajustes, debe_existir=False):
    p = _resolver(ruta)
    raices = [Path(os.path.expanduser(c)).resolve() for c in ajustes.get("carpetas") or ["~"]]
    if not any(p == r or r in p.parents for r in raices):
        raise Rechazo(f"{p} está fuera de las carpetas permitidas ({', '.join(map(str, raices))}).")
    for prohibida in PROHIBIDAS:
        x = (CASA / prohibida).resolve()
        if p == x or x in p.parents:
            raise Rechazo(f"serena nunca toca {x}.")
    if debe_existir and not p.exists():
        raise Rechazo(f"No existe {p}.")
    return p


def _ficha(p):
    try:
        st = p.stat()
    except OSError:
        return None
    return {"nombre": p.name, "ruta": str(p), "tipo": "carpeta" if p.is_dir() else "archivo",
            "tam": st.st_size if p.is_file() else None, "extension": p.suffix.lower().lstrip(".") if p.is_file() else None,
            "modificado": datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds")}


def _destino_libre(origen, destino):
    if destino.is_dir():
        destino = destino / origen.name
    if destino.exists():
        raise Rechazo(f"Ya existe {destino}: serena no sobrescribe al mover o copiar.")
    return destino


def _a_papelera(p):
    """Papelera de freedesktop (la misma que ves en Archivos)."""
    if shutil.which("gio"):
        r = subprocess.run(["gio", "trash", "--", str(p)], capture_output=True, text=True, timeout=30)
        if r.returncode == 0:
            return
    papelera = Path(os.environ.get("XDG_DATA_HOME") or CASA / ".local/share") / "Trash"
    (papelera / "files").mkdir(parents=True, exist_ok=True)
    (papelera / "info").mkdir(parents=True, exist_ok=True)
    nombre, n = p.name, 1
    while (papelera / "files" / nombre).exists():
        n += 1
        nombre = f"{p.stem}.{n}{p.suffix}"
    (papelera / "info" / f"{nombre}.trashinfo").write_text(
        f"[Trash Info]\nPath={urllib.parse.quote(str(p))}\nDeletionDate={datetime.now().strftime('%Y-%m-%dT%H:%M:%S')}\n")
    shutil.move(str(p), papelera / "files" / nombre)


# ═══ acciones ════════════════════════════════════════════════════════

def listar(a, aj):
    p = permitida(a.get("ruta") or "~", aj, True)
    if not p.is_dir():
        raise Rechazo(f"{p} no es una carpeta.")
    archivos = []
    for hijo in sorted(p.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower())):
        if not a.get("ocultos") and hijo.name.startswith("."):
            continue
        f = _ficha(hijo)
        if f:
            archivos.append(f)
        if len(archivos) >= 1000:
            break
    return {"carpeta": str(p), "archivos": archivos, "total": len(archivos)}


def buscar(a, aj):
    raiz = permitida(a.get("carpeta") or "~", aj, True)
    patron = str(a.get("patron") or "*")
    contiene = str(a.get("contiene") or "").lower()
    limite = max(1, min(1000, int(a.get("limite") or 100)))
    recursivo = a.get("recursivo", True) not in (False, "false", 0)
    prohibidas = {(CASA / x).resolve() for x in PROHIBIDAS}
    encontrados, fin = [], time.monotonic() + 20
    for carpeta, subcarpetas, ficheros in os.walk(raiz):
        subcarpetas[:] = [d for d in subcarpetas if not d.startswith(".") and (Path(carpeta) / d).resolve() not in prohibidas
                          and d not in ("node_modules", "__pycache__")] if recursivo else []
        for nombre in ficheros:
            if not fnmatch.fnmatch(nombre.lower(), patron.lower()) or nombre.startswith("."):
                continue
            p = Path(carpeta) / nombre
            if contiene:
                try:
                    if p.stat().st_size > 2_000_000 or contiene not in p.read_text(encoding="utf-8", errors="ignore").lower():
                        continue
                except OSError:
                    continue
            f = _ficha(p)
            if f:
                encontrados.append(f)
            if len(encontrados) >= limite or time.monotonic() > fin:
                return {"archivos": encontrados, "total": len(encontrados), "incompleto": True}
    return {"archivos": encontrados, "total": len(encontrados)}


def leer(a, aj):
    p = permitida(a.get("ruta"), aj, True)
    if not p.is_file():
        raise Rechazo(f"{p} no es un archivo.")
    datos = p.read_bytes()[:MAX_LEER + 1]
    if b"\x00" in datos[:4096]:
        raise Rechazo(f"{p.name} no es un archivo de texto.")
    texto = datos[:MAX_LEER].decode("utf-8", errors="replace")
    return {"ruta": str(p), "texto": texto, "tam": p.stat().st_size, "recortado": len(datos) > MAX_LEER}


def escribir(a, aj):
    p = permitida(a.get("ruta"), aj)
    contenido = a.get("contenido")
    contenido = contenido if isinstance(contenido, str) else json.dumps(contenido, ensure_ascii=False, indent=2)
    if len(contenido.encode()) > MAX_ESCRIBIR:
        raise Rechazo("El contenido pasa de 5 MB.")
    modo = a.get("modo") or "crear"
    if p.exists() and modo == "crear":
        raise Rechazo(f"Ya existe {p}. Elige «sobrescribir» o «añadir».")
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a" if modo == "anadir" else "w", encoding="utf-8") as f:
        f.write(contenido)
    return _ficha(p)


def carpeta(a, aj):
    p = permitida(a.get("ruta"), aj)
    p.mkdir(parents=True, exist_ok=True)
    return _ficha(p)


def mover(a, aj):
    origen = permitida(a.get("de"), aj, True)
    destino = _destino_libre(origen, permitida(a.get("a"), aj))
    destino.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(origen), str(destino))
    return {"de": str(origen), "a": str(destino)}


def copiar(a, aj):
    origen = permitida(a.get("de"), aj, True)
    destino = _destino_libre(origen, permitida(a.get("a"), aj))
    destino.parent.mkdir(parents=True, exist_ok=True)
    if origen.is_dir():
        shutil.copytree(origen, destino)
    else:
        shutil.copy2(origen, destino)
    return {"de": str(origen), "a": str(destino)}


def borrar(a, aj):
    p = permitida(a.get("ruta"), aj, True)
    if p in [Path(os.path.expanduser(c)).resolve() for c in aj.get("carpetas") or ["~"]]:
        raise Rechazo("No se puede borrar una carpeta permitida entera.")
    _a_papelera(p)
    return {"papelera": str(p)}


def comprimir(a, aj):
    rutas = a.get("rutas") or []
    rutas = [rutas] if isinstance(rutas, str) else rutas
    destino = permitida(a.get("destino"), aj)
    if destino.suffix.lower() != ".zip":
        destino = destino.with_suffix(".zip")
    if destino.exists():
        raise Rechazo(f"Ya existe {destino}.")
    total = 0
    with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as z:
        for r in rutas:
            p = permitida(r, aj, True)
            todos = [p] if p.is_file() else [x for x in p.rglob("*") if x.is_file()]
            for x in todos:
                z.write(x, x.relative_to(p.parent))
                total += 1
    return {"zip": str(destino), "archivos": total, "tam": destino.stat().st_size}


def comando(a, aj):
    orden = str(a.get("orden") or "").strip()
    if not orden:
        raise Rechazo("La orden está vacía.")
    cwd = permitida(a.get("carpeta") or "~", aj, True)
    tiempo = max(1, min(600, int(a.get("tiempo") or 60)))
    try:
        r = subprocess.run(["bash", "-lc", orden], cwd=cwd, capture_output=True, text=True, timeout=tiempo,
                           stdin=subprocess.DEVNULL, errors="replace")
    except subprocess.TimeoutExpired:
        raise Rechazo(f"La orden pasó de {tiempo} s y se ha cortado.") from None
    return {"codigo": r.returncode, "salida": r.stdout[-20_000:], "errores": r.stderr[-8_000:]}


def abrir(a, aj):
    objetivo = str(a.get("objetivo") or "").strip()
    if re.match(r"^https?://", objetivo):
        args = ["xdg-open", objetivo]
    elif objetivo.startswith(("~", "/", ".")):
        args = ["xdg-open", str(permitida(objetivo, aj, True))]
    elif re.fullmatch(r"[\w.+-]{1,60}", objetivo) and shutil.which(objetivo):
        args = [objetivo]
    elif re.fullmatch(r"[\w.+-]{1,80}", objetivo) and shutil.which("gtk-launch"):
        args = ["gtk-launch", objetivo]
    else:
        raise Rechazo(f"No sé abrir «{objetivo}»: pon una URL, una ruta o el nombre de un programa.")
    subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    return {"abierto": objetivo}


def aviso(a, aj):
    titulo, texto = str(a.get("titulo") or "s8s")[:200], str(a.get("texto") or "")[:2000]
    if shutil.which("notify-send"):
        subprocess.run(["notify-send", "-a", "serena", "-i", str(icono()), titulo, texto], timeout=10)
        return {"mostrado": True}
    print(f"[aviso] {titulo}: {texto}", flush=True)
    return {"mostrado": False, "motivo": "no hay notify-send (instala libnotify-bin)"}


def _portapapeles(leer_):
    wayland = bool(os.environ.get("WAYLAND_DISPLAY"))
    if wayland and shutil.which("wl-paste" if leer_ else "wl-copy"):
        return ["wl-paste", "--no-newline"] if leer_ else ["wl-copy"]
    if shutil.which("xclip"):
        return ["xclip", "-selection", "clipboard", "-o"] if leer_ else ["xclip", "-selection", "clipboard"]
    if shutil.which("xsel"):
        return ["xsel", "--clipboard", "--output"] if leer_ else ["xsel", "--clipboard", "--input"]
    raise Rechazo("Para el portapapeles hace falta wl-clipboard (Wayland) o xclip (X11).")


def portapapeles_leer(a, aj):
    r = subprocess.run(_portapapeles(True), capture_output=True, text=True, timeout=10, errors="replace")
    return {"texto": r.stdout[:MAX_LEER]}


def portapapeles_escribir(a, aj):
    subprocess.run(_portapapeles(False), input=str(a.get("texto") or ""), text=True, timeout=10)
    return {"copiado": True}


def captura(a, aj):
    with tempfile.TemporaryDirectory() as d:
        archivo = Path(d) / "captura.png"
        for args in (["gnome-screenshot", "-f", str(archivo)], ["grim", str(archivo)], ["spectacle", "-b", "-n", "-o", str(archivo)],
                     ["scrot", str(archivo)], ["import", "-window", "root", str(archivo)]):
            if shutil.which(args[0]):
                subprocess.run(args, capture_output=True, timeout=20)
                if archivo.exists() and archivo.stat().st_size:
                    datos = archivo.read_bytes()
                    if len(datos) > 8_000_000:
                        raise Rechazo("La captura pasa de 8 MB.")
                    return {"formato": "png", "tam": len(datos), "imagen_base64": base64.b64encode(datos).decode()}
    raise Rechazo("No he podido hacer la captura: instala gnome-screenshot (GNOME), grim (Wayland) o scrot (X11).")


def _cpu():
    def muestra():
        with open("/proc/stat") as f:
            v = [int(x) for x in f.readline().split()[1:]]
        return sum(v), v[3] + v[4]
    t1, i1 = muestra()
    time.sleep(0.4)
    t2, i2 = muestra()
    return round(100 * (1 - (i2 - i1) / max(1, t2 - t1)), 1)


def info(a, aj):
    datos = {"equipo": socket.gethostname(), "sistema": _sistema(), "usuario": os.environ.get("USER")}
    try:
        datos["cpu_pct"] = _cpu()
        datos["nucleos"] = os.cpu_count()
        datos["carga"] = [round(x, 2) for x in os.getloadavg()]
        mem = {}
        with open("/proc/meminfo") as f:
            for linea in f:
                k, v = linea.split(":", 1)
                mem[k] = int(v.split()[0]) * 1024
        datos["memoria"] = {"total_gb": round(mem["MemTotal"] / 1e9, 1), "libre_gb": round(mem["MemAvailable"] / 1e9, 1),
                            "uso_pct": round(100 * (1 - mem["MemAvailable"] / mem["MemTotal"]), 1)}
        with open("/proc/uptime") as f:
            datos["encendido_horas"] = round(float(f.read().split()[0]) / 3600, 1)
    except OSError:
        pass
    d = shutil.disk_usage(CASA)
    datos["disco"] = {"total_gb": round(d.total / 1e9, 1), "libre_gb": round(d.free / 1e9, 1), "uso_pct": round(100 * d.used / d.total, 1)}
    for bat in sorted(Path("/sys/class/power_supply").glob("BAT*")):
        try:
            datos["bateria"] = {"pct": int((bat / "capacity").read_text()), "estado": (bat / "status").read_text().strip()}
        except OSError:
            pass
        break
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("1.1.1.1", 53))
        datos["ip_local"] = s.getsockname()[0]
        s.close()
    except OSError:
        datos["ip_local"] = None
    return datos


def procesos(a, aj):
    orden = "-%mem" if a.get("orden_por") == "memoria" else "-%cpu"
    limite = max(1, min(50, int(a.get("limite") or 10)))
    r = subprocess.run(["ps", "-eo", "pid,comm,%cpu,%mem", f"--sort={orden}"], capture_output=True, text=True, timeout=10)
    filas = []
    for linea in r.stdout.splitlines()[1:limite + 1]:
        partes = linea.split()
        if len(partes) >= 4:
            filas.append({"pid": int(partes[0]), "programa": " ".join(partes[1:-2]), "cpu_pct": float(partes[-2]), "memoria_pct": float(partes[-1])})
    return {"procesos": filas}


ACCIONES = {
    "archivos.listar": listar, "archivos.buscar": buscar, "archivos.leer": leer, "archivos.escribir": escribir,
    "archivos.carpeta": carpeta, "archivos.mover": mover, "archivos.copiar": copiar, "archivos.borrar": borrar,
    "archivos.comprimir": comprimir, "comando": comando, "escritorio.abrir": abrir, "escritorio.aviso": aviso,
    "portapapeles.leer": portapapeles_leer, "portapapeles.escribir": portapapeles_escribir,
    "pantalla.captura": captura, "sistema.info": info, "sistema.procesos": procesos,
}


def _sistema():
    try:
        datos = dict(linea.split("=", 1) for linea in Path("/etc/os-release").read_text().splitlines() if "=" in linea)
        return datos.get("PRETTY_NAME", "").strip('"') or platform.platform()
    except OSError:
        return platform.platform()


def cara():
    """La cara de serena (la baja el instalador). None si no está."""
    ruta = CONFIG.parent / "serena.png"
    return ruta if ruta.is_file() else None


def icono():
    """El icono de la bandeja: la cara de serena o, si no está, un portátil con un nodo encendido."""
    if cara():
        return cara()
    ruta = CONFIG.parent / "serena.svg"
    if not ruta.exists():
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(ICONO_SVG, encoding="utf-8")
    return ruta


ICONO_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="#e9e3ef" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
<rect x="4" y="5" width="16" height="11" rx="2.5"/><path d="M2.5 19h19"/><circle cx="9" cy="10.5" r="1.6" fill="#f4a9c0" stroke="none"/>
<path d="M10.6 10.5c2 0 2-2 4-2"/><circle cx="15.6" cy="8.5" r="1"/></svg>"""


# ═══ conexión con s8s ════════════════════════════════════════════════

def llamar(servidor, ruta, datos, token=None, tiempo=40):
    cab = {"Content-Type": "application/json", "User-Agent": f"serena/{VERSION}"}
    if token:
        cab["Authorization"] = f"Bearer {token}"
    pet = urllib.request.Request(servidor.rstrip("/") + ruta, json.dumps(datos).encode(), cab, method="POST")
    try:
        with urllib.request.urlopen(pet, timeout=tiempo) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.load(e)
        except ValueError:
            return e.code, {"error": f"HTTP {e.code}"}


class Serena:
    """El bucle: pide tareas, decide si se hacen (preguntando si hace falta) y devuelve el resultado."""

    def __init__(self, preguntar, al_cambiar=None):
        self.ajustes = ajustes_por_defecto(cargar())
        self.preguntar = preguntar
        self.al_cambiar = al_cambiar or (lambda: None)
        self.estado = "conectando"
        self.ultima = None
        self.parar = threading.Event()
        self._hilos = threading.BoundedSemaphore(2)

    def guardar(self):
        guardar(self.ajustes)

    def poner_estado(self, estado, ultima=None):
        self.estado = estado
        if ultima:
            self.ultima = ultima
        self.al_cambiar()

    def bucle(self):
        primera, espera = True, 3
        while not self.parar.is_set():
            if self.ajustes.get("pausada"):
                self.poner_estado("pausada")
                self.parar.wait(3)
                continue
            try:
                datos = {"sistema": _sistema(), "version": VERSION} if primera else {}
                codigo, r = llamar(self.ajustes["servidor"], "/api/serena/esperar", datos, self.ajustes["token"])
                if codigo == 401:
                    nuevos = cargar()
                    if nuevos.get("token") and nuevos.get("token") != self.ajustes.get("token"):
                        for k in ("servidor", "token", "equipo", "equipo_nombre", "cuenta"):
                            self.ajustes[k] = nuevos.get(k)
                        primera = True
                        continue
                    self.poner_estado("desemparejada")
                    print("s8s ya no reconoce este ordenador: vuelve a emparejarlo.", file=sys.stderr, flush=True)
                    return
                if codigo != 200:
                    raise OSError(r.get("error") or f"HTTP {codigo}")
                primera, espera = False, 3
                self.poner_estado("conectada")
                for tarea in r.get("tareas") or []:
                    self._hilos.acquire()
                    threading.Thread(target=self._atender, args=(tarea,), daemon=True).start()
            except (OSError, ValueError) as e:
                self.poner_estado("sin conexión")
                print(f"Sin conexión con s8s ({e}); reintento en {espera} s", file=sys.stderr, flush=True)
                self.parar.wait(espera)
                espera = min(60, espera * 2)

    def _atender(self, tarea):
        try:
            accion, args = tarea.get("accion"), tarea.get("args") or {}
            flujo = (tarea.get("origen") or {}).get("flujo")
            decision = None
            try:
                if accion not in ACCIONES:
                    raise Rechazo(f"serena no sabe hacer «{accion}» (¿versión antigua?).")
                decision = self.autorizar(accion, args, tarea.get("origen") or {})
                resultado = {"ok": True, "resultado": ACCIONES[accion](args, self.ajustes)}
                self.poner_estado(self.estado, f"{NOMBRES.get(accion, accion)} · {datetime.now():%H:%M}")
                anotar(accion, args, flujo, decision)
            except Rechazado as e:
                resultado = {"ok": False, "error": str(e)}
                anotar(accion, args, flujo, "rechazado")
            except Rechazo as e:
                resultado = {"ok": False, "error": str(e)}
                anotar(accion, args, flujo, "no permitido", e)
            except (OSError, ValueError, subprocess.SubprocessError, zipfile.BadZipFile) as e:
                resultado = {"ok": False, "error": f"{type(e).__name__}: {e}"}
                anotar(accion, args, flujo, "fallo", resultado["error"])
            resultado["id"] = tarea.get("id")
            for _ in range(3):
                try:
                    llamar(self.ajustes["servidor"], "/api/serena/resultado", resultado, self.ajustes["token"], tiempo=60)
                    break
                except OSError:
                    time.sleep(2)
        finally:
            self._hilos.release()

    def autorizar(self, accion, args, origen):
        """Decide si se hace. Devuelve cómo se ha decidido (para el registro) o lanza Rechazado."""
        if accion in LEER:
            return "sola"
        if accion == "comando":
            if str(args.get("orden") or "").strip() in self.ajustes["comandos_confianza"]:
                return "confianza"
        elif accion in self.ajustes["confianza"]:
            return "confianza"
        plantilla = DESCRIPCION.get(accion, accion)
        try:
            que = plantilla.format(**{k: (", ".join(v) if isinstance(v, list) else v) for k, v in args.items()})
        except (KeyError, IndexError):
            que = plantilla
        flujo = origen.get("flujo") or "un flujo"
        respuesta = self.preguntar(f"«{flujo}» quiere {que}", accion)
        if respuesta == "siempre":
            if accion == "comando":
                self.ajustes["comandos_confianza"].append(str(args.get("orden") or "").strip())
            else:
                self.ajustes["confianza"].append(accion)
            self.guardar()
            return "siempre"
        if respuesta != "si":
            raise Rechazado("Lo has rechazado en el ordenador.")
        return "permitido"


# ═══ preguntar ═══════════════════════════════════════════════════════

def preguntar_terminal(texto, accion):
    """Sin bandeja: zenity o kdialog si hay escritorio; si no, se rechaza (nadie puede contestar)."""
    if os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"):
        if shutil.which("zenity"):
            r = subprocess.run(["zenity", "--question", "--title=serena", "--width=420", f"--text={texto}",
                                "--ok-label=Permitir", "--cancel-label=Rechazar", "--extra-button=Permitir siempre",
                                "--timeout=120"], capture_output=True, text=True)
            if "Permitir siempre" in r.stdout:
                return "siempre"
            return "si" if r.returncode == 0 else "no"
        if shutil.which("kdialog"):
            r = subprocess.run(["kdialog", "--title", "serena", "--yesno", texto, "--yes-label", "Permitir", "--no-label", "Rechazar"])
            return "si" if r.returncode == 0 else "no"
    print(f"Rechazado (no hay a quién preguntar): {texto}", file=sys.stderr, flush=True)
    return "no"


def con_bandeja(serena):
    """Icono en la bandeja con GTK + AppIndicator. Devuelve False si este escritorio no lo permite."""
    try:
        import gi
        gi.require_version("Gtk", "3.0")
        from gi.repository import GLib, Gtk
        try:
            gi.require_version("AyatanaAppIndicator3", "0.1")
            from gi.repository import AyatanaAppIndicator3 as Indicador
        except (ValueError, ImportError):
            gi.require_version("AppIndicator3", "0.1")
            from gi.repository import AppIndicator3 as Indicador
    except (ImportError, ValueError):
        return False

    ind = Indicador.Indicator.new("serena", str(icono()), Indicador.IndicatorCategory.APPLICATION_STATUS)
    ind.set_status(Indicador.IndicatorStatus.ACTIVE)
    ind.set_title("serena")
    menu = Gtk.Menu()
    estado = Gtk.MenuItem(label="serena · conectando…")
    estado.set_sensitive(False)
    ultima = Gtk.MenuItem(label="Sin tareas todavía")
    ultima.set_sensitive(False)
    pausa = Gtk.MenuItem(label="Pausar")
    abrir_s8s = Gtk.MenuItem(label="Abrir s8s")
    ajustes = Gtk.MenuItem(label="Ajustes y registro…")
    salir = Gtk.MenuItem(label="Salir")
    for item in (estado, ultima, Gtk.SeparatorMenuItem(), pausa, abrir_s8s, ajustes, Gtk.SeparatorMenuItem(), salir):
        menu.append(item)
    menu.show_all()
    ind.set_menu(menu)

    def refrescar():
        nombre = serena.ajustes.get("equipo_nombre") or "este ordenador"
        estado.set_label({"conectada": f"Conectada · {nombre}", "pausada": "En pausa", "sin conexión": "Sin conexión con s8s",
                          "desemparejada": "Ya no está emparejada"}.get(serena.estado, "Conectando…"))
        ultima.set_label(f"Última tarea: {serena.ultima}" if serena.ultima else "Sin tareas todavía")
        pausa.set_label("Reanudar" if serena.ajustes.get("pausada") else "Pausar")
        return False

    serena.al_cambiar = lambda: GLib.idle_add(refrescar)

    def alternar(_):
        serena.ajustes["pausada"] = not serena.ajustes.get("pausada")
        serena.guardar()
        refrescar()

    pausa.connect("activate", alternar)
    abrir_s8s.connect("activate", lambda _: subprocess.Popen(["xdg-open", serena.ajustes["servidor"]]))
    ajustes.connect("activate", lambda _: ventana_ajustes(serena, Gtk, GLib))
    salir.connect("activate", lambda _: (serena.parar.set(), Gtk.main_quit()))

    def preguntar(texto, accion):
        hecho, respuesta = threading.Event(), ["no"]

        def dialogo():
            d = Gtk.MessageDialog(message_type=Gtk.MessageType.QUESTION, text="serena te pregunta")
            d.format_secondary_text(texto)
            d.set_title("serena")
            d.set_keep_above(True)
            foto = _foto(Gtk, 72)
            if foto:
                d.set_image(foto)
                foto.show()
            d.add_button("Rechazar", Gtk.ResponseType.REJECT)
            d.add_button("Permitir siempre", 2)
            d.add_button("Permitir", Gtk.ResponseType.ACCEPT)
            d.set_default_response(Gtk.ResponseType.REJECT)
            GLib.timeout_add_seconds(120, lambda: (d.response(Gtk.ResponseType.REJECT), False)[1])
            r = d.run()
            d.destroy()
            respuesta[0] = "si" if r == Gtk.ResponseType.ACCEPT else "siempre" if r == 2 else "no"
            hecho.set()
            return False
        GLib.idle_add(dialogo)
        hecho.wait(130)
        return respuesta[0]

    serena.preguntar = preguntar
    threading.Thread(target=serena.bucle, daemon=True).start()
    refrescar()
    Gtk.main()
    return True


def _foto(Gtk, tam):
    """La cara de serena como imagen de GTK (o None si no está)."""
    if not cara():
        return None
    try:
        from gi.repository import GdkPixbuf
        return Gtk.Image.new_from_pixbuf(GdkPixbuf.Pixbuf.new_from_file_at_scale(str(cara()), tam, tam, True))
    except Exception:  # noqa: BLE001 — sin la foto, la ventana sigue sirviendo
        return None


_ventana = [None]


def ventana_ajustes(serena, Gtk, GLib):
    """Ajustes con ventana: carpetas permitidas, lo que es de confianza y el registro de lo que ha hecho."""
    from gi.repository import Pango
    if _ventana[0]:
        _ventana[0].present()
        return
    v = Gtk.Window(title="serena · ajustes y registro")
    v.set_default_size(720, 520)
    v.set_border_width(16)
    _ventana[0] = v
    v.connect("destroy", lambda _: _ventana.__setitem__(0, None))
    caja = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    v.add(caja)

    cabeza = Gtk.Box(spacing=12)
    foto = _foto(Gtk, 56)
    if foto:
        cabeza.pack_start(foto, False, False, 0)
    titulo = Gtk.Label(xalign=0)
    cuenta = serena.ajustes.get("cuenta") or "tu cuenta"
    titulo.set_markup(f"<big><b>serena</b></big>\nTrabaja para {GLib.markup_escape_text(cuenta)} en "
                      f"{GLib.markup_escape_text(serena.ajustes.get('servidor') or 's8s')}")
    cabeza.pack_start(titulo, True, True, 0)
    caja.pack_start(cabeza, False, False, 0)
    libro = Gtk.Notebook()
    caja.pack_start(libro, True, True, 0)

    # ── carpetas
    pagina = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, border_width=12)
    ayuda = Gtk.Label(xalign=0, wrap=True, label="serena solo toca lo que hay dentro de estas carpetas. Nunca entra en "
                      ".ssh, .gnupg, los llaveros ni los perfiles del navegador, aunque estén dentro.")
    pagina.pack_start(ayuda, False, False, 0)
    lista = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
    pagina.pack_start(lista, True, True, 0)

    def pintar_carpetas():
        for hijo in lista.get_children():
            lista.remove(hijo)
        carpetas = serena.ajustes["carpetas"]
        for c in carpetas:
            fila = Gtk.Box(spacing=8, border_width=6)
            fila.pack_start(Gtk.Label(label=c, xalign=0), True, True, 0)
            quitar = Gtk.Button(label="Quitar")
            quitar.set_sensitive(len(carpetas) > 1)
            quitar.connect("clicked", lambda _, c=c: (serena.ajustes["carpetas"].remove(c), serena.guardar(), pintar_carpetas()))
            fila.pack_end(quitar, False, False, 0)
            lista.add(fila)
        lista.show_all()

    def anadir(_):
        d = Gtk.FileChooserDialog(title="Elige una carpeta para serena", parent=v, action=Gtk.FileChooserAction.SELECT_FOLDER)
        d.add_buttons("Cancelar", Gtk.ResponseType.CANCEL, "Añadir", Gtk.ResponseType.OK)
        if d.run() == Gtk.ResponseType.OK:
            ruta = d.get_filename()
            casa = str(CASA)
            ruta = "~" + ruta[len(casa):] if ruta == casa or ruta.startswith(casa + os.sep) else ruta
            if ruta not in serena.ajustes["carpetas"]:
                serena.ajustes["carpetas"].append(ruta)
                serena.guardar()
        d.destroy()
        pintar_carpetas()
    boton = Gtk.Button(label="Añadir carpeta…")
    boton.connect("clicked", anadir)
    pagina.pack_start(boton, False, False, 0)
    pintar_carpetas()
    libro.append_page(pagina, Gtk.Label(label="Carpetas"))

    # ── confianza
    pagina = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, border_width=12)
    pagina.pack_start(Gtk.Label(xalign=0, wrap=True, label="Lo marcado lo hace sin preguntarte. Lo demás que cambie algo "
                                "te lo pregunta con una ventana. Leer y listar nunca pregunta."), False, False, 0)
    for accion in [a for a in ACCIONES if a not in LEER and a != "comando"]:
        marca = Gtk.CheckButton(label=NOMBRES.get(accion, accion))
        marca.set_active(accion in serena.ajustes["confianza"])

        def cambiar(m, accion=accion):
            conf = set(serena.ajustes["confianza"])
            (conf.add if m.get_active() else conf.discard)(accion)
            serena.ajustes["confianza"] = sorted(conf)
            serena.guardar()
        marca.connect("toggled", cambiar)
        pagina.pack_start(marca, False, False, 0)
    pagina.pack_start(Gtk.Label(xalign=0, label="Comandos de confianza (solo esa orden exacta):"), False, False, 8)
    comandos = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
    pagina.pack_start(comandos, True, True, 0)

    def pintar_comandos():
        for hijo in comandos.get_children():
            comandos.remove(hijo)
        if not serena.ajustes["comandos_confianza"]:
            comandos.add(Gtk.Label(label="Ninguno: te pregunta cada comando.", xalign=0, margin=6))
        for orden in serena.ajustes["comandos_confianza"]:
            fila = Gtk.Box(spacing=8, border_width=6)
            etiqueta = Gtk.Label(xalign=0, selectable=True)
            etiqueta.set_markup(f"<tt>{GLib.markup_escape_text(orden)}</tt>")
            fila.pack_start(etiqueta, True, True, 0)
            quitar = Gtk.Button(label="Quitar")
            quitar.connect("clicked", lambda _, o=orden: (serena.ajustes["comandos_confianza"].remove(o), serena.guardar(), pintar_comandos()))
            fila.pack_end(quitar, False, False, 0)
            comandos.add(fila)
        comandos.show_all()
    pintar_comandos()
    libro.append_page(pagina, Gtk.Label(label="Confianza"))

    # ── registro
    pagina = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, border_width=12)
    modelo = Gtk.ListStore(str, str, str, str, str)
    tabla = Gtk.TreeView(model=modelo)
    for i, columna in enumerate(("Cuándo", "Qué", "Detalle", "Flujo", "Decisión")):
        celda = Gtk.CellRendererText()
        celda.set_property("ellipsize", Pango.EllipsizeMode.END)
        c = Gtk.TreeViewColumn(columna, celda, text=i)
        c.set_resizable(True)
        c.set_expand(i == 2)
        tabla.append_column(c)

    def pintar_registro(*_):
        modelo.clear()
        for e in leer_registro(400):
            cuando = e.get("cuando", "").replace("T", " ")[5:16]
            modelo.append([cuando, NOMBRES.get(e.get("accion"), e.get("accion") or ""), e.get("detalle") or "",
                           e.get("flujo") or "", DECISIONES.get(e.get("decision"), e.get("decision") or "")])
    pintar_registro()
    desplazable = Gtk.ScrolledWindow()
    desplazable.add(tabla)
    pagina.pack_start(desplazable, True, True, 0)
    botones = Gtk.Box(spacing=8)
    recargar = Gtk.Button(label="Actualizar")
    recargar.connect("clicked", pintar_registro)
    abrir = Gtk.Button(label="Abrir el archivo")
    abrir.connect("clicked", lambda _: subprocess.Popen(["xdg-open", str(REGISTRO)]) if REGISTRO.exists() else None)
    botones.pack_start(recargar, False, False, 0)
    botones.pack_start(abrir, False, False, 0)
    botones.pack_end(Gtk.Label(label=f"Las últimas {MAX_REGISTRO} tareas, solo en este ordenador."), False, False, 0)
    pagina.pack_start(botones, False, False, 0)
    libro.append_page(pagina, Gtk.Label(label="Registro"))
    v.show_all()


# ═══ órdenes ═════════════════════════════════════════════════════════

def emparejar(servidor, codigo, nombre, arrancar=True):
    servidor = servidor.rstrip("/")
    if not servidor.startswith("https://") and not re.match(r"^http://(127\.0\.0\.1|localhost)(:\d+)?$", servidor):
        sys.exit("La dirección de s8s tiene que empezar por https://")
    codigo_http, r = llamar(servidor, "/api/serena/emparejar", {"codigo": codigo, "nombre": nombre, "sistema": _sistema(),
                                                                "version": VERSION})
    if codigo_http != 200:
        sys.exit(f"No se ha podido emparejar: {r.get('error')}")
    a = ajustes_por_defecto(cargar())
    a.update({"servidor": servidor, "token": r["token"], "equipo": r["equipo"], "equipo_nombre": nombre, "cuenta": r.get("cuenta")})
    guardar(a)
    print(f"Emparejada con la cuenta de {r.get('cuenta')} en {servidor} como «{nombre}».")
    if not arrancar:
        return print("Arráncala cuando quieras con «serena».")
    if en_marcha():
        return print("serena ya estaba en marcha: usa el emparejamiento nuevo sin reiniciarse.")
    arrancar_en_segundo_plano()
    print("serena se ha puesto en marcha (busca su icono en la bandeja) y arrancará sola cada vez que inicies sesión.")
    print("Pruébala en s8s → Ordenadores → Probar.")


def desinstalar(sin_preguntar=False):
    """Quita lo que puso instalar.sh: el programa, la orden, el arranque automático y sus ajustes (con el registro)."""
    casa = Path.home()
    orden = casa / ".local/bin/serena"
    rutas = [casa / ".local/share/serena", casa / ".config/autostart/serena.desktop",
             casa / ".local/share/applications/serena.desktop", CONFIG.parent]
    # la orden solo si es la nuestra (un envoltorio que llama a serena.py)
    try:
        if orden.is_file() and "serena.py" in orden.read_text(errors="replace")[:400]:
            rutas.append(orden)
    except OSError:
        pass
    existen = [r for r in rutas if r.exists()]
    if not existen:
        return print("serena no está instalada para este usuario.")
    print("Se borrará:\n" + "\n".join(f"  {r}" for r in existen))
    if not sin_preguntar and sys.stdin.isatty():
        if input("¿Seguro? Escribe «sí» para seguir: ").strip().lower() not in ("sí", "si", "s"):
            return print("No he borrado nada.")
    for r in existen:
        if r.is_dir() and not r.is_symlink():
            shutil.rmtree(r, ignore_errors=True)
        else:
            r.unlink(missing_ok=True)
    print("serena se ha ido de este ordenador. Quítalo también en s8s → Ordenadores.")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter, allow_abbrev=False)
    parser.add_argument("orden", nargs="?", default="arrancar", choices=["arrancar", "emparejar", "estado", "confiar", "desconfiar", "olvidar", "registro", "desinstalar"])
    parser.add_argument("args", nargs="*")
    parser.add_argument("--nombre", default=socket.gethostname())
    parser.add_argument("--sin-bandeja", action="store_true")
    parser.add_argument("--sin-preguntar", action="store_true", help="para desinstalar sin confirmar")
    parser.add_argument("--sin-arrancar", action="store_true", help="emparejar sin poner serena en marcha")
    a = parser.parse_args()

    if a.orden == "emparejar":
        if len(a.args) != 2:
            sys.exit("Uso: serena.py emparejar https://s8s… 123456")
        return emparejar(a.args[0], a.args[1], a.nombre, not a.sin_arrancar)
    if a.orden == "desinstalar":
        return desinstalar(a.sin_preguntar)
    ajustes = ajustes_por_defecto(cargar())
    if a.orden == "estado":
        publico = {"en_marcha": en_marcha(), **{k: v for k, v in ajustes.items() if k != "token"}}
        return print(json.dumps(publico, ensure_ascii=False, indent=2))
    if a.orden == "registro":
        cuantas = int(a.args[0]) if a.args and a.args[0].isdigit() else 30
        for e in reversed(leer_registro(cuantas)):
            print(f"{e.get('cuando', '').replace('T', ' ')}  {DECISIONES.get(e.get('decision'), e.get('decision')):<17}  "
                  f"{NOMBRES.get(e.get('accion'), e.get('accion'))}: {e.get('detalle', '')}"
                  f"{'  · ' + e['flujo'] if e.get('flujo') else ''}{'  (' + e['error'] + ')' if e.get('error') else ''}")
        return None
    if a.orden in ("confiar", "desconfiar"):
        if not a.args or a.args[0] not in ACCIONES:
            sys.exit(f"Acciones: {', '.join(sorted(set(ACCIONES) - LEER))}")
        conf = set(ajustes["confianza"])
        (conf.add if a.orden == "confiar" else conf.discard)(a.args[0])
        ajustes["confianza"] = sorted(conf)
        guardar(ajustes)
        return print(f"De confianza: {', '.join(ajustes['confianza']) or 'nada'}")
    if a.orden == "olvidar":
        for k in ("token", "equipo", "servidor"):
            ajustes.pop(k, None)
        guardar(ajustes)
        return print("Hecho: este ordenador ya no está emparejado (quítalo también en s8s → Ordenadores).")
    if not ajustes.get("token"):
        sys.exit("Primero empareja este ordenador: serena.py emparejar https://s8s… CÓDIGO")
    candado = cerrojo()
    if candado is None:
        sys.exit("serena ya está en marcha en este ordenador (mira el icono de la bandeja).")
    serena = Serena(preguntar_terminal)
    hay_escritorio = os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")
    if not a.sin_bandeja and hay_escritorio and con_bandeja(serena):
        return
    print(f"serena en marcha contra {ajustes['servidor']} (Ctrl+C para parar)", flush=True)
    try:
        serena.bucle()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
