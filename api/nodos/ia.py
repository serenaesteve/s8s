"""IA y agentes: qwen2.5:7b (Ollama) en el propio servidor."""

import json
import re

from .. import expresiones, ia, red
from . import ErrorNodo, nodo, opciones, p

HERRAMIENTAS = opciones(
    ("calculadora", "Calculadora"), ("fecha", "Fecha y hora"), ("web", "Leer una web"), ("memoria", "Memoria del flujo"),
    ("serena_archivos", "serena · archivos"), ("serena_comandos", "serena · comandos"),
    ("serena_escritorio", "serena · escritorio"), ("serena_sistema", "serena · sistema"))
CON_SERENA = ["serena_archivos", "serena_comandos", "serena_escritorio", "serena_sistema"]


def _llamar(ctx, mensajes, **kw):
    try:
        return ia.chat(mensajes, cancelado=lambda: ctx.ej.detenida, **kw)
    except ia.ErrorModelo as e:
        raise ErrorNodo(f"El modelo no responde: {e}") from None


def _historial(item):
    """Lo hablado antes en el chat (lo trae el disparador «Chat»), como mensajes para el modelo."""
    previos = item.get("historial") if isinstance(item, dict) else None
    if not isinstance(previos, list):
        return []
    mensajes = []
    for m in previos[-30:]:
        if isinstance(m, dict) and str(m.get("texto") or "").strip():
            mensajes.append({"role": "assistant" if m.get("rol") == "serena" else "user", "content": str(m["texto"])[:4000]})
    return mensajes


@nodo("chat", "ia", "Preguntar a la IA", "Le pasa un texto al modelo y devuelve su respuesta.",
      params=[
          p("prompt", "Mensaje", "textolargo", "Resume en una frase: {{ json.texto }}"),
          p("sistema", "Instrucciones", "textolargo", "Respondes en español de España, claro y breve."),
          p("formato", "Responde en", "opciones", "texto", expr=False, opciones=opciones(("texto", "Texto"), ("json", "JSON"))),
          p("temperatura", "Creatividad (0 a 1)", "numero", 0.3, expr=False),
          p("campo", "Guardar la respuesta en", "texto", "respuesta", expr=False),
      ], icono="chispa")
def chat(ctx):
    salida = []
    for i, item in ctx.cada():
        ctx.comprobar()
        mensajes = [{"role": "system", "content": ctx.texto("sistema", item, i)}, *_historial(item),
                    {"role": "user", "content": ctx.texto("prompt", item, i)}]
        m = _llamar(ctx, mensajes, formato="json" if ctx.crudo("formato") == "json" else None,
                    temperatura=float(ctx.crudo("temperatura") or 0.3))
        texto = (m.get("content") or "").strip()
        valor = texto
        if ctx.crudo("formato") == "json":
            try:
                valor = json.loads(texto or "{}")
            except ValueError:
                raise ErrorNodo("El modelo no ha devuelto un JSON válido. Prueba a pedirlo más claro en el mensaje.") from None
        salida.append({**item, (ctx.crudo("campo") or "respuesta"): valor})
    return [salida]


_TIPOS_JSON = {"texto": {"type": "string"}, "numero": {"type": "number"}, "logico": {"type": "boolean"},
               "lista": {"type": "array", "items": {"type": "string"}}}


@nodo("extraer", "ia", "Sacar datos de un texto", "Lee un texto libre (un correo, una respuesta) y saca los campos que digas.",
      params=[
          p("texto", "Texto", "textolargo", "{{ json.texto }}"),
          p("campos", "Campos", "lista", [{"nombre": "nombre", "tipo": "texto", "descripcion": "nombre de la persona"},
                                           {"nombre": "fecha", "tipo": "texto", "descripcion": "fecha en formato AAAA-MM-DD"}],
            expr=False, campos=[
                p("nombre", "Campo", "texto", "", expr=False),
                p("tipo", "Tipo", "opciones", "texto", expr=False, opciones=opciones(("texto", "Texto"), ("numero", "Número"), ("logico", "Sí/No"), ("lista", "Lista"))),
                p("descripcion", "Qué es", "texto", "", expr=False)]),
          p("destino", "Guardarlos en", "texto", "datos", expr=False, ayuda="Vacío: los pone sueltos en el elemento."),
      ], icono="pinza")
def extraer(ctx):
    campos = [c for c in (ctx.crudo("campos") or []) if str(c.get("nombre") or "").strip()]
    if not campos:
        raise ErrorNodo("Di qué campos hay que sacar.")
    esquema = {"type": "object", "required": [c["nombre"] for c in campos], "properties": {
        c["nombre"]: {**_TIPOS_JSON.get(c.get("tipo"), _TIPOS_JSON["texto"]), "description": c.get("descripcion") or ""} for c in campos}}
    lista = "\n".join(f"- {c['nombre']} ({c.get('tipo', 'texto')}): {c.get('descripcion') or ''}" for c in campos)
    salida = []
    for i, item in ctx.cada():
        ctx.comprobar()
        mensajes = [
            {"role": "system", "content": "Extraes datos de textos en español. Devuelves solo JSON con los campos pedidos. "
                                          "Si un dato no aparece, pon null; no te lo inventes."},
            {"role": "user", "content": f"Campos:\n{lista}\n\nTexto:\n\"\"\"\n{ctx.texto('texto', item, i)[:8000]}\n\"\"\""}]
        try:
            datos = ia.json_estricto(mensajes, esquema, temperatura=0, cancelado=lambda: ctx.ej.detenida)
        except ia.ErrorModelo as e:
            raise ErrorNodo(f"El modelo no responde: {e}") from None
        destino = (ctx.crudo("destino") or "").strip()
        salida.append({**item, destino: datos} if destino else {**item, **datos})
    return [salida]


@nodo("clasificar", "ia", "Clasificar", "El modelo decide a qué categoría pertenece cada elemento y lo manda por esa salida.",
      params=[
          p("texto", "Texto a clasificar", "textolargo", "{{ json.texto }}"),
          p("categorias", "Categorías", "lista", [{"nombre": "Urgente", "descripcion": "hay que responder hoy"},
                                                  {"nombre": "Normal", "descripcion": "puede esperar"}],
            expr=False, campos=[p("nombre", "Categoría", "texto", "", expr=False), p("descripcion", "Cuándo", "texto", "", expr=False)]),
      ], salidas_de="categorias", salida_extra="Sin clasificar", icono="etiqueta")
def clasificar(ctx):
    cats = [c for c in (ctx.crudo("categorias") or []) if str(c.get("nombre") or "").strip()]
    nombres = [c["nombre"].strip() for c in (ctx.crudo("categorias") or [])]
    salidas = [[] for _ in range(len(nombres) + 1)]
    if not cats:
        raise ErrorNodo("Pon al menos una categoría.")
    lista = "\n".join(f"- {c['nombre'].strip()}: {c.get('descripcion') or ''}" for c in cats)
    esquema = {"type": "object", "required": ["categoria"], "properties": {
        "categoria": {"type": "string", "enum": [c["nombre"].strip() for c in cats] + ["ninguna"]}}}
    for i, item in enumerate(ctx.items):
        ctx.comprobar()
        mensajes = [
            {"role": "system", "content": "Clasificas textos en una de las categorías dadas. Si ninguna encaja, «ninguna»."},
            {"role": "user", "content": f"Categorías:\n{lista}\n\nTexto:\n\"\"\"\n{ctx.texto('texto', item, i)[:6000]}\n\"\"\""}]
        try:
            r = ia.json_estricto(mensajes, esquema, temperatura=0, max_tokens=60, cancelado=lambda: ctx.ej.detenida)
        except ia.ErrorModelo as e:
            raise ErrorNodo(f"El modelo no responde: {e}") from None
        cat = r.get("categoria")
        k = nombres.index(cat) if cat in nombres else len(nombres)
        salidas[k].append({**item, "categoria": cat if cat in nombres else None})
    return salidas


@nodo("memoria", "ia", "Memoria", "Guarda o lee datos que se mantienen entre ejecuciones del flujo.",
      params=[
          p("accion", "Qué hace", "opciones", "leer", expr=False, opciones=opciones(
              ("leer", "Leer"), ("guardar", "Guardar"), ("borrar", "Borrar"), ("todo", "Leerlo todo"))),
          p("clave", "Clave", "texto", "contador", visible={"accion": ["leer", "guardar", "borrar"]}),
          p("valor", "Valor", "texto", "{{ json }}", visible={"accion": ["guardar"]}),
          p("campo", "Ponerlo en el campo", "texto", "memoria", expr=False, visible={"accion": ["leer", "todo"]}),
      ], icono="tarro")
def memoria(ctx):
    mem = ctx.memoria()
    accion = ctx.crudo("accion")
    salida = []
    for i, item in ctx.cada():
        if accion == "todo":
            salida.append({**item, ctx.crudo("campo") or "memoria": mem.todo()})
            continue
        clave = ctx.texto("clave", item, i).strip()
        if not clave:
            raise ErrorNodo("La clave no puede estar vacía.")
        if accion == "guardar":
            mem.guardar(clave, ctx.param("valor", item, i))
            salida.append(item)
        elif accion == "borrar":
            mem.borrar(clave)
            salida.append(item)
        else:
            salida.append({**item, ctx.crudo("campo") or "memoria": mem.leer(clave)})
    return [salida]


# ── el agente ─────────────────────────────────────────────────────────

def _herramienta(nombre, descripcion, propiedades=None, obligatorias=()):
    return {"type": "function", "function": {"name": nombre, "description": descripcion, "parameters": {
        "type": "object", "properties": {k: {"type": t, "description": d} for k, (t, d) in (propiedades or {}).items()},
        "required": list(obligatorias)}}}


SERENA_HERRAMIENTAS = {
    "serena_archivos": [
        (_herramienta("listar_archivos", "Lista lo que hay en una carpeta del ordenador del usuario.",
                      {"ruta": ("string", "carpeta, p. ej. ~/Descargas")}, ["ruta"]), "archivos.listar"),
        (_herramienta("leer_archivo", "Lee un archivo de texto del ordenador del usuario.",
                      {"ruta": ("string", "ruta del archivo")}, ["ruta"]), "archivos.leer"),
        (_herramienta("buscar_archivos", "Busca archivos por nombre (patrón con *) dentro de una carpeta.",
                      {"carpeta": ("string", "dónde buscar"), "patron": ("string", "p. ej. *.pdf")}, ["carpeta", "patron"]), "archivos.buscar"),
        (_herramienta("escribir_archivo", "Crea o sobrescribe un archivo de texto (el usuario lo confirma).",
                      {"ruta": ("string", "ruta"), "contenido": ("string", "texto"), "modo": ("string", "crear | sobrescribir | anadir")},
                      ["ruta", "contenido"]), "archivos.escribir"),
        (_herramienta("crear_carpeta", "Crea una carpeta (el usuario lo confirma).", {"ruta": ("string", "ruta")}, ["ruta"]), "archivos.carpeta"),
        (_herramienta("mover_archivo", "Mueve o renombra un archivo o carpeta (el usuario lo confirma).",
                      {"de": ("string", "origen"), "a": ("string", "destino")}, ["de", "a"]), "archivos.mover"),
        (_herramienta("borrar_archivo", "Manda un archivo a la papelera (el usuario lo confirma).", {"ruta": ("string", "ruta")}, ["ruta"]), "archivos.borrar"),
    ],
    "serena_comandos": [
        (_herramienta("ejecutar_comando", "Ejecuta una orden de terminal en el ordenador del usuario (bash) y devuelve la salida. El usuario la confirma.",
                      {"orden": ("string", "la orden"), "carpeta": ("string", "carpeta de trabajo")}, ["orden"]), "comando"),
    ],
    "serena_escritorio": [
        (_herramienta("abrir", "Abre una web, un archivo o un programa en el ordenador del usuario.",
                      {"objetivo": ("string", "URL, ruta o nombre del programa")}, ["objetivo"]), "escritorio.abrir"),
        (_herramienta("aviso", "Muestra un aviso en la pantalla del usuario.",
                      {"titulo": ("string", "título"), "texto": ("string", "texto")}, ["titulo"]), "escritorio.aviso"),
        (_herramienta("leer_portapapeles", "Lee el texto del portapapeles."), "portapapeles.leer"),
        (_herramienta("escribir_portapapeles", "Copia un texto al portapapeles.", {"texto": ("string", "texto")}, ["texto"]), "portapapeles.escribir"),
    ],
    "serena_sistema": [
        (_herramienta("info_sistema", "Batería, CPU, memoria, disco y red del ordenador del usuario."), "sistema.info"),
        (_herramienta("procesos", "Los procesos que más gastan.", {"orden": ("string", "cpu | memoria")}), "sistema.procesos"),
    ],
}

PROMPT_AGENTE = """{instrucciones}

Hoy es {hoy}. Trabajas para la persona dueña de este flujo y respondes en español de España.
Usa las herramientas cuando las necesites, de una en una, y fíjate en lo que devuelven antes de seguir.
Si una herramienta da error o la persona la rechaza, no insistas: explica qué ha pasado.
Cuando tengas la respuesta, contesta sin llamar a más herramientas."""

SIN_ORDENADOR = """
Ahora mismo no puedes usar el ordenador: no hay ninguno con serena elegido o emparejado. Si te piden algo
de él (archivos, comandos, batería…), dilo con naturalidad y explica que se empareja en s8s → Ordenadores."""


def _quitar_html(texto):
    texto = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", texto)
    texto = re.sub(r"(?s)<[^>]+>", " ", texto)
    return re.sub(r"\s+", " ", texto).strip()


@nodo("agente", "ia", "Agente", "Un agente con herramientas: decide qué pasos dar para cumplir el encargo, también en tu ordenador con serena.",
      params=[
          p("encargo", "Encargo", "textolargo", "{{ json.mensaje }}"),
          p("instrucciones", "Quién es y cómo trabaja", "textolargo", "Eres un asistente práctico y prudente."),
          p("herramientas", "Herramientas", "multiple", ["calculadora", "fecha"], expr=False, opciones=HERRAMIENTAS),
          p("equipo", "Ordenador (serena)", "equipo", None, expr=False, visible={"herramientas": CON_SERENA}),
          p("pasos", "Pasos como mucho", "numero", 6, expr=False),
      ], icono="agente")
def agente(ctx):
    elegidas = set(ctx.crudo("herramientas") or [])
    herramientas, acciones = [], {}

    def calculadora(a):
        return {"resultado": expresiones.Interprete({}, max_pasos=20_000, max_segundos=2).expresion(str(a.get("expresion", "")))}

    def leer_web(a):
        r = red.peticion("GET", str(a.get("url", "")), tiempo=20)
        texto = r.texto if "html" not in r.cabeceras.get("content-type", "") else _quitar_html(r.texto)
        return {"estado": r.estado, "texto": texto[:4000]}

    mem = ctx.memoria()
    if "calculadora" in elegidas:
        herramientas.append(_herramienta("calculadora", "Calcula una expresión (Python: + - * / ** round() …).",
                                         {"expresion": ("string", "p. ej. round(1234 * 0.21, 2)")}, ["expresion"]))
        acciones["calculadora"] = calculadora
    if "fecha" in elegidas:
        herramientas.append(_herramienta("fecha_hora", "La fecha y la hora actuales en Madrid."))
        acciones["fecha_hora"] = lambda a: {"ahora": expresiones.ahora()}
    if "web" in elegidas:
        herramientas.append(_herramienta("leer_web", "Descarga una página web y devuelve su texto.", {"url": ("string", "https://…")}, ["url"]))
        acciones["leer_web"] = leer_web
    if "memoria" in elegidas:
        herramientas.append(_herramienta("memoria_leer", "Lee un dato guardado en la memoria del flujo.", {"clave": ("string", "clave")}, ["clave"]))
        herramientas.append(_herramienta("memoria_guardar", "Guarda un dato en la memoria del flujo.",
                                         {"clave": ("string", "clave"), "valor": ("string", "valor")}, ["clave", "valor"]))
        acciones["memoria_leer"] = lambda a: {"valor": mem.leer(str(a.get("clave", "")))}
        acciones["memoria_guardar"] = lambda a: (mem.guardar(str(a.get("clave", "")), a.get("valor")), {"ok": True})[1]
    equipo = ctx.equipo() if elegidas & set(CON_SERENA) else None
    sin_ordenador = False
    for grupo in CON_SERENA:
        if grupo in elegidas:
            if not equipo:  # sin ordenador sigue siendo útil: trabaja sin esas herramientas y lo dice
                sin_ordenador = True
                continue
            for definicion, accion in SERENA_HERRAMIENTAS[grupo]:
                herramientas.append(definicion)
                acciones[definicion["function"]["name"]] = (lambda acc: lambda a: ctx.serena(equipo, acc, a, avisar=False))(accion)

    max_pasos = int(ctx.crudo("pasos") or 6)
    max_pasos = max(1, min(12, max_pasos))
    salida = []
    for i, item in ctx.cada():
        encargo = ctx.texto("encargo", item, i).strip()
        if not encargo:
            raise ErrorNodo("El encargo está vacío.")
        sistema = PROMPT_AGENTE.format(instrucciones=ctx.texto("instrucciones", item, i), hoy=expresiones.ahora())
        if sin_ordenador:
            sistema += SIN_ORDENADOR
        mensajes = [{"role": "system", "content": sistema},
                    *_historial(item), {"role": "user", "content": encargo}]
        pasos, respuesta = [], None
        for _ in range(max_pasos):
            ctx.comprobar()
            ctx.evento({"tipo": "agente", "estado": "pensando", "paso": len(pasos) + 1})
            m = _llamar(ctx, mensajes, herramientas=herramientas or None)
            llamadas = m.get("tool_calls") or []
            if not llamadas:
                respuesta = (m.get("content") or "").strip()
                break
            mensajes.append({"role": "assistant", "content": m.get("content") or "", "tool_calls": llamadas})
            for ll in llamadas[:3]:
                f = ll.get("function") or {}
                nombre, args = f.get("name"), f.get("arguments") or {}
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except ValueError:
                        args = {}
                ctx.evento({"tipo": "agente", "estado": "herramienta", "herramienta": nombre, "argumentos": args})
                try:
                    if nombre not in acciones:
                        raise ErrorNodo(f"la herramienta «{nombre}» no existe")
                    resultado = acciones[nombre](args)
                    ok = True
                except (ErrorNodo, red.ErrorRed, expresiones.ErrorExpresion, expresiones.Limite) as e:
                    resultado, ok = {"error": str(e)}, False
                texto = json.dumps(resultado, ensure_ascii=False, default=str)
                pasos.append({"herramienta": nombre, "argumentos": args, "ok": ok, "resultado": texto[:600]})
                mensajes.append({"role": "tool", "tool_name": nombre, "content": texto[:6000]})
        if respuesta is None:
            mensajes.append({"role": "user", "content": "Se acabaron los pasos. Responde ya con lo que tengas."})
            respuesta = (_llamar(ctx, mensajes).get("content") or "").strip()
        salida.append({**item, "respuesta": respuesta, "pasos": pasos})
    return [salida]
