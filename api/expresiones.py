"""Expresiones {{ … }} y nodo «Código»: un subconjunto de Python que se interpreta aquí, nodo a nodo.

No se usa eval ni exec: el código lo escribe cualquiera con cuenta y se ejecuta en el servidor. Este
intérprete recorre el árbol de Python (ast) y solo sabe hacer lo que está en las listas blancas:

- valores, operaciones, comparaciones, listas, diccionarios, comprensiones, f-strings y lambdas;
- if, for, while, def, return, try/except, break y continue;
- las funciones de FUNCIONES y los métodos de str, list y dict de METODOS (nunca format ni nada con «_»);
- `x.campo` en un diccionario lee su clave (como en n8n).

Y con límites: pasos, tiempo, tamaño de textos y listas, potencias y profundidad.
"""

import ast
import json
import math
import re
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

ZONA = ZoneInfo("Europe/Madrid")
MAX_TAM = 1_000_000          # caracteres de un texto o elementos de una lista
MAX_RANGO = 100_000
MAX_PROFUNDIDAD = 60
PLANTILLA = re.compile(r"\{\{(.+?)\}\}", re.S)


class ErrorExpresion(Exception):
    """Un fallo del código de la persona: se le enseña tal cual."""


class Limite(Exception):
    """Pasos, tiempo o tamaño superados. No se puede capturar con try/except desde el código."""


class _Retorno(Exception):
    def __init__(self, valor):
        self.valor = valor


class _Romper(Exception):
    pass


class _Seguir(Exception):
    pass


# ── lo que se puede llamar ─────────────────────────────────────────────

def _rango(*a):
    r = range(*a)
    if len(r) > MAX_RANGO:
        raise Limite(f"range() de más de {MAX_RANGO} elementos")
    return r


def _numero(x, defecto=None):
    """Número desde texto en español o inglés: «1.234,5», «1234.5», «12 €»."""
    if isinstance(x, bool):
        return int(x)
    if isinstance(x, (int, float)):
        return x
    t = re.sub(r"[^\d,.\-]", "", str(x or ""))
    if "," in t and "." in t:
        t = t.replace(".", "").replace(",", ".") if t.rfind(",") > t.rfind(".") else t.replace(",", "")
    elif "," in t:
        t = t.replace(",", ".")
    try:
        f = float(t)
    except ValueError:
        return defecto
    return int(f) if f.is_integer() and "." not in t else f


def ahora():
    return datetime.now(ZONA).isoformat(timespec="seconds")


def hoy():
    return datetime.now(ZONA).date().isoformat()


def _fecha(texto=None, dias=0, horas=0, minutos=0, formato=None):
    """fecha("2026-12-16", dias=3, formato="%d/%m/%Y"): suma y da formato a una fecha ISO."""
    base = datetime.now(ZONA) if texto in (None, "") else datetime.fromisoformat(str(texto).replace("Z", "+00:00"))
    d = base + timedelta(days=dias, hours=horas, minutes=minutos)
    if formato:
        if len(str(formato)) > 100:
            raise ErrorExpresion("formato de fecha demasiado largo")
        return d.strftime(str(formato))
    return d.isoformat(timespec="seconds") if isinstance(d, datetime) else d.isoformat()


def _json_leer(texto):
    try:
        return json.loads(texto)
    except (TypeError, ValueError) as e:
        raise ErrorExpresion(f"json_leer: no es un JSON válido ({e})") from None


def _json_texto(valor, sangria=None):
    return json.dumps(valor, ensure_ascii=False, indent=sangria, default=str)


EXCEPCIONES = {"Exception": Exception, "ValueError": ValueError, "KeyError": KeyError, "IndexError": IndexError,
               "TypeError": TypeError, "ZeroDivisionError": ZeroDivisionError}

FUNCIONES = {
    "len": len, "str": str, "int": int, "float": float, "bool": bool, "round": round, "abs": abs,
    "min": min, "max": max, "sum": sum, "sorted": sorted, "any": any, "all": all,
    "list": list, "dict": dict, "set": set, "tuple": tuple, "range": _rango, "enumerate": enumerate, "zip": zip,
    "reversed": lambda x: list(reversed(x)), "isinstance": None,  # isinstance se resuelve aparte (tipos de la lista)
    "ahora": ahora, "hoy": hoy, "fecha": _fecha, "numero": _numero,
    "json_leer": _json_leer, "json_texto": _json_texto,
    "raiz": math.sqrt, "techo": math.ceil, "suelo": math.floor,
    **EXCEPCIONES,
}
TIPOS = {"str": str, "int": int, "float": float, "bool": bool, "list": list, "dict": dict, "tuple": tuple}
CONSTANTES = {"True": True, "False": False, "None": None, "verdadero": True, "falso": False, "nulo": None}

METODOS = {
    str: {"lower", "upper", "strip", "lstrip", "rstrip", "split", "rsplit", "splitlines", "replace", "startswith",
          "endswith", "title", "capitalize", "join", "find", "rfind", "count", "isdigit", "isalpha", "isalnum",
          "isspace", "zfill", "center", "ljust", "rjust", "partition", "rpartition", "casefold", "index"},
    list: {"index", "count", "append", "extend", "pop", "insert", "remove", "sort", "reverse", "copy", "clear"},
    dict: {"get", "keys", "values", "items", "update", "pop", "setdefault", "copy", "clear"},
}
ANCHO = {"zfill", "center", "ljust", "rjust"}


class _Ambito:
    __slots__ = ("vars", "padre")

    def __init__(self, padre=None, valores=None):
        self.vars = dict(valores or {})
        self.padre = padre

    def buscar(self, nombre):
        a = self
        while a is not None:
            if nombre in a.vars:
                return True, a.vars[nombre]
            a = a.padre
        return False, None


class _Funcion:
    """Una función escrita por la persona (def o lambda). Python la puede llamar (sorted key=…)."""

    def __init__(self, interprete, args, cuerpo, ambito, nombre, es_lambda):
        self.i, self.args, self.cuerpo, self.ambito, self.nombre, self.es_lambda = interprete, args, cuerpo, ambito, nombre, es_lambda
        nombres = [a.arg for a in args.args]
        defectos = [interprete.valor(d, ambito) for d in args.defaults]
        self.nombres = nombres
        self.defectos = dict(zip(nombres[len(nombres) - len(defectos):], defectos))

    def __call__(self, *pos, **clave):
        i = self.i
        if i.profundidad >= MAX_PROFUNDIDAD:
            raise Limite("demasiadas llamadas anidadas (¿una función que se llama a sí misma sin parar?)")
        if len(pos) > len(self.nombres):
            raise ErrorExpresion(f"{self.nombre}() recibe {len(self.nombres)} argumentos y le llegan {len(pos)}")
        valores = dict(zip(self.nombres, pos))
        for k, v in clave.items():
            if k not in self.nombres:
                raise ErrorExpresion(f"{self.nombre}() no tiene el argumento «{k}»")
            valores[k] = v
        for k in self.nombres:
            if k not in valores:
                if k not in self.defectos:
                    raise ErrorExpresion(f"a {self.nombre}() le falta el argumento «{k}»")
                valores[k] = self.defectos[k]
        local = _Ambito(self.ambito, valores)
        i.profundidad += 1
        try:
            if self.es_lambda:
                return i.valor(self.cuerpo, local)
            try:
                i.bloque(self.cuerpo, local)
            except _Retorno as r:
                return r.valor
            return None
        finally:
            i.profundidad -= 1


class Interprete:
    def __init__(self, globales=None, max_pasos=200_000, max_segundos=10.0):
        self.globales = dict(globales or {})
        self.max_pasos = max_pasos
        self.limite_tiempo = time.monotonic() + max_segundos
        self.pasos = 0
        self.profundidad = 0
        self.registro = []

        def imprimir(*partes):
            if len(self.registro) < 200:
                self.registro.append(" ".join(p if isinstance(p, str) else _json_texto(p) for p in partes)[:2000])
        self.globales.setdefault("print", imprimir)

    # ── control de límites ──
    def paso(self):
        self.pasos += 1
        if self.pasos > self.max_pasos:
            raise Limite(f"el código ha dado más de {self.max_pasos:,} pasos".replace(",", "."))
        if self.pasos % 2000 == 0 and time.monotonic() > self.limite_tiempo:
            raise Limite("el código tarda demasiado")

    @staticmethod
    def tam(v):
        if isinstance(v, (str, list, tuple, dict, set)) and len(v) > MAX_TAM:
            raise Limite(f"un valor ha pasado de {MAX_TAM:,} elementos".replace(",", "."))
        return v

    # ── puntos de entrada ──
    def expresion(self, texto):
        try:
            arbol = ast.parse(texto.strip(), mode="eval")
        except SyntaxError as e:
            raise ErrorExpresion(f"la expresión «{texto.strip()[:80]}» no se entiende ({e.msg})") from None
        return self._proteger(lambda: self.valor(arbol.body, _Ambito()))

    def programa(self, texto):
        """Ejecuta un bloque de código. Lo que devuelva `return` es el resultado."""
        try:
            arbol = ast.parse(texto)
        except SyntaxError as e:
            raise ErrorExpresion(f"línea {e.lineno}: {e.msg}") from None

        def correr():
            try:
                self.bloque(arbol.body, _Ambito())
            except _Retorno as r:
                return r.valor
            except (_Romper, _Seguir):
                raise ErrorExpresion("break o continue fuera de un bucle") from None
            return None
        return self._proteger(correr)

    def _proteger(self, trabajo):
        try:
            return trabajo()
        except (ErrorExpresion, Limite):
            raise
        except RecursionError:
            raise Limite("el código se anida demasiado") from None
        except MemoryError:
            raise Limite("el código usa demasiada memoria") from None
        except Exception as e:  # noqa: BLE001 — errores de Python normales (KeyError, TypeError…) del código de la persona
            raise ErrorExpresion(_explicar(e)) from None

    # ── sentencias ──
    def bloque(self, sentencias, amb):
        for s in sentencias:
            self.sentencia(s, amb)

    def sentencia(self, s, amb):
        self.paso()
        t = type(s)
        if t is ast.Expr:
            self.valor(s.value, amb)
        elif t is ast.Assign:
            v = self.valor(s.value, amb)
            for destino in s.targets:
                self.asignar(destino, v, amb)
        elif t is ast.AugAssign:
            actual = self.valor(_como_carga(s.target), amb)
            self.asignar(s.target, self.operar(s.op, actual, self.valor(s.value, amb)), amb)
        elif t is ast.AnnAssign:
            if s.value is not None:
                self.asignar(s.target, self.valor(s.value, amb), amb)
        elif t is ast.If:
            self.bloque(s.body if self.valor(s.test, amb) else s.orelse, amb)
        elif t is ast.For:
            roto = False
            for elemento in self.valor(s.iter, amb):
                self.paso()
                self.asignar(s.target, elemento, amb)
                try:
                    self.bloque(s.body, amb)
                except _Romper:
                    roto = True
                    break
                except _Seguir:
                    continue
            if not roto:
                self.bloque(s.orelse, amb)
        elif t is ast.While:
            roto = False
            while self.valor(s.test, amb):
                self.paso()
                try:
                    self.bloque(s.body, amb)
                except _Romper:
                    roto = True
                    break
                except _Seguir:
                    continue
            if not roto:
                self.bloque(s.orelse, amb)
        elif t is ast.Break:
            raise _Romper()
        elif t is ast.Continue:
            raise _Seguir()
        elif t is ast.Return:
            raise _Retorno(None if s.value is None else self.valor(s.value, amb))
        elif t is ast.Pass:
            pass
        elif t is ast.FunctionDef:
            if s.decorator_list:
                raise ErrorExpresion("los decoradores no están permitidos")
            _args_simples(s.args)
            amb.vars[_nombre_valido(s.name)] = _Funcion(self, s.args, s.body, amb, s.name, False)
        elif t is ast.Delete:
            for d in s.targets:
                if type(d) is ast.Subscript:
                    del self.valor(d.value, amb)[self.valor(d.slice, amb)]
                elif type(d) is ast.Name:
                    amb.vars.pop(d.id, None)
                else:
                    raise ErrorExpresion("del solo vale para variables y elementos (del d['clave'])")
        elif t is ast.Try:
            self.intentar(s, amb)
        elif t is ast.Raise:
            if s.exc is None:
                raise ErrorExpresion("raise sin nada que lanzar")
            e = self.valor(s.exc, amb)
            if isinstance(e, type) and e in EXCEPCIONES.values():
                e = e()
            if not isinstance(e, Exception) or type(e) not in EXCEPCIONES.values():
                raise ErrorExpresion("solo se puede lanzar Exception, ValueError, KeyError, IndexError, TypeError o ZeroDivisionError")
            raise e
        else:
            raise ErrorExpresion(f"«{type(s).__name__}» no está permitido en el código")

    def intentar(self, s, amb):
        try:
            self.bloque(s.body, amb)
        except (Limite, _Retorno, _Romper, _Seguir):
            raise
        except ErrorExpresion as e:
            if not self._capturar(s, e, amb):
                raise
        except Exception as e:  # noqa: BLE001
            if not self._capturar(s, e, amb):
                raise
        else:
            self.bloque(s.orelse, amb)
        finally:
            self.bloque(s.finalbody, amb)

    def _capturar(self, s, e, amb):
        for h in s.handlers:
            if h.type is not None:
                tipos = h.type.elts if type(h.type) is ast.Tuple else [h.type]
                clases = []
                for nodo in tipos:
                    if type(nodo) is not ast.Name or nodo.id not in EXCEPCIONES:
                        raise ErrorExpresion("except solo admite Exception, ValueError, KeyError, IndexError, TypeError o ZeroDivisionError")
                    clases.append(EXCEPCIONES[nodo.id])
                if isinstance(e, ErrorExpresion):
                    if Exception not in clases:
                        continue
                elif not isinstance(e, tuple(clases)):
                    continue
            if h.name:
                amb.vars[h.name] = str(e) if isinstance(e, ErrorExpresion) else _explicar(e)
            self.bloque(h.body, amb)
            return True
        return False

    def asignar(self, destino, v, amb):
        t = type(destino)
        if t is ast.Name:
            amb.vars[_nombre_valido(destino.id)] = v
        elif t in (ast.Tuple, ast.List):
            valores = list(v)
            if len(valores) != len(destino.elts):
                raise ErrorExpresion(f"se esperaban {len(destino.elts)} valores y hay {len(valores)}")
            for d, x in zip(destino.elts, valores):
                self.asignar(d, x, amb)
        elif t is ast.Subscript:
            obj = self.valor(destino.value, amb)
            if not isinstance(obj, (list, dict)):
                raise ErrorExpresion("solo se pueden cambiar elementos de listas y diccionarios")
            obj[self.valor(destino.slice, amb)] = v
            self.tam(obj)
        elif t is ast.Attribute:
            obj = self.valor(destino.value, amb)
            if not isinstance(obj, dict):
                raise ErrorExpresion("x.campo = … solo vale en diccionarios")
            obj[_nombre_valido(destino.attr)] = v
        else:
            raise ErrorExpresion("no se puede asignar a eso")

    # ── expresiones ──
    def valor(self, n, amb):
        self.paso()
        t = type(n)
        if t is ast.Constant:
            if isinstance(n.value, bytes):
                raise ErrorExpresion("los bytes no están permitidos")
            return n.value
        if t is ast.Name:
            return self.nombre(n.id, amb)
        if t is ast.BinOp:
            return self.operar(n.op, self.valor(n.left, amb), self.valor(n.right, amb))
        if t is ast.UnaryOp:
            v = self.valor(n.operand, amb)
            op = type(n.op)
            if op is ast.Not:
                return not v
            if op is ast.USub:
                return -v
            if op is ast.UAdd:
                return +v
            if op is ast.Invert:
                return ~v
        if t is ast.BoolOp:
            if type(n.op) is ast.And:
                v = True
                for x in n.values:
                    v = self.valor(x, amb)
                    if not v:
                        return v
                return v
            v = False
            for x in n.values:
                v = self.valor(x, amb)
                if v:
                    return v
            return v
        if t is ast.Compare:
            izq = self.valor(n.left, amb)
            for op, der_n in zip(n.ops, n.comparators):
                der = self.valor(der_n, amb)
                if not _comparar(op, izq, der):
                    return False
                izq = der
            return True
        if t is ast.IfExp:
            return self.valor(n.body if self.valor(n.test, amb) else n.orelse, amb)
        if t is ast.Call:
            return self.llamar(n, amb)
        if t is ast.Attribute:
            return self.atributo(self.valor(n.value, amb), n.attr)
        if t is ast.Subscript:
            obj = self.valor(n.value, amb)
            clave = self.valor(n.slice, amb)
            if isinstance(obj, dict):
                return obj.get(clave) if not isinstance(clave, slice) else None
            return obj[clave]
        if t is ast.Slice:
            return slice(*(None if x is None else self.valor(x, amb) for x in (n.lower, n.upper, n.step)))
        if t in (ast.List, ast.Tuple, ast.Set):
            elems = []
            for e in n.elts:
                if type(e) is ast.Starred:
                    elems.extend(self.valor(e.value, amb))
                else:
                    elems.append(self.valor(e, amb))
            self.tam(elems)
            return elems if t is ast.List else tuple(elems) if t is ast.Tuple else set(elems)
        if t is ast.Dict:
            d = {}
            for k, v in zip(n.keys, n.values):
                if k is None:
                    d.update(self.valor(v, amb))
                else:
                    d[self.valor(k, amb)] = self.valor(v, amb)
            return d
        if t in (ast.ListComp, ast.SetComp, ast.GeneratorExp):
            salida = []
            self.comprension(n.generators, 0, _Ambito(amb), lambda a: salida.append(self.valor(n.elt, a)) or self.tam(salida))
            return set(salida) if t is ast.SetComp else salida
        if t is ast.DictComp:
            salida = {}
            self.comprension(n.generators, 0, _Ambito(amb), lambda a: salida.__setitem__(self.valor(n.key, a), self.valor(n.value, a)))
            return salida
        if t is ast.Lambda:
            _args_simples(n.args)
            return _Funcion(self, n.args, n.body, amb, "lambda", True)
        if t is ast.JoinedStr:
            partes = []
            for p in n.values:
                if type(p) is ast.Constant:
                    partes.append(p.value)
                else:
                    v = self.valor(p.value, amb)
                    if p.conversion == ord("r"):
                        v = repr(v)
                    elif p.conversion == ord("s"):
                        v = str(v)
                    espec = self.valor(p.format_spec, amb) if p.format_spec else ""
                    if any(int(x) > 1000 for x in re.findall(r"\d+", espec)):
                        raise Limite("formato demasiado ancho en un f-string")
                    partes.append(format(v, espec))
            return self.tam("".join(partes))
        if t is ast.NamedExpr:
            v = self.valor(n.value, amb)
            amb.vars[_nombre_valido(n.target.id)] = v
            return v
        raise ErrorExpresion(f"«{t.__name__}» no está permitido")

    def comprension(self, generadores, i, amb, hacer):
        if i == len(generadores):
            hacer(amb)
            return
        g = generadores[i]
        for elemento in self.valor(g.iter, amb):
            self.paso()
            self.asignar(g.target, elemento, amb)
            if all(self.valor(c, amb) for c in g.ifs):
                self.comprension(generadores, i + 1, amb, hacer)

    def nombre(self, nombre, amb):
        hay, v = amb.buscar(nombre)
        if hay:
            return v
        if nombre in self.globales:
            return self.globales[nombre]
        if nombre in CONSTANTES:
            return CONSTANTES[nombre]
        if nombre in FUNCIONES and nombre != "isinstance":
            return FUNCIONES[nombre]
        if nombre == "isinstance":
            return _isinstance
        raise ErrorExpresion(f"«{nombre}» no existe")

    def atributo(self, obj, nombre):
        if nombre.startswith("_"):
            raise ErrorExpresion(f"«{nombre}» no está permitido")
        if isinstance(obj, dict):
            if nombre in obj:
                return obj[nombre]
            if nombre in METODOS[dict]:
                return getattr(obj, nombre)
            return None
        for tipo, metodos in METODOS.items():
            if isinstance(obj, tipo) and nombre in metodos:
                metodo = getattr(obj, nombre)
                return _Ancho(metodo) if nombre in ANCHO else metodo
        if obj is None:
            raise ErrorExpresion(f"no se puede leer «{nombre}» de un valor vacío (None)")
        raise ErrorExpresion(f"«{nombre}» no está disponible en un {_tipo(obj)}")

    def llamar(self, n, amb):
        f = self.valor(n.func, amb)
        pos = []
        for a in n.args:
            if type(a) is ast.Starred:
                pos.extend(self.valor(a.value, amb))
            else:
                pos.append(self.valor(a, amb))
        clave = {}
        for k in n.keywords:
            if k.arg is None:
                clave.update(self.valor(k.value, amb))
            else:
                clave[k.arg] = self.valor(k.value, amb)
        if not (_llamable(f) or any(f is g for g in self.globales.values() if callable(g))):
            raise ErrorExpresion("eso no se puede llamar como una función")
        return self.tam(f(*pos, **clave))

    def operar(self, op, a, b):
        t = type(op)
        if t is ast.Add:
            return self.tam(a + b)
        if t is ast.Sub:
            return a - b
        if t is ast.Mult:
            for x, y in ((a, b), (b, a)):
                if isinstance(x, (str, list, tuple)) and isinstance(y, int) and len(x) * y > MAX_TAM:
                    raise Limite("ese texto o lista sería demasiado grande")
            return a * b
        if t is ast.Div:
            return a / b
        if t is ast.FloorDiv:
            return a // b
        if t is ast.Mod:
            if isinstance(a, str):
                raise ErrorExpresion("el formato con % no está permitido: usa f-strings")
            return a % b
        if t is ast.Pow:
            if isinstance(a, int) and isinstance(b, int) and abs(b) > 64 and abs(a) > 1:
                if abs(b) > 10_000 or abs(a).bit_length() * abs(b) > 100_000:
                    raise Limite("potencia demasiado grande")
            return a ** b
        if t is ast.LShift:
            if b > 10_000:
                raise Limite("desplazamiento demasiado grande")
            return a << b
        if t is ast.RShift:
            return a >> b
        if t is ast.BitAnd:
            return a & b
        if t is ast.BitOr:
            return a | b
        if t is ast.BitXor:
            return a ^ b
        raise ErrorExpresion("esa operación no está permitida")


class _Ancho:
    """zfill, center, ljust y rjust con el ancho recortado."""

    def __init__(self, metodo):
        self.metodo = metodo

    def __call__(self, ancho, *resto):
        return self.metodo(min(int(ancho), MAX_TAM), *resto)


def _llamable(f):
    if isinstance(f, (_Funcion, _Ancho)):
        return True
    if f in FUNCIONES.values() or f is _isinstance:
        return True
    if callable(f) and getattr(f, "__self__", None) is not None and type(f.__self__) in METODOS:
        return f.__name__ in METODOS[type(f.__self__)]
    return False


def _isinstance(valor, tipos):
    tipos = tipos if isinstance(tipos, tuple) else (tipos,)
    if not all(t in TIPOS.values() for t in tipos):
        raise ErrorExpresion("isinstance solo admite str, int, float, bool, list, dict o tuple")
    return isinstance(valor, tipos)


def _comparar(op, a, b):
    t = type(op)
    if t is ast.Eq:
        return a == b
    if t is ast.NotEq:
        return a != b
    if t is ast.Lt:
        return a < b
    if t is ast.LtE:
        return a <= b
    if t is ast.Gt:
        return a > b
    if t is ast.GtE:
        return a >= b
    if t is ast.In:
        return a in b
    if t is ast.NotIn:
        return a not in b
    if t is ast.Is:
        return a is b
    if t is ast.IsNot:
        return a is not b
    raise ErrorExpresion("comparación no permitida")


def _como_carga(n):
    """`x += 1` lee x: el mismo nodo pero en modo lectura."""
    return n


def _args_simples(args):
    if args.vararg or args.kwarg or args.kwonlyargs or args.posonlyargs:
        raise ErrorExpresion("las funciones solo admiten argumentos normales (sin *args ni **kwargs)")


def _nombre_valido(nombre):
    if nombre.startswith("_"):
        raise ErrorExpresion(f"los nombres no pueden empezar por «_» ({nombre})")
    return nombre


def _tipo(v):
    return {str: "texto", int: "número", float: "número", bool: "lógico", list: "lista", dict: "diccionario",
            tuple: "tupla", type(None): "vacío"}.get(type(v), type(v).__name__)


def _explicar(e):
    if isinstance(e, KeyError):
        return f"no existe la clave {e}"
    if isinstance(e, IndexError):
        return "ese índice se sale de la lista"
    if isinstance(e, ZeroDivisionError):
        return "división entre cero"
    if isinstance(e, TypeError):
        return f"tipos que no casan: {e}"
    if isinstance(e, ValueError):
        return f"valor no válido: {e}"
    return f"{type(e).__name__}: {e}"


# ── plantillas de los parámetros ───────────────────────────────────────

def tiene_expresion(texto):
    return isinstance(texto, str) and "{{" in texto


def resolver(valor, contexto):
    """Sustituye los {{ … }} de un parámetro (también dentro de listas y diccionarios).

    Si el parámetro es solo una expresión, devuelve su valor tal cual (número, lista…); si hay texto
    alrededor, lo junta todo en un texto (las listas y diccionarios, como JSON)."""
    if isinstance(valor, list):
        return [resolver(v, contexto) for v in valor]
    if isinstance(valor, dict):
        return {k: resolver(v, contexto) for k, v in valor.items()}
    if not tiene_expresion(valor):
        return valor
    solo = PLANTILLA.fullmatch(valor.strip())
    if solo:
        return Interprete(contexto, max_pasos=50_000, max_segundos=3).expresion(solo.group(1))

    def sustituir(m):
        v = Interprete(contexto, max_pasos=50_000, max_segundos=3).expresion(m.group(1))
        if v is None:
            return ""
        if isinstance(v, (dict, list)):
            return _json_texto(v)
        if isinstance(v, bool):
            return "true" if v else "false"
        return str(v)
    return PLANTILLA.sub(sustituir, valor)


def ejecutar_codigo(codigo, globales, max_pasos=1_000_000, max_segundos=20.0):
    """Devuelve (resultado, lo impreso con print)."""
    i = Interprete(globales, max_pasos=max_pasos, max_segundos=max_segundos)
    return i.programa(codigo), i.registro
