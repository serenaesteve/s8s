"""Lógica y datos: decidir, transformar y combinar elementos."""

import time

from .. import expresiones
from . import ErrorNodo, nodo, opciones, p

OPERADORES = opciones(
    ("igual", "es igual a"), ("distinto", "es distinto de"), ("contiene", "contiene"), ("no_contiene", "no contiene"),
    ("empieza", "empieza por"), ("termina", "termina en"), ("mayor", "es mayor que"), ("mayor_igual", "es mayor o igual que"),
    ("menor", "es menor que"), ("menor_igual", "es menor o igual que"), ("vacio", "está vacío"), ("no_vacio", "no está vacío"),
    ("verdadero", "es verdadero"), ("falso", "es falso"))
CONDICION = [
    p("valor", "Valor", "texto", "{{ json.campo }}"),
    p("operador", "", "opciones", "igual", opciones=OPERADORES, expr=False),
    p("comparar", "Con", "texto", "", visible={"operador": ["igual", "distinto", "contiene", "no_contiene", "empieza", "termina",
                                                          "mayor", "mayor_igual", "menor", "menor_igual"]}),
]


def _num(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return v
    if isinstance(v, str) and v.strip():
        return expresiones._numero(v, None)
    return None


def _vacio(v):
    return v is None or v == "" or v == [] or v == {}


def cumple(valor, operador, comparar):
    if operador == "vacio":
        return _vacio(valor)
    if operador == "no_vacio":
        return not _vacio(valor)
    if operador == "verdadero":
        return valor is True or str(valor).strip().lower() in ("true", "verdadero", "sí", "si", "1")
    if operador == "falso":
        return not cumple(valor, "verdadero", None)
    a, b = _num(valor), _num(comparar)
    if operador in ("mayor", "mayor_igual", "menor", "menor_igual"):
        if a is None or b is None:
            a, b = str(valor or ""), str(comparar or "")
        return {"mayor": a > b, "mayor_igual": a >= b, "menor": a < b, "menor_igual": a <= b}[operador]
    if operador in ("igual", "distinto"):
        igual = (a == b) if a is not None and b is not None else str("" if valor is None else valor) == str("" if comparar is None else comparar)
        return igual if operador == "igual" else not igual
    texto, buscado = ("" if valor is None else str(valor)).lower(), ("" if comparar is None else str(comparar)).lower()
    if isinstance(valor, list) and operador in ("contiene", "no_contiene"):
        dentro = any(str(x).lower() == buscado for x in valor)
    else:
        dentro = buscado in texto
    return {"contiene": dentro, "no_contiene": not dentro, "empieza": texto.startswith(buscado),
            "termina": texto.endswith(buscado)}[operador]


def evaluar_condiciones(ctx, nombre, item, i, modo="todas"):
    filas = ctx.param(nombre, item, i) or []
    if not filas:
        return True
    resultados = [cumple(f.get("valor"), f.get("operador", "igual"), f.get("comparar")) for f in filas]
    return all(resultados) if modo == "todas" else any(resultados)


@nodo("si", "logica", "Si", "Manda cada elemento por «Sí» o por «No» según una condición.",
      params=[
          p("condiciones", "Condiciones", "lista", [{"valor": "{{ json.campo }}", "operador": "igual", "comparar": ""}], campos=CONDICION),
          p("modo", "Se cumple si", "opciones", "todas", expr=False, opciones=opciones(("todas", "se cumplen todas"), ("alguna", "se cumple alguna"))),
      ], salidas=("Sí", "No"), icono="rama")
def si(ctx):
    modo = ctx.crudo("modo")
    si_, no = [], []
    for i, item in enumerate(ctx.items):
        (si_ if evaluar_condiciones(ctx, "condiciones", item, i, modo) else no).append(item)
    return [si_, no]


@nodo("switch", "logica", "Según el caso", "Reparte los elementos por varias salidas, una por regla.",
      params=[
          p("reglas", "Reglas (la primera que se cumpla)", "lista",
            [{"nombre": "Caso 1", "valor": "{{ json.tipo }}", "operador": "igual", "comparar": "a"}],
            campos=[p("nombre", "Salida", "texto", "Caso", expr=False)] + CONDICION),
          p("todas", "Mandarlo por todas las que se cumplan", "logico", False, expr=False),
      ], salidas_de="reglas", salida_extra="Otro", icono="ramas")
def switch(ctx):
    reglas = ctx.crudo("reglas") or []
    salidas = [[] for _ in range(len(reglas) + 1)]
    for i, item in enumerate(ctx.items):
        filas = ctx.param("reglas", item, i) or []
        alguna = False
        for k, f in enumerate(filas):
            if cumple(f.get("valor"), f.get("operador", "igual"), f.get("comparar")):
                salidas[k].append(item)
                alguna = True
                if not ctx.crudo("todas"):
                    break
        if not alguna:
            salidas[-1].append(item)
    return salidas


@nodo("filtrar", "logica", "Filtrar", "Deja pasar solo los elementos que cumplen las condiciones.",
      params=[
          p("condiciones", "Condiciones", "lista", [{"valor": "{{ json.campo }}", "operador": "no_vacio", "comparar": ""}], campos=CONDICION),
          p("modo", "Pasan si", "opciones", "todas", expr=False, opciones=opciones(("todas", "se cumplen todas"), ("alguna", "se cumple alguna"))),
      ], salidas=("Pasan", "Descartados"), icono="embudo")
def filtrar(ctx):
    pasan, fuera = [], []
    for i, item in enumerate(ctx.items):
        (pasan if evaluar_condiciones(ctx, "condiciones", item, i, ctx.crudo("modo")) else fuera).append(item)
    return [pasan, fuera]


def _poner(destino, ruta, valor):
    """«cliente.nombre» crea {"cliente": {"nombre": …}}."""
    partes = [x for x in str(ruta).split(".") if x]
    if not partes:
        return
    d = destino
    for k in partes[:-1]:
        if not isinstance(d.get(k), dict):
            d[k] = {}
        d = d[k]
    d[partes[-1]] = valor


@nodo("editar", "logica", "Editar campos", "Añade, cambia o quita campos de cada elemento.",
      params=[
          p("campos", "Campos", "lista", [{"nombre": "saludo", "valor": "Hola {{ json.nombre }}"}],
            campos=[p("nombre", "Campo", "texto", "", expr=False, ayuda="Vale «a.b» para un campo dentro de otro."),
                    p("valor", "Valor", "texto", "")]),
          p("mantener", "Mantener el resto de campos", "logico", True, expr=False),
          p("quitar", "Quitar estos campos", "texto", "", expr=False, ayuda="Separados por comas."),
      ], icono="lapiz")
def editar(ctx):
    salida = []
    quitar = [x.strip() for x in str(ctx.crudo("quitar") or "").split(",") if x.strip()]
    for i, item in enumerate(ctx.items):
        nuevo = dict(item) if ctx.crudo("mantener") else {}
        for f in ctx.param("campos", item, i) or []:
            if str(f.get("nombre") or "").strip():
                _poner(nuevo, f["nombre"].strip(), f.get("valor"))
        for q in quitar:
            nuevo.pop(q, None)
        salida.append(nuevo)
    return [salida]


CODIGO_EJEMPLO = '''# «items» son los elementos que llegan (una lista de diccionarios).
# Devuelve una lista de diccionarios (o uno solo).
total = sum(numero(x.get("importe"), 0) for x in items)
return {"elementos": len(items), "total": round(total, 2)}
'''


@nodo("codigo", "logica", "Código", "Python sencillo para lo que no hace ningún nodo.",
      params=[
          p("modo", "Se ejecuta", "opciones", "todos", expr=False, opciones=opciones(
              ("todos", "Una vez con todos los elementos (items)"), ("cada", "Una vez por elemento (json)"))),
          p("codigo", "Código", "codigo", CODIGO_EJEMPLO,
            ayuda="Python sin import ni archivos: if, for, def, listas, diccionarios, f-strings. Funciones extra: numero(), fecha(), ahora(), hoy(), json_leer(), json_texto(). print() sale en el registro."),
      ], icono="codigo", por_elemento=False)
def codigo(ctx):
    texto = ctx.crudo("codigo") or ""
    comunes = {"nodo": ctx.ej.ver_nodo, "ejecucion": {"id": ctx.ej.id, "modo": ctx.ej.modo}}
    salida = []
    try:
        if ctx.crudo("modo") == "cada":
            for i, item in enumerate(ctx.items or [{}]):
                r, impreso = expresiones.ejecutar_codigo(texto, {**comunes, "json": item, "indice": i, "items": ctx.items})
                for linea in impreso:
                    ctx.apuntar(linea)
                salida.extend(_a_elementos(r if r is not None else item))
        else:
            r, impreso = expresiones.ejecutar_codigo(texto, {**comunes, "items": ctx.items})
            for linea in impreso:
                ctx.apuntar(linea)
            salida = _a_elementos(r)
    except (expresiones.ErrorExpresion, expresiones.Limite) as e:
        raise ErrorNodo(f"Código: {e}") from None
    return [salida]


def _a_elementos(r):
    if r is None:
        return []
    if isinstance(r, dict):
        return [r]
    if isinstance(r, (list, tuple)):
        return [x if isinstance(x, dict) else {"valor": x} for x in r]
    return [{"valor": r}]


@nodo("combinar", "logica", "Combinar", "Junta lo que llega por dos entradas.",
      params=[
          p("modo", "Cómo", "opciones", "anadir", expr=False, opciones=opciones(
              ("anadir", "Uno detrás de otro (A y luego B)"), ("posicion", "Por posición (el 1.º de A con el 1.º de B…)"),
              ("campo", "Por un campo en común"), ("esperar", "Esperar a las dos y sacar solo A"))),
          p("campo_a", "Campo en A", "texto", "id", expr=False, visible={"modo": ["campo"]}),
          p("campo_b", "Campo en B", "texto", "id", expr=False, visible={"modo": ["campo"]}),
          p("tipo_union", "Si no hay pareja", "opciones", "interna", expr=False, visible={"modo": ["campo"]}, opciones=opciones(
              ("interna", "Se queda fuera"), ("izquierda", "Sale el de A solo"))),
      ], entradas=2, icono="union", por_elemento=False)
def combinar(ctx):
    a = ctx.entradas[0]
    b = ctx.entradas[1] if len(ctx.entradas) > 1 else []
    modo = ctx.crudo("modo")
    if modo == "anadir":
        return [a + b]
    if modo == "esperar":
        return [a]
    if modo == "posicion":
        return [[{**x, **y} for x, y in zip(a, b)]]
    ca, cb = ctx.crudo("campo_a") or "id", ctx.crudo("campo_b") or "id"
    indice = {}
    for y in b:
        indice.setdefault(str(y.get(cb)), []).append(y)
    salida = []
    for x in a:
        parejas = indice.get(str(x.get(ca)))
        if parejas:
            salida.extend({**x, **y} for y in parejas)
        elif ctx.crudo("tipo_union") == "izquierda":
            salida.append(x)
    return [salida]


@nodo("dividir", "logica", "Separar lista", "Convierte un campo con una lista en un elemento por cada valor.",
      params=[
          p("campo", "Campo con la lista", "texto", "lista", expr=False),
          p("incluir", "Llevar también el resto de campos", "logico", False, expr=False),
      ], icono="separar", por_elemento=False)
def dividir(ctx):
    campo = ctx.crudo("campo") or ""
    salida = []
    for item in ctx.items:
        v = item
        for k in campo.split("."):
            v = v.get(k) if isinstance(v, dict) else None
        if not isinstance(v, list):
            raise ErrorNodo(f"El campo «{campo}» no es una lista en todos los elementos.")
        resto = {k: x for k, x in item.items() if k != campo} if ctx.crudo("incluir") else {}
        for x in v:
            salida.append({**resto, **x} if isinstance(x, dict) else {**resto, campo: x})
    return [salida]


@nodo("agregar", "logica", "Juntar en uno", "Junta todos los elementos en uno solo, con sus valores en listas o resumidos.",
      params=[
          p("modo", "Cómo", "opciones", "lista", expr=False, opciones=opciones(
              ("lista", "Todos en una lista"), ("resumen", "Resumir un campo (suma, media, cuenta…)"))),
          p("nombre", "Nombre del campo de salida", "texto", "elementos", expr=False, visible={"modo": ["lista"]}),
          p("agrupar", "Agrupar por (opcional)", "texto", "", expr=False, visible={"modo": ["resumen"]}),
          p("campo", "Campo a resumir", "texto", "importe", expr=False, visible={"modo": ["resumen"]}),
          p("operacion", "Operación", "opciones", "suma", expr=False, visible={"modo": ["resumen"]}, opciones=opciones(
              ("suma", "Suma"), ("media", "Media"), ("cuenta", "Cuenta"), ("minimo", "Mínimo"), ("maximo", "Máximo"))),
      ], icono="juntar", por_elemento=False)
def agregar(ctx):
    if ctx.crudo("modo") != "resumen":
        return [[{ctx.crudo("nombre") or "elementos": ctx.items}]]
    grupo, campo, op = ctx.crudo("agrupar"), ctx.crudo("campo"), ctx.crudo("operacion")
    grupos = {}
    for item in ctx.items:
        grupos.setdefault(str(item.get(grupo)) if grupo else "", []).append(item)
    salida = []
    for clave, filas in grupos.items():
        nums = [n for n in (expresiones._numero(f.get(campo), None) for f in filas) if n is not None]
        valor = {"suma": sum(nums), "media": (sum(nums) / len(nums)) if nums else None, "cuenta": len(filas),
                 "minimo": min(nums) if nums else None, "maximo": max(nums) if nums else None}[op]
        if isinstance(valor, float):
            valor = round(valor, 4)
        salida.append({**({grupo: filas[0].get(grupo)} if grupo else {}), f"{op}_{campo}" if op != "cuenta" else "cuenta": valor})
    return [salida]


@nodo("ordenar", "logica", "Ordenar y limitar", "Ordena por un campo y se queda con los primeros.",
      params=[
          p("campo", "Ordenar por", "texto", "", expr=False, ayuda="Vacío: no ordena."),
          p("sentido", "Sentido", "opciones", "asc", expr=False, opciones=opciones(("asc", "De menor a mayor"), ("desc", "De mayor a menor"))),
          p("limite", "Quedarse con (0 = todos)", "numero", 0, expr=False),
          p("unicos", "Quitar repetidos por ese campo", "logico", False, expr=False),
      ], icono="ordenar", por_elemento=False)
def ordenar(ctx):
    items = list(ctx.items)
    campo = (ctx.crudo("campo") or "").strip()
    if campo:
        def clave(x):
            v = x.get(campo)
            n = _num(v)
            return (0, n, "") if n is not None else (1, 0, str(v if v is not None else ""))
        items.sort(key=clave, reverse=ctx.crudo("sentido") == "desc")
        if ctx.crudo("unicos"):
            vistos, unicos = set(), []
            for x in items:
                k = str(x.get(campo))
                if k not in vistos:
                    vistos.add(k)
                    unicos.append(x)
            items = unicos
    limite = int(ctx.crudo("limite") or 0)
    return [items[:limite] if limite > 0 else items]


@nodo("esperar", "logica", "Esperar", "Hace una pausa antes de seguir (hasta 5 minutos).",
      params=[p("segundos", "Segundos", "numero", 5)], icono="pausa", por_elemento=False)
def esperar(ctx):
    segundos = ctx.numero("segundos", minimo=0, maximo=300)
    fin = time.monotonic() + segundos
    while time.monotonic() < fin:
        ctx.comprobar()
        time.sleep(min(0.5, max(0, fin - time.monotonic())))
    return [ctx.items]


@nodo("responder", "logica", "Responder al webhook", "Lo que le contesta s8s a quien llamó al webhook (si responde «al terminar»).",
      params=[
          p("estado", "Código HTTP", "numero", 200, expr=False),
          p("cuerpo", "Respuesta (JSON)", "json", "{{ json }}"),
      ], icono="responder", por_elemento=False)
def responder(ctx):
    item = ctx.items[0] if ctx.items else {}
    ctx.ej.respuesta_webhook = {"estado": int(ctx.crudo("estado") or 200), "cuerpo": ctx.param("cuerpo", item, 0)}
    return [ctx.items]


@nodo("error", "logica", "Parar con error", "Para el flujo con un mensaje de error.",
      params=[p("mensaje", "Mensaje", "texto", "Algo no cuadra: {{ json }}")], icono="alto", por_elemento=False)
def error(ctx):
    raise ErrorNodo(ctx.texto("mensaje", ctx.items[0] if ctx.items else {}, 0))


@nodo("subflujo", "logica", "Ejecutar otro flujo",
      "Llama a otro de tus flujos (el que empieza por «Al llamarlo desde otro flujo») y sigue con lo que devuelva.",
      params=[
          p("flujo", "Flujo", "flujo", None, expr=False),
          p("modo", "Cómo lo llama", "opciones", "todos", expr=False, opciones=opciones(
              ("todos", "Una vez, con todos los elementos"), ("cada", "Una vez por cada elemento"))),
      ], icono="subflujo", por_elemento=False)
def subflujo(ctx):
    fid = ctx.crudo("flujo")
    if not fid:
        raise ErrorNodo("Elige a qué flujo llama.")
    if ctx.crudo("modo") == "cada":
        salida = []
        for _, item in ctx.cada():
            ctx.comprobar()
            salida.extend(ctx.ej.entorno.subflujo(int(fid), [item], ctx))
        return [salida]
    return [ctx.ej.entorno.subflujo(int(fid), ctx.items or [{}], ctx)]
