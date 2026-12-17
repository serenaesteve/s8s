"""Disparadores: lo que pone en marcha un flujo."""

import json

from ..expresiones import ahora

from . import ErrorNodo, nodo, opciones, p

DIAS = opciones(("1", "lun"), ("2", "mar"), ("3", "mié"), ("4", "jue"), ("5", "vie"), ("6", "sáb"), ("0", "dom"))


def _datos_prueba(ctx):
    crudo = ctx.crudo("prueba") or ""
    if not str(crudo).strip():
        return [{}]
    try:
        v = json.loads(crudo) if isinstance(crudo, str) else crudo
    except ValueError:
        raise ErrorNodo("Los datos de prueba no son un JSON válido.") from None
    return v if isinstance(v, list) else [v]


@nodo("manual", "disparador", "Al pulsar Ejecutar", "Arranca el flujo cuando pulsas «Ejecutar» en el editor.",
      params=[p("prueba", "Datos con los que arranca", "json", "", expr=False,
                ayuda="Opcional. Un objeto JSON o una lista de objetos: serán los elementos de salida.")],
      disparador="manual", icono="mano")
def manual(ctx):
    return [ctx.items or _datos_prueba(ctx)]


@nodo("webhook", "disparador", "Webhook", "Arranca cuando otra web o programa llama a su dirección.",
      params=[
          p("metodo", "Método", "opciones", "POST", opciones=opciones(("POST", "POST"), ("GET", "GET"), ("PUT", "PUT"), ("cualquiera", "Cualquiera")), expr=False),
          p("ruta", "Ruta", "texto", "entrada", expr=False, ayuda="La última parte de la dirección. Solo letras, números, - y _."),
          p("responder", "Cuándo responde", "opciones", "al_momento", expr=False, opciones=opciones(
              ("al_momento", "Al momento (202, sin esperar)"), ("al_terminar", "Al terminar, con lo que salga del último nodo"))),
          p("clave", "Clave (opcional)", "texto", "", expr=False,
            ayuda="Si la pones, quien llame tiene que mandar la cabecera X-Clave con este valor."),
          p("prueba", "Datos de prueba", "json", "", expr=False,
            ayuda="Lo que sale al pulsar «Ejecutar» en el editor, como si hubiera llegado una llamada."),
      ], disparador="webhook", icono="gancho")
def webhook(ctx):
    if ctx.items:
        return [ctx.items]
    return [[{"cuerpo": x, "consulta": {}, "metodo": "PRUEBA"} for x in _datos_prueba(ctx)]]


@nodo("horario", "disparador", "A una hora", "Arranca solo, a la hora y los días que digas.",
      params=[
          p("frecuencia", "Cuándo", "opciones", "cada_dia", expr=False, opciones=opciones(
              ("cada_hora", "Cada hora"), ("cada_dia", "Cada día"), ("dias", "Algunos días de la semana"),
              ("cron", "Expresión cron"))),
          p("minuto", "En el minuto", "numero", 0, expr=False, visible={"frecuencia": ["cada_hora"]}),
          p("hora", "A las", "texto", "09:00", expr=False, ayuda="HH:MM, hora de Madrid.", visible={"frecuencia": ["cada_dia", "dias"]}),
          p("dias", "Días", "multiple", ["1", "2", "3", "4", "5"], expr=False, opciones=DIAS, visible={"frecuencia": ["dias"]}),
          p("cron", "Expresión cron", "texto", "0 9 * * 1-5", expr=False, visible={"frecuencia": ["cron"]},
            ayuda="minuto hora día mes día-semana. Ej.: «*/15 8-20 * * *» cada 15 min de 8 a 20 h."),
      ], disparador="horario", icono="reloj")
def horario(ctx):
    return [ctx.items or [{"momento": ahora()}]]


@nodo("intervalo", "disparador", "Cada cierto tiempo", "Arranca solo cada X minutos.",
      params=[p("minutos", "Cada (minutos)", "numero", 15, expr=False, ayuda="Como poco, 1 minuto.")],
      disparador="intervalo", icono="vuelta")
def intervalo(ctx):
    return [ctx.items or [{"momento": ahora()}]]


@nodo("sforms_respuesta", "disparador", "Nueva respuesta en sforms",
      "Arranca con cada respuesta nueva de un formulario de sforms (mira cada minuto).",
      params=[
          p("credencial", "Cuenta de soffice", "credencial", None, tipos=["soffice"], expr=False),
          p("formulario", "Formulario", "numero", None, expr=False, ayuda="El número del formulario: está en su dirección, /#/f/123."),
      ], disparador="sondeo", icono="formulario")
def sforms_respuesta(ctx):
    if ctx.items:
        return [ctx.items]
    from .apps import sforms_respuestas
    respuestas = sforms_respuestas(ctx, ctx.crudo("credencial"), int(ctx.crudo("formulario") or 0))
    return [respuestas[-1:] or [{}]]


@nodo("serena_carpeta", "disparador", "Archivo nuevo en tu ordenador",
      "serena mira una carpeta de tu ordenador cada minuto y arranca con cada archivo nuevo.",
      params=[
          p("equipo", "Ordenador", "equipo", None, expr=False),
          p("carpeta", "Carpeta", "texto", "~/Descargas", expr=False),
          p("patron", "Solo los que encajen con", "texto", "*", expr=False, ayuda="Ej.: *.pdf"),
      ], disparador="sondeo", icono="carpeta")
def serena_carpeta(ctx):
    if ctx.items:
        return [ctx.items]
    r = ctx.serena(ctx.equipo(), "archivos.buscar",
                   {"carpeta": ctx.crudo("carpeta"), "patron": ctx.crudo("patron") or "*", "limite": 1, "recursivo": False})
    return [(r.get("archivos") or [])[:1] or [{}]]


@nodo("chat_mensaje", "disparador", "Chat", "Arranca con cada mensaje que le escribes en su chat (en el editor o en el móvil).",
      params=[
          p("bienvenida", "Saludo", "textolargo", "¡Hola! Soy serena. ¿Qué hago por ti?", expr=False,
            ayuda="Lo primero que ves al abrir una conversación nueva."),
          p("recordar", "Mensajes que recuerda", "numero", 10, expr=False,
            ayuda="Los últimos mensajes de la conversación que llegan en «historial» (0 para ninguno)."),
          p("prueba", "Mensaje de prueba", "texto", "¿Qué puedes hacer?", expr=False,
            ayuda="Lo que sale al pulsar «Ejecutar», como si lo hubieras escrito en el chat."),
      ], disparador="chat", icono="chat")
def chat_mensaje(ctx):
    if ctx.items:
        return [ctx.items]
    return [[{"mensaje": ctx.crudo("prueba") or "Hola", "sesion": "prueba", "historial": []}]]


@nodo("llamada", "disparador", "Al llamarlo desde otro flujo",
      "Arranca cuando otro flujo lo llama con «Ejecutar otro flujo». Lo que salga del final vuelve a ese flujo.",
      params=[p("prueba", "Datos de prueba", "json", "", expr=False,
                ayuda="Lo que sale al pulsar «Ejecutar», como si lo hubiera llamado otro flujo.")],
      disparador="llamada", icono="subflujo")
def llamada(ctx):
    return [ctx.items or _datos_prueba(ctx)]


@nodo("fallo", "disparador", "Cuando falla un flujo",
      "Arranca cuando falla un flujo activo que te tenga como «flujo de errores» (en sus ajustes).",
      params=[p("prueba", "Datos de prueba", "json",
                '{"flujo": {"id": 1, "nombre": "Mi flujo"}, "nodo": "Petición HTTP", "error": "La web no responde", "modo": "horario"}',
                expr=False, ayuda="Lo que sale al pulsar «Ejecutar», como si hubiera fallado otro flujo.")],
      disparador="fallo", icono="alerta")
def fallo(ctx):
    return [ctx.items or _datos_prueba(ctx)]
