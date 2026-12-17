"""Tus apps: HTTP, SBD, sforms, scloud (con la cuenta común de soffice) y correo."""

import json
import smtplib
import ssl
from email.message import EmailMessage
from urllib.parse import quote

from .. import red
from . import ErrorNodo, nodo, opciones, p

# Tipos de credencial: qué campos piden en el formulario y cuáles son secretos (no se vuelven a enseñar).
CREDENCIALES = {
    "soffice": {"nombre": "Cuenta de soffice (sforms y scloud)", "campos": [
        {"nombre": "correo", "etiqueta": "Correo", "tipo": "email"},
        {"nombre": "contrasena", "etiqueta": "Contraseña", "tipo": "password", "secreto": True},
        {"nombre": "soffice", "etiqueta": "Dirección de soffice", "defecto": "https://soffice.serenaesteve.com"},
        {"nombre": "sforms", "etiqueta": "Dirección de sforms", "defecto": "https://sforms.serenaesteve.com"},
        {"nombre": "scloud", "etiqueta": "Dirección de scloud", "defecto": "https://scloud.serenaesteve.com"}]},
    "sbd": {"nombre": "Clave de API de SBD", "campos": [
        {"nombre": "url", "etiqueta": "Servidor", "defecto": "https://sbd.serenaesteve.com"},
        {"nombre": "clave", "etiqueta": "Clave de API (sbd_…)", "tipo": "password", "secreto": True}]},
    "smtp": {"nombre": "Correo saliente (SMTP)", "campos": [
        {"nombre": "servidor", "etiqueta": "Servidor SMTP", "defecto": "smtp.gmail.com"},
        {"nombre": "puerto", "etiqueta": "Puerto", "defecto": "465"},
        {"nombre": "seguridad", "etiqueta": "Seguridad (ssl o starttls)", "defecto": "ssl"},
        {"nombre": "usuario", "etiqueta": "Usuario"},
        {"nombre": "contrasena", "etiqueta": "Contraseña de aplicación", "tipo": "password", "secreto": True},
        {"nombre": "remitente", "etiqueta": "Remitente (Nombre <correo>)"}]},
    "cabecera": {"nombre": "Cabecera HTTP (token)", "campos": [
        {"nombre": "nombre", "etiqueta": "Cabecera", "defecto": "Authorization"},
        {"nombre": "valor", "etiqueta": "Valor (p. ej. Bearer …)", "tipo": "password", "secreto": True}]},
}


def _red(f, *a, **k):
    try:
        return f(*a, **k)
    except red.ErrorRed as e:
        raise ErrorNodo(str(e)) from None


# ── HTTP ──────────────────────────────────────────────────────────────

@nodo("http", "apps", "Petición HTTP", "Llama a cualquier API o web pública.",
      params=[
          p("metodo", "Método", "opciones", "GET", expr=False, opciones=opciones(
              ("GET", "GET"), ("POST", "POST"), ("PUT", "PUT"), ("PATCH", "PATCH"), ("DELETE", "DELETE"))),
          p("url", "URL", "texto", "https://"),
          p("credencial", "Credencial (opcional)", "credencial", None, tipos=["cabecera"], expr=False),
          p("consulta", "Parámetros de la URL", "clave_valor", []),
          p("cabeceras", "Cabeceras", "clave_valor", []),
          p("cuerpo", "Cuerpo (JSON)", "json", "", visible={"metodo": ["POST", "PUT", "PATCH", "DELETE"]}),
          p("campo", "Guardar la respuesta en", "texto", "respuesta", expr=False, ayuda="Vacío: la respuesta sustituye al elemento."),
          p("fallo", "Si responde 4xx o 5xx", "opciones", "error", expr=False, opciones=opciones(("error", "Fallar"), ("seguir", "Seguir con el código de estado"))),
      ], icono="globo")
def http(ctx):
    cred = ctx.credencial(ctx.crudo("credencial"), ["cabecera"]) if ctx.crudo("credencial") else None
    salida = []
    for i, item in ctx.cada():
        ctx.comprobar()
        cab = {f.get("clave"): f.get("valor") for f in ctx.param("cabeceras", item, i) or [] if f.get("clave")}
        if cred:
            cab[cred.get("nombre") or "Authorization"] = cred.get("valor", "")
        consulta = {f.get("clave"): f.get("valor") for f in ctx.param("consulta", item, i) or [] if f.get("clave")}
        cuerpo = ctx.param("cuerpo", item, i) if ctx.crudo("metodo") != "GET" else None
        kw = {}
        if isinstance(cuerpo, (dict, list)):
            kw["json_"] = cuerpo
        elif isinstance(cuerpo, str) and cuerpo.strip():
            try:
                kw["json_"] = json.loads(cuerpo)
            except ValueError:
                kw["cuerpo"] = cuerpo
        r = _red(red.peticion, ctx.crudo("metodo"), ctx.texto("url", item, i).strip(), cabeceras=cab, consulta=consulta, **kw)
        if r.estado >= 400 and ctx.crudo("fallo") != "seguir":
            raise ErrorNodo(f"{r.url} ha respondido {r.estado}: {r.texto[:300]}")
        contenido = r.contenido()
        campo = (ctx.crudo("campo") or "").strip()
        if campo:
            salida.append({**item, campo: contenido, "estado_http": r.estado})
        elif isinstance(contenido, list):
            salida.extend(x if isinstance(x, dict) else {"valor": x} for x in contenido)
        else:
            salida.append(contenido if isinstance(contenido, dict) else {"respuesta": contenido, "estado_http": r.estado})
    return [salida]


# ── SBD ───────────────────────────────────────────────────────────────

@nodo("sbd", "apps", "SBD", "Ejecuta una orden en tu base de datos SBD (en su lenguaje, en español).",
      params=[
          p("credencial", "Clave de API", "credencial", None, tipos=["sbd"], expr=False),
          p("base", "Base", "texto", "", expr=False),
          p("orden", "Orden", "textolargo", 'buscar clientes donde ciudad = ? limite 50'),
          p("parametros", "Parámetros (los ? en orden)", "lista", [{"valor": "Madrid"}], campos=[p("valor", "Valor", "texto", "")]),
          p("una_vez", "Ejecutar una sola vez (no por cada elemento)", "logico", True, expr=False),
      ], icono="base")
def sbd(ctx):
    cred = ctx.credencial(ctx.crudo("credencial"), ["sbd"])
    url = (cred.get("url") or "").rstrip("/") + "/api/v1/ejecutar"
    pares = ctx.cada()[:1] if ctx.crudo("una_vez") else ctx.cada()
    salida = []
    for i, item in pares:
        ctx.comprobar()
        orden = ctx.texto("orden", item, i).strip()
        params = [f.get("valor") for f in ctx.param("parametros", item, i) or []]
        cuerpo = {"orden": orden, "parametros": params}
        if ctx.crudo("base"):
            cuerpo["base"] = ctx.crudo("base")
        r = _red(red.peticion, "POST", url, cabeceras={"Authorization": f"Bearer {cred.get('clave', '')}"}, json_=cuerpo)
        datos = r.contenido() if isinstance(r.contenido(), dict) else {}
        if r.estado >= 400 or datos.get("error"):
            raise ErrorNodo(f"SBD: {datos.get('error') or r.texto[:300]}")
        ultimo = (datos.get("resultados") or [{}])[-1]
        columnas, filas = ultimo.get("columnas"), ultimo.get("filas")
        if columnas and filas is not None:
            nombres = [c["nombre"] if isinstance(c, dict) else c for c in columnas]
            salida.extend(dict(zip(nombres, f)) for f in filas)
        else:
            salida.append({"mensaje": ultimo.get("mensaje"), "filas_afectadas": ultimo.get("filas_afectadas", ultimo.get("rowcount"))})
    return [salida]


# ── cuenta de soffice: sforms y scloud ────────────────────────────────

def _entrar_suite(ctx, cid, app):
    """Una sesión ya dentro de sforms o scloud con la cuenta común (se guarda durante la ejecución)."""
    cache = ctx.ej.__dict__.setdefault("_suite", {})
    if (cid, app) in cache:
        return cache[(cid, app)]
    cred = ctx.credencial(cid, ["soffice"])
    s = red.Sesion()
    base_soffice = (cred.get("soffice") or "").rstrip("/")
    base_app = (cred.get(app) or "").rstrip("/")
    r = _red(s, "POST", base_soffice + "/api/entrar", cabeceras={"X-Soffice": "1"},
             json_={"correo": cred.get("correo", ""), "contrasena": cred.get("contrasena", "")})
    if r.estado != 200:
        raise ErrorNodo(f"soffice no deja entrar: {_mensaje(r)}")
    r = _red(s, "GET", base_app + "/sso/entrar")
    if "error" in r.url:
        raise ErrorNodo(f"No se ha podido entrar en {app} con la cuenta de soffice.")
    cache[(cid, app)] = (s, base_app)
    return s, base_app


def _mensaje(r):
    try:
        return r.json().get("error") or f"HTTP {r.estado}"
    except red.ErrorRed:
        return f"HTTP {r.estado}"


def _get(s, url, **kw):
    r = _red(s, "GET", url, **kw)
    if r.estado >= 400:
        raise ErrorNodo(_mensaje(r))
    return r.json()


def sforms_respuestas(ctx, cid, fid):
    s, base = _entrar_suite(ctx, cid, "sforms")
    datos = _get(s, f"{base}/api/formularios/{int(fid)}/respuestas")
    preguntas = ((datos.get("formulario") or {}).get("contenido") or {}).get("preguntas") or []
    titulos = {str(q.get("id")): (q.get("titulo") or q.get("texto") or str(q.get("id"))) for q in preguntas if isinstance(q, dict)}
    salida = []
    for r in datos.get("respuestas") or []:
        valores = r.get("valores") or {}
        legibles = {titulos.get(str(k), str(k)): v for k, v in valores.items()} if isinstance(valores, dict) else {"valores": valores}
        salida.append({"id": r.get("id"), "enviada_en": r.get("enviada_en"), **legibles})
    return salida


@nodo("sforms", "apps", "sforms", "Lee tus formularios y sus respuestas.",
      params=[
          p("credencial", "Cuenta de soffice", "credencial", None, tipos=["soffice"], expr=False),
          p("accion", "Qué hace", "opciones", "respuestas", expr=False, opciones=opciones(
              ("respuestas", "Respuestas de un formulario"), ("formularios", "Mis formularios"))),
          p("formulario", "Formulario (número)", "numero", None, visible={"accion": ["respuestas"]},
            ayuda="Está en su dirección: /#/f/123."),
      ], icono="formulario", por_elemento=False)
def sforms(ctx):
    cid = ctx.crudo("credencial")
    if ctx.crudo("accion") == "formularios":
        s, base = _entrar_suite(ctx, cid, "sforms")
        return [_get(s, base + "/api/formularios")]
    return [sforms_respuestas(ctx, cid, ctx.numero("formulario"))]


@nodo("scloud", "apps", "scloud", "Busca, lee y guarda archivos en tu nube scloud.",
      params=[
          p("credencial", "Cuenta de soffice", "credencial", None, tipos=["soffice"], expr=False),
          p("accion", "Qué hace", "opciones", "buscar", expr=False, opciones=opciones(
              ("buscar", "Buscar archivos"), ("recientes", "Archivos recientes"), ("leer", "Leer un archivo de texto"),
              ("guardar", "Guardar un archivo de texto"))),
          p("q", "Buscar", "texto", "", visible={"accion": ["buscar"]}),
          p("id", "Archivo (id)", "texto", "{{ json.id }}", visible={"accion": ["leer"]}),
          p("ruta", "Ruta en la nube", "texto", "s8s/informe.txt", visible={"accion": ["guardar"]},
            ayuda="Las carpetas que falten se crean solas."),
          p("contenido", "Contenido", "textolargo", "{{ json.texto }}", visible={"accion": ["guardar"]}),
      ], icono="nube")
def scloud(ctx):
    s, base = _entrar_suite(ctx, ctx.crudo("credencial"), "scloud")
    accion = ctx.crudo("accion")
    if accion == "recientes":
        return [_get(s, base + "/api/recientes")]
    salida = []
    for i, item in ctx.cada():
        ctx.comprobar()
        if accion == "buscar":
            r = _get(s, base + "/api/buscar", consulta={"q": ctx.texto("q", item, i)})
            salida.extend(r if isinstance(r, list) else r.get("resultados") or r.get("nodos") or [r])
        elif accion == "leer":
            aid = str(ctx.texto("id", item, i)).strip()
            if not aid.isdigit():
                raise ErrorNodo("El id del archivo tiene que ser un número.")
            r = _red(s, "GET", f"{base}/api/bajar/{aid}")
            if r.estado >= 400:
                raise ErrorNodo(_mensaje(r))
            if len(r.cuerpo) > 1_000_000:
                raise ErrorNodo("El archivo pasa de 1 MB: s8s solo lee archivos de texto pequeños.")
            salida.append({**item, "texto": r.cuerpo.decode("utf-8", errors="replace")})
        else:
            ruta = ctx.texto("ruta", item, i).strip().strip("/")
            datos = ctx.texto("contenido", item, i).encode("utf-8")
            r = _red(s, "PUT", f"{base}/api/subir?ruta={quote(ruta)}", cabeceras={"X-Scloud": "1"}, cuerpo=datos)
            if r.estado >= 400:
                raise ErrorNodo(_mensaje(r))
            salida.append({**item, "guardado": ruta, "bytes": len(datos)})
    return [salida]


# ── correo ────────────────────────────────────────────────────────────

@nodo("correo", "apps", "Enviar correo", "Manda un correo por tu servidor SMTP (Gmail, Outlook, el tuyo…).",
      params=[
          p("credencial", "Cuenta de correo", "credencial", None, tipos=["smtp"], expr=False),
          p("para", "Para", "texto", "{{ json.correo }}", ayuda="Varios, separados por comas."),
          p("asunto", "Asunto", "texto", "Aviso de s8s"),
          p("texto", "Mensaje", "textolargo", "Hola {{ json.nombre }}:\n\n"),
      ], icono="sobre")
def correo(ctx):
    cred = ctx.credencial(ctx.crudo("credencial"), ["smtp"])
    servidor, puerto = cred.get("servidor", ""), int(cred.get("puerto") or 465)
    _red(red._direccion_publica, servidor, puerto)
    salida = []
    try:
        if (cred.get("seguridad") or "ssl").lower() == "ssl":
            smtp = smtplib.SMTP_SSL(servidor, puerto, timeout=30, context=ssl.create_default_context())
        else:
            smtp = smtplib.SMTP(servidor, puerto, timeout=30)
            smtp.starttls(context=ssl.create_default_context())
        with smtp:
            if cred.get("usuario"):
                smtp.login(cred["usuario"], cred.get("contrasena", ""))
            for i, item in ctx.cada():
                ctx.comprobar()
                para = [x.strip() for x in ctx.texto("para", item, i).split(",") if x.strip()]
                if not para or len(para) > 20:
                    raise ErrorNodo("Pon entre 1 y 20 destinatarios.")
                m = EmailMessage()
                m["From"] = cred.get("remitente") or cred.get("usuario")
                m["To"] = ", ".join(para)
                m["Subject"] = ctx.texto("asunto", item, i)[:200]
                m.set_content(ctx.texto("texto", item, i))
                smtp.send_message(m)
                salida.append({**item, "enviado_a": para})
    except smtplib.SMTPAuthenticationError:
        raise ErrorNodo("El servidor de correo no acepta el usuario o la contraseña (en Gmail hace falta una contraseña de aplicación).") from None
    except (smtplib.SMTPException, OSError) as e:
        raise ErrorNodo(f"No se ha podido enviar: {e}") from None
    return [salida]
