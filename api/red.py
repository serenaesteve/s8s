"""Peticiones HTTP de los flujos, sin poder entrar en la red del servidor.

Cualquiera con cuenta puede escribir una URL en un nodo. Para que no sirva para llegar a lo que solo
escucha por dentro (SBD en 127.0.0.1:8090, Ollama, otras apps), antes de conectar se resuelve el nombre
y se exige que TODAS sus direcciones sean públicas; luego se conecta a esa misma IP (sin volver a
preguntar al DNS) y se repite la comprobación en cada redirección.
"""

import http.client
import ipaddress
import json
import os
import re
import socket
import ssl
from urllib.parse import urlencode, urljoin, urlsplit

MAX_RESPUESTA = 5 * 1024 * 1024
MAX_REDIRECCIONES = 5
AGENTE = "s8s/1 (+orquestador de flujos)"
# Solo para las pruebas: deja llamar a 127.0.0.1 (los servidores falsos de las pruebas).
PERMITIR_LOCAL = os.environ.get("S8S_RED_LOCAL") == "1"


class ErrorRed(Exception):
    pass


def _direccion_publica(host, puerto):
    try:
        infos = socket.getaddrinfo(host, puerto, type=socket.SOCK_STREAM)
    except socket.gaierror:
        raise ErrorRed(f"No se encuentra el servidor «{host}».") from None
    ips = []
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        if getattr(ip, "ipv4_mapped", None):
            ip = ip.ipv4_mapped
        if not ip.is_global and not (PERMITIR_LOCAL and ip.is_loopback):
            raise ErrorRed(f"«{host}» apunta a una dirección interna ({ip}): por seguridad, s8s solo llama a direcciones públicas.")
        ips.append(str(ip))
    if not ips:
        raise ErrorRed(f"No se encuentra el servidor «{host}».")
    return ips[0]


class _HTTPFijo(http.client.HTTPConnection):
    def __init__(self, host, ip, **kw):
        super().__init__(host, **kw)
        self._ip = ip

    def connect(self):
        self.sock = socket.create_connection((self._ip, self.port), self.timeout)


class _HTTPSFijo(http.client.HTTPSConnection):
    def __init__(self, host, ip, **kw):
        super().__init__(host, context=ssl.create_default_context(), **kw)
        self._ip = ip

    def connect(self):
        crudo = socket.create_connection((self._ip, self.port), self.timeout)
        self.sock = self._context.wrap_socket(crudo, server_hostname=self.host)


class Respuesta:
    def __init__(self, estado, cabeceras, cuerpo, url):
        self.estado, self.cabeceras, self.cuerpo, self.url = estado, cabeceras, cuerpo, url

    @property
    def texto(self):
        tipo = self.cabeceras.get("content-type", "")
        codif = "utf-8"
        if "charset=" in tipo:
            codif = tipo.split("charset=")[-1].split(";")[0].strip() or "utf-8"
        try:
            return self.cuerpo.decode(codif, errors="replace")
        except LookupError:
            return self.cuerpo.decode("utf-8", errors="replace")

    def json(self):
        try:
            return json.loads(self.texto)
        except ValueError:
            raise ErrorRed(f"{self.url} no ha devuelto un JSON válido.") from None

    def contenido(self):
        """JSON si lo es; si no, el texto."""
        if "json" in self.cabeceras.get("content-type", ""):
            try:
                return json.loads(self.texto)
            except ValueError:
                pass
        return self.texto


def peticion(metodo, url, cabeceras=None, consulta=None, cuerpo=None, json_=None, tiempo=30, seguir=True):
    metodo = (metodo or "GET").upper()
    if metodo not in ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD"):
        raise ErrorRed(f"Método HTTP no admitido: {metodo}")
    if consulta:
        url += ("&" if "?" in url else "?") + urlencode({k: v for k, v in consulta.items() if v is not None})
    cab = {"User-Agent": AGENTE, "Accept": "*/*"}
    cab.update({str(k): str(v) for k, v in (cabeceras or {}).items() if k})
    datos = None
    if json_ is not None:
        datos = json.dumps(json_, ensure_ascii=False, default=str).encode("utf-8")
        cab.setdefault("Content-Type", "application/json; charset=utf-8")
    elif cuerpo is not None:
        datos = cuerpo if isinstance(cuerpo, bytes) else str(cuerpo).encode("utf-8")
    for _ in range(MAX_REDIRECCIONES + 1):
        partes = urlsplit(url)
        if partes.scheme not in ("http", "https") or not partes.hostname:
            raise ErrorRed(f"La URL «{url[:120]}» no es válida: tiene que empezar por http:// o https://")
        puerto = partes.port or (443 if partes.scheme == "https" else 80)
        ip = _direccion_publica(partes.hostname, puerto)
        clase = _HTTPSFijo if partes.scheme == "https" else _HTTPFijo
        con = clase(partes.hostname, ip, port=puerto, timeout=tiempo)
        ruta = (partes.path or "/") + (f"?{partes.query}" if partes.query else "")
        try:
            con.request(metodo, ruta, body=datos, headers=cab)
            r = con.getresponse()
            cuerpo_r = r.read(MAX_RESPUESTA + 1)
        except (OSError, http.client.HTTPException, ssl.SSLError) as e:
            raise ErrorRed(f"No se ha podido conectar con {partes.hostname}: {e}") from None
        finally:
            con.close()
        if len(cuerpo_r) > MAX_RESPUESTA:
            raise ErrorRed("La respuesta pasa de 5 MB.")
        todas = r.getheaders()
        cabeceras_r = {k.lower(): v for k, v in todas}
        if seguir and r.status in (301, 302, 303, 307, 308) and "location" in cabeceras_r:
            url = urljoin(url, cabeceras_r["location"])
            if r.status == 303 or (r.status in (301, 302) and metodo == "POST"):
                metodo, datos = "GET", None
            continue
        resp = Respuesta(r.status, cabeceras_r, cuerpo_r, url)
        resp.cabeceras_todas = todas
        return resp
    raise ErrorRed("Demasiadas redirecciones.")


class Sesion:
    """Navegador mínimo: galletas por dominio y ruta, y redirecciones seguidas a mano.

    Lo usan sforms y scloud, que se entran con la cuenta común de soffice: se entra en soffice y se
    sigue el ida y vuelta /sso/entrar → soffice /sso/autorizar → /sso/vuelta, como haría el navegador."""

    def __init__(self):
        self.galletas = {}      # host → {nombre: (valor, ruta)}

    def _guardar(self, host, cabecera):
        for trozo in re.split(r", (?=[^;=, ]+=)", cabecera):
            partes = [p.strip() for p in trozo.split(";")]
            if "=" not in partes[0]:
                continue
            nombre, valor = partes[0].split("=", 1)
            ruta = "/"
            borrar = not valor
            for p in partes[1:]:
                k, _, v = p.partition("=")
                if k.lower() == "path" and v:
                    ruta = v
                if k.lower() == "max-age" and v.strip() in ("0", "-1"):
                    borrar = True
            tarro = self.galletas.setdefault(host, {})
            if borrar:
                tarro.pop(nombre, None)
            else:
                tarro[nombre] = (valor, ruta)

    def _cabecera(self, host, ruta):
        tarro = self.galletas.get(host, {})
        return "; ".join(f"{k}={v}" for k, (v, r) in tarro.items() if ruta.startswith(r.rstrip("/") or "/"))

    def __call__(self, metodo, url, cabeceras=None, **kw):
        for _ in range(MAX_REDIRECCIONES + 3):
            partes = urlsplit(url)
            cab = dict(cabeceras or {})
            galletas = self._cabecera(partes.hostname, partes.path or "/")
            if galletas:
                cab["Cookie"] = galletas
            r = peticion(metodo, url, cabeceras=cab, seguir=False, **kw)
            for k, v in r.cabeceras_todas:
                if k.lower() == "set-cookie":
                    self._guardar(partes.hostname, v)
            if r.estado in (301, 302, 303, 307, 308) and "location" in r.cabeceras:
                url = urljoin(url, r.cabeceras["location"])
                metodo, kw = "GET", {k: v for k, v in kw.items() if k not in ("json_", "cuerpo", "consulta")}
                continue
            return r
        raise ErrorRed("Demasiadas redirecciones.")
