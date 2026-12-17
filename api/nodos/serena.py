"""serena: tareas en tu ordenador. El nodo manda la tarea al equipo emparejado y espera su resultado.

Quien decide si se hace es serena, en el ordenador: lee y consulta sola, y lo que cambia algo
(escribir, mover, borrar, comandos, abrir programas) te lo pregunta con un aviso, salvo lo que hayas
marcado allí como de confianza. El servidor no puede saltarse esa pregunta.
"""

from . import nodo, opciones, p

ACCIONES = opciones(
    ("archivos.listar", "Listar una carpeta"), ("archivos.buscar", "Buscar archivos"), ("archivos.leer", "Leer un archivo"),
    ("archivos.escribir", "Escribir un archivo"), ("archivos.carpeta", "Crear una carpeta"), ("archivos.mover", "Mover o renombrar"),
    ("archivos.copiar", "Copiar"), ("archivos.borrar", "Mandar a la papelera"), ("archivos.comprimir", "Comprimir en .zip"),
    ("comando", "Ejecutar un comando"), ("escritorio.abrir", "Abrir web, archivo o programa"), ("escritorio.aviso", "Mostrar un aviso"),
    ("portapapeles.leer", "Leer el portapapeles"), ("portapapeles.escribir", "Copiar al portapapeles"),
    ("pantalla.captura", "Captura de pantalla"), ("sistema.info", "Estado del equipo"), ("sistema.procesos", "Procesos que más gastan"))


def _v(*acciones):
    return {"accion": list(acciones)}


# Qué parámetros lleva cada acción (los mismos nombres que entiende serena)
ARGUMENTOS = {
    "archivos.listar": ["ruta", "ocultos"], "archivos.buscar": ["carpeta", "patron", "contiene", "recursivo", "limite"],
    "archivos.leer": ["ruta"], "archivos.escribir": ["ruta", "contenido", "modo"], "archivos.carpeta": ["ruta"],
    "archivos.mover": ["de", "a"], "archivos.copiar": ["de", "a"], "archivos.borrar": ["ruta"],
    "archivos.comprimir": ["rutas", "destino"], "comando": ["orden", "carpeta", "tiempo"],
    "escritorio.abrir": ["objetivo"], "escritorio.aviso": ["titulo", "texto"], "portapapeles.leer": [],
    "portapapeles.escribir": ["texto"], "pantalla.captura": [], "sistema.info": [], "sistema.procesos": ["orden_por", "limite"],
}


@nodo("serena", "serena", "serena", "Hace una tarea en tu ordenador: archivos, comandos, escritorio o sistema.",
      params=[
          p("equipo", "Ordenador", "equipo", None, expr=False),
          p("accion", "Qué hace", "opciones", "archivos.listar", expr=False, opciones=ACCIONES),
          p("ruta", "Ruta", "texto", "~/Descargas", visible=_v("archivos.listar", "archivos.leer", "archivos.escribir", "archivos.carpeta", "archivos.borrar")),
          p("ocultos", "Incluir ocultos", "logico", False, expr=False, visible=_v("archivos.listar")),
          p("carpeta", "Carpeta", "texto", "~", visible=_v("archivos.buscar", "comando")),
          p("patron", "Nombre (con *)", "texto", "*.pdf", visible=_v("archivos.buscar")),
          p("contiene", "Que contenga el texto", "texto", "", visible=_v("archivos.buscar"), ayuda="Opcional. Solo en archivos de texto."),
          p("recursivo", "Buscar también en subcarpetas", "logico", True, expr=False, visible=_v("archivos.buscar")),
          p("limite", "Como mucho", "numero", 100, visible=_v("archivos.buscar", "sistema.procesos")),
          p("contenido", "Contenido", "textolargo", "{{ json.texto }}", visible=_v("archivos.escribir")),
          p("modo", "Si ya existe", "opciones", "crear", expr=False, visible=_v("archivos.escribir"), opciones=opciones(
              ("crear", "No tocarlo (error)"), ("sobrescribir", "Sobrescribirlo"), ("anadir", "Añadir al final"))),
          p("de", "Origen", "texto", "", visible=_v("archivos.mover", "archivos.copiar")),
          p("a", "Destino", "texto", "", visible=_v("archivos.mover", "archivos.copiar")),
          p("rutas", "Qué comprimir", "texto", "~/Documentos/informe", visible=_v("archivos.comprimir"), ayuda="Varias rutas, separadas por comas."),
          p("destino", "Archivo .zip", "texto", "~/Escritorio/copia.zip", visible=_v("archivos.comprimir")),
          p("orden", "Comando", "textolargo", "df -h ~", visible=_v("comando")),
          p("tiempo", "Tiempo máximo (s)", "numero", 60, expr=False, visible=_v("comando")),
          p("objetivo", "Qué abrir", "texto", "https://", visible=_v("escritorio.abrir"), ayuda="Una URL, una ruta o el nombre de un programa (firefox, code…)."),
          p("titulo", "Título", "texto", "s8s", visible=_v("escritorio.aviso")),
          p("texto", "Texto", "textolargo", "", visible=_v("escritorio.aviso", "portapapeles.escribir")),
          p("orden_por", "Ordenar por", "opciones", "cpu", expr=False, visible=_v("sistema.procesos"), opciones=opciones(("cpu", "CPU"), ("memoria", "Memoria"))),
          p("campo", "Guardar el resultado en", "texto", "serena", expr=False, ayuda="Vacío: el resultado sustituye al elemento."),
      ], icono="serena")
def serena(ctx):
    accion = ctx.crudo("accion")
    equipo = ctx.equipo()
    campo = (ctx.crudo("campo") or "").strip()
    salida = []
    for i, item in ctx.cada():
        args = {}
        for nombre in ARGUMENTOS.get(accion, []):
            v = ctx.param(nombre, item, i)
            if nombre == "rutas" and isinstance(v, str):
                v = [x.strip() for x in v.split(",") if x.strip()]
            args[nombre] = v
        r = ctx.serena(equipo, accion, args)
        if campo:
            salida.append({**item, campo: r})
        elif accion in ("archivos.listar", "archivos.buscar") and isinstance(r.get("archivos"), list):
            salida.extend(r["archivos"])
        elif accion == "sistema.procesos" and isinstance(r.get("procesos"), list):
            salida.extend(r["procesos"])
        else:
            salida.append(r)
    return [salida]
