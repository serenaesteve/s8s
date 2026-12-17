"""Catálogo de nodos.

Cada nodo se declara una vez aquí, con sus parámetros, y de esa declaración salen las dos cosas: el
formulario del editor (que lo pide a /api/catalogo) y la función que lo ejecuta.

Un parámetro es un diccionario:
    nombre, etiqueta, tipo, defecto, ayuda, opciones [{valor, etiqueta}], visible {param: [valores]},
    campos (para tipo «lista»: cada fila es un diccionario con esos campos), expr (admite {{ … }}).
Tipos: texto · textolargo · numero · logico · opciones · codigo · json · credencial · equipo · lista ·
clave_valor · herramientas.

Las salidas son una lista fija de nombres o, con `salidas_de`, una por cada fila de un parámetro lista
(más `salida_extra` al final: «Otro», «Sin clasificar»…).
"""

FAMILIAS = [
    {"id": "disparador", "nombre": "Disparadores", "descripcion": "Lo que pone en marcha el flujo"},
    {"id": "ia", "nombre": "IA y agentes", "descripcion": "qwen2.5:7b en el propio servidor"},
    {"id": "logica", "nombre": "Lógica y datos", "descripcion": "Decidir, transformar y combinar"},
    {"id": "apps", "nombre": "Tus apps", "descripcion": "SBD, sforms, scloud, correo y HTTP"},
    {"id": "serena", "nombre": "serena", "descripcion": "Tareas en tu ordenador"},
]

NODOS = {}


class ErrorNodo(Exception):
    """Un fallo explicable de un nodo: el mensaje se enseña en su ficha."""


def nodo(tipo, familia, nombre, descripcion, params=(), entradas=1, salidas=("Salida",), salidas_de=None,
         salida_extra=None, disparador=None, icono=None, por_elemento=True):
    """Registra un nodo. `disparador`: manual | webhook | horario | intervalo | sondeo (solo en disparadores).
    `por_elemento`: los {{ }} de los parámetros se resuelven con cada elemento de la entrada."""
    def registrar(funcion):
        NODOS[tipo] = {
            "tipo": tipo, "familia": familia, "nombre": nombre, "descripcion": descripcion,
            "params": list(params), "entradas": 0 if disparador else entradas, "salidas": list(salidas),
            "salidas_de": salidas_de, "salida_extra": salida_extra, "disparador": disparador,
            "icono": icono or tipo, "por_elemento": por_elemento, "ejecutar": funcion,
        }
        return funcion
    return registrar


def p(nombre, etiqueta, tipo="texto", defecto=None, ayuda=None, **extra):
    d = {"nombre": nombre, "etiqueta": etiqueta, "tipo": tipo, "defecto": defecto}
    if ayuda:
        d["ayuda"] = ayuda
    d.update(extra)
    d.setdefault("expr", tipo in ("texto", "textolargo", "numero", "json", "clave_valor", "lista"))
    return d


def opciones(*pares):
    return [{"valor": v, "etiqueta": e} for v, e in pares]


def numero_salidas(definicion, params):
    if definicion["salidas_de"]:
        n = len(params.get(definicion["salidas_de"]) or [])
        return n + (1 if definicion["salida_extra"] else 0)
    return len(definicion["salidas"])


def catalogo():
    return {"familias": FAMILIAS, "nodos": [
        {k: v for k, v in d.items() if k != "ejecutar"} for d in NODOS.values()]}


# Al importarlos se registran
from . import disparadores, logica, ia, apps, serena  # noqa: E402,F401
