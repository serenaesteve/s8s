"""El motor: ejecuta un flujo nodo a nodo y va contando lo que pasa (para animarlo en el editor).

Un flujo es un grafo sin ciclos. Los datos viajan como listas de elementos (diccionarios), como en n8n:
cada nodo recibe los elementos de sus entradas y devuelve una lista por cada salida. Un nodo se ejecuta
cuando han terminado todos los nodos que le llegan desde el disparador; si no le llega ningún elemento
(p. ej. la rama «No» de un «Si» que no se cumple) no se ejecuta, y lo mismo los que cuelgan de él.
"""

import json
import time
from collections import defaultdict, deque

from . import expresiones
from .nodos import NODOS, ErrorNodo, numero_salidas

MAX_NODOS = 80
MAX_ELEMENTOS = 5000
MAX_SEGUNDOS = 15 * 60
MUESTRA = 25                 # elementos que se guardan de cada entrada y salida para enseñarlos
MAX_GUARDADO = 1_500_000     # bytes del JSON de una ejecución
MAX_FIJADOS = 200            # elementos fijados por salida de un nodo
MAX_PROFUNDIDAD = 3          # subflujos dentro de subflujos


class ErrorFlujo(Exception):
    """El flujo no se puede ejecutar tal como está dibujado."""


class Parada(Exception):
    pass


def limpio(v):
    """Lo que sale de un nodo, en JSON de verdad (tuplas → listas, fechas → texto…)."""
    return json.loads(json.dumps(v, ensure_ascii=False, default=str))


def como_elementos(valor):
    if valor is None:
        return []
    if isinstance(valor, dict):
        return [valor]
    if isinstance(valor, (list, tuple)):
        return [x if isinstance(x, dict) else {"valor": x} for x in valor]
    return [{"valor": valor}]


def validar(definicion):
    """Comprueba la forma del flujo y devuelve (nodos por id, conexiones válidas)."""
    nodos = definicion.get("nodos") or []
    if not isinstance(nodos, list) or len(nodos) > MAX_NODOS:
        raise ErrorFlujo(f"Un flujo puede tener como mucho {MAX_NODOS} nodos.")
    por_id, nombres = {}, set()
    for n in nodos:
        if not isinstance(n, dict) or n.get("tipo") not in NODOS:
            raise ErrorFlujo(f"Hay un nodo de un tipo que no existe ({n.get('tipo') if isinstance(n, dict) else n}).")
        nid, nombre = str(n.get("id") or ""), str(n.get("nombre") or "").strip()
        if not nid or nid in por_id:
            raise ErrorFlujo("Hay dos nodos con el mismo identificador.")
        if not nombre or nombre in nombres:
            raise ErrorFlujo(f"Dos nodos se llaman «{nombre}»: cada nodo necesita un nombre distinto.")
        nombres.add(nombre)
        n.setdefault("params", {})
        por_id[nid] = n
    conexiones = []
    for c in definicion.get("conexiones") or []:
        try:
            de, a, salida, entrada = str(c["de"]), str(c["a"]), int(c.get("salida", 0)), int(c.get("entrada", 0))
        except (KeyError, TypeError, ValueError):
            raise ErrorFlujo("Hay un cable mal formado.") from None
        if de in por_id and a in por_id and de != a:
            conexiones.append({"de": de, "salida": salida, "a": a, "entrada": entrada})
    # sin ciclos (Kahn)
    grado = {nid: 0 for nid in por_id}
    hijos = defaultdict(set)
    for c in conexiones:
        if c["a"] not in hijos[c["de"]]:
            hijos[c["de"]].add(c["a"])
            grado[c["a"]] += 1
    cola = deque(n for n, g in grado.items() if g == 0)
    vistos = 0
    while cola:
        n = cola.popleft()
        vistos += 1
        for h in hijos[n]:
            grado[h] -= 1
            if grado[h] == 0:
                cola.append(h)
    if vistos != len(por_id):
        raise ErrorFlujo("El flujo tiene un bucle: un cable vuelve a un nodo anterior. Para repetir algo por cada elemento no hace falta, cada nodo ya recorre todos.")
    return por_id, conexiones


class Contexto:
    """Lo que un nodo tiene a mano mientras se ejecuta."""

    def __init__(self, ejecucion, nodo, entradas):
        self.ej = ejecucion
        self.nodo = nodo
        self.definicion = NODOS[nodo["tipo"]]
        self.entradas = entradas
        self.items = entradas[0] if entradas else []
        self.registro = []

    # ── parámetros ──
    def crudo(self, nombre, defecto=None):
        v = self.nodo["params"].get(nombre)
        if v is None:
            for pd in self.definicion["params"]:
                if pd["nombre"] == nombre:
                    return pd.get("defecto") if pd.get("defecto") is not None else defecto
            return defecto
        return v

    def variables(self, item=None, indice=0):
        ej = self.ej
        return {
            "json": item if item is not None else (self.items[0] if self.items else {}),
            "indice": indice,
            "entrada": self.items,
            "nodo": ej.ver_nodo,
            "ejecucion": {"id": ej.id, "modo": ej.modo},
            "flujo": {"id": ej.flujo_id, "nombre": ej.flujo_nombre},
        }

    def param(self, nombre, item=None, indice=0, defecto=None):
        v = self.crudo(nombre, defecto)
        tipo = next((pd["tipo"] for pd in self.definicion["params"] if pd["nombre"] == nombre), "texto")
        if tipo == "codigo":
            return v
        try:
            return expresiones.resolver(v, self.variables(item, indice))
        except (expresiones.ErrorExpresion, expresiones.Limite) as e:
            raise ErrorNodo(f"En «{nombre}»: {e}") from None

    def texto(self, nombre, item=None, indice=0, defecto=""):
        v = self.param(nombre, item, indice, defecto)
        return "" if v is None else v if isinstance(v, str) else json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else str(v)

    def numero(self, nombre, item=None, indice=0, defecto=0, minimo=None, maximo=None):
        v = self.param(nombre, item, indice, defecto)
        n = expresiones._numero(v, None)
        if n is None:
            raise ErrorNodo(f"«{nombre}» tiene que ser un número (es «{v}»).")
        if minimo is not None:
            n = max(minimo, n)
        if maximo is not None:
            n = min(maximo, n)
        return n

    def cada(self):
        """(índice, elemento) de la entrada principal; si no hay ninguno (disparadores), uno vacío."""
        return list(enumerate(self.items)) if self.items else [(0, {})]

    # ── servicios ──
    def credencial(self, cid, tipos=None):
        return self.ej.entorno.credencial(cid, tipos)

    def equipo(self):
        """El ordenador del nodo o, si no lo dice y solo hay uno emparejado, ese."""
        elegido = self.crudo("equipo")
        unico = getattr(self.ej.entorno, "equipo_unico", None)
        return elegido or (unico() if unico else None)

    def serena(self, equipo, accion, args, avisar=True):
        self.comprobar()
        if avisar:
            self.evento({"tipo": "serena", "accion": accion})
        return self.ej.entorno.serena(equipo, accion, args, self.ej)

    def memoria(self):
        return self.ej.entorno.memoria(self.ej.flujo_id)

    def apuntar(self, texto):
        if len(self.registro) < 200:
            self.registro.append(str(texto)[:2000])

    def evento(self, datos):
        self.ej.emitir({**datos, "nodo": self.nodo["id"]})

    def comprobar(self):
        self.ej.comprobar()

    @property
    def disparo(self):
        return self.ej.disparo


def fijado_valido(fijado):
    """Los datos fijados de un nodo: una lista por salida, cada una con elementos (diccionarios)."""
    if not isinstance(fijado, list) or not fijado or len(fijado) > 20:
        return None
    salidas = []
    for s in fijado:
        if not isinstance(s, list):
            return None
        salidas.append([x if isinstance(x, dict) else {"valor": x} for x in s[:MAX_FIJADOS]])
    return salidas


class Ejecucion:
    """Una ejecución. `entorno` da credenciales, memoria, serena y guarda el resultado.

    `fijados`: usa los datos fijados de los nodos en lugar de ejecutarlos (solo al probar en el editor).
    `padre`: la ejecución que la ha llamado (nodo «Ejecutar otro flujo»); si se para, esta también."""

    def __init__(self, entorno, flujo, modo, al_evento=None, id_=None, fijados=False, padre=None):
        self.entorno = entorno
        self.fijados = fijados
        self.padre = padre
        self.profundidad = (padre.profundidad + 1) if padre else 0
        self.nodo_fallido = None
        self.flujo_id = flujo["id"]
        self.flujo_nombre = flujo["nombre"]
        self.definicion = flujo["definicion"]
        self.modo = modo
        self.id = id_
        self.al_evento = al_evento
        self.parar = False
        self.inicio = time.monotonic()
        self.resultados = {}          # id de nodo → {estado, ms, salidas (listas), …}
        self.por_nombre = {}
        self.disparo = {}
        self.respuesta_webhook = None

    def emitir(self, evento):
        if self.al_evento:
            try:
                self.al_evento(evento)
            except Exception:  # noqa: BLE001 — quien mira se ha ido; la ejecución sigue
                self.al_evento = None

    @property
    def detenida(self):
        """La han parado a ella o a la ejecución que la llamó."""
        return self.parar or bool(self.padre and self.padre.detenida)

    def comprobar(self):
        if self.detenida:
            raise Parada("Ejecución parada a mano.")
        if time.monotonic() - self.inicio > MAX_SEGUNDOS:
            raise Parada(f"La ejecución pasa de {MAX_SEGUNDOS // 60} minutos y se ha parado.")

    def ver_nodo(self, nombre):
        """nodo("Nombre") en las expresiones: lo que sacó ese nodo (su primera salida)."""
        r = self.por_nombre.get(nombre)
        if r is None:
            raise expresiones.ErrorExpresion(f"nodo(«{nombre}»): no hay ningún nodo con ese nombre que se haya ejecutado antes")
        primera = r["salidas"][0] if r["salidas"] else []
        return {"json": primera[0] if primera else {}, "items": primera, "salidas": r["salidas"]}

    def fijado(self, nodo):
        return fijado_valido(nodo.get("fijado")) if self.fijados else None

    def correr(self, inicio_id, elementos, hasta=None):
        """Ejecuta desde el disparador `inicio_id` con estos elementos. Devuelve (estado, error).

        Con `hasta`, solo lo necesario para llegar a ese nodo: los nodos de los que depende y él. Lo que
        hay antes de un nodo con datos fijados no hace falta (ya se sabe lo que sale de él)."""
        por_id, conexiones = validar(self.definicion)
        if inicio_id not in por_id:
            raise ErrorFlujo("Ese disparador ya no está en el flujo.")
        salen = defaultdict(list)
        llegan = defaultdict(list)
        for c in conexiones:
            salen[c["de"]].append(c)
            llegan[c["a"]].append(c)
        # lo que se alcanza desde el disparador
        alcanzables, cola = {inicio_id}, deque([inicio_id])
        while cola:
            n = cola.popleft()
            for c in salen[n]:
                if c["a"] not in alcanzables:
                    alcanzables.add(c["a"])
                    cola.append(c["a"])
        if hasta is not None:
            if hasta not in alcanzables:
                raise ErrorFlujo("A ese nodo no se llega desde el disparador: conéctalo antes de ejecutarlo.")
            necesarios, cola = {hasta}, deque([hasta])
            while cola:
                n = cola.popleft()
                if n != hasta and self.fijado(por_id[n]) is not None:
                    continue
                for c in llegan[n]:
                    if c["de"] in alcanzables and c["de"] not in necesarios:
                        necesarios.add(c["de"])
                        cola.append(c["de"])
            alcanzables = necesarios
        pendientes = {n: len({c["de"] for c in llegan[n] if c["de"] in alcanzables}) for n in alcanzables}
        listos = deque(n for n in alcanzables if pendientes[n] == 0)
        self.disparo = elementos[0] if elementos else {}
        error = None
        orden = 0
        try:
            while listos:
                nid = listos.popleft()
                nodo = por_id[nid]
                definicion = NODOS[nodo["tipo"]]
                n_entradas = max(1, definicion["entradas"])
                if nid == inicio_id:
                    entradas = [limpio(elementos)] if elementos else [[]]
                else:
                    entradas = [[] for _ in range(n_entradas)]
                    for c in llegan[nid]:
                        r = self.resultados.get(c["de"])
                        if r and c["salida"] < len(r["salidas"]) and c["entrada"] < n_entradas:
                            entradas[c["entrada"]].extend(r["salidas"][c["salida"]])
                orden += 1
                self._ejecutar_nodo(nodo, definicion, entradas, nid == inicio_id, orden)
                for c in salen[nid]:
                    if c["a"] in pendientes:
                        pendientes[c["a"]] -= 1
                        if pendientes[c["a"]] == 0:
                            listos.append(c["a"])
            estado = "bien"
        except Parada as e:
            estado, error = "parada", str(e)
        except _FalloNodo as e:
            estado, error = "error", str(e)
        return estado, error

    def _ejecutar_nodo(self, nodo, definicion, entradas, es_inicio, orden):
        self.comprobar()
        nid = nodo["id"]
        n_sal = numero_salidas(definicion, nodo["params"])
        fijado = self.fijado(nodo)
        if fijado is not None and not nodo.get("desactivado"):
            salidas = (fijado + [[] for _ in range(n_sal)])[:max(n_sal, 1)]
            self.resultados[nid] = r = {"estado": "bien", "fijado": True, "salidas": salidas, "ms": 0,
                                        "entradas": entradas, "orden": orden}
            self.por_nombre[nodo["nombre"]] = r
            self.emitir({"tipo": "nodo_inicio", "nodo": nid, "entradas": [len(e) for e in entradas]})
            self.emitir({"tipo": "nodo_fin", "nodo": nid, "estado": "bien", "fijado": True, "ms": 0,
                         "salidas": [len(x) for x in salidas]})
            return
        hay_datos = es_inicio or any(entradas) or definicion["entradas"] == 0
        if not hay_datos:
            self.resultados[nid] = r = {"estado": "sin_datos", "salidas": [[] for _ in range(n_sal)], "ms": 0,
                                        "entradas": entradas, "orden": orden}
            self.por_nombre[nodo["nombre"]] = r
            self.emitir({"tipo": "nodo_fin", "nodo": nid, "estado": "sin_datos", "salidas": [0] * n_sal, "ms": 0})
            return
        self.emitir({"tipo": "nodo_inicio", "nodo": nid, "entradas": [len(e) for e in entradas]})
        t0 = time.monotonic()
        ctx = Contexto(self, nodo, entradas)
        r = {"estado": "bien", "entradas": entradas, "orden": orden}
        try:
            if nodo.get("desactivado"):
                salidas = [list(entradas[0])] + [[] for _ in range(n_sal - 1)]
                r["estado"] = "desactivado"
            else:
                salidas = definicion["ejecutar"](ctx)
            salidas = [limpio(como_elementos(s)) for s in (salidas or [])]
            salidas += [[] for _ in range(n_sal - len(salidas))]
            for s in salidas:
                if len(s) > MAX_ELEMENTOS:
                    raise ErrorNodo(f"Ha sacado {len(s)} elementos; el máximo es {MAX_ELEMENTOS}.")
        except Parada:
            raise
        except (ErrorNodo, expresiones.ErrorExpresion, expresiones.Limite) as e:
            salidas, r["estado"], r["error"] = None, "error", str(e)
        except Exception as e:  # noqa: BLE001 — un fallo inesperado de un nodo no tumba el servidor
            salidas, r["estado"], r["error"] = None, "error", f"Fallo inesperado: {type(e).__name__}: {e}"
            self.entorno.anotar_fallo(nodo["tipo"], e)
        r["ms"] = int((time.monotonic() - t0) * 1000)
        r["registro"] = ctx.registro
        if r["estado"] == "error":
            if nodo.get("seguir_si_falla"):
                base = entradas[0] or [{}]
                salidas = [[{**x, "error": r["error"]} for x in base]] + [[] for _ in range(n_sal - 1)]
            else:
                r["salidas"] = [[] for _ in range(n_sal)]
                self.resultados[nid] = r
                self.por_nombre[nodo["nombre"]] = r
                self.emitir({"tipo": "nodo_fin", "nodo": nid, "estado": "error", "error": r["error"], "ms": r["ms"],
                             "salidas": [0] * n_sal})
                self.nodo_fallido = nodo["nombre"]
                raise _FalloNodo(f"«{nodo['nombre']}»: {r['error']}")
        r["salidas"] = salidas
        self.resultados[nid] = r
        self.por_nombre[nodo["nombre"]] = r
        self.emitir({"tipo": "nodo_fin", "nodo": nid, "estado": r["estado"], "ms": r["ms"],
                     "salidas": [len(s) for s in salidas], "error": r.get("error")})

    def ultima_salida(self):
        """Lo que sale del final del flujo: la primera salida con datos del último nodo que se ejecutó."""
        hechos = sorted((r for r in self.resultados.values() if r["estado"] not in ("sin_datos", "error")),
                        key=lambda r: r.get("orden", 0), reverse=True)
        for r in hechos:
            for s in r.get("salidas") or []:
                if s:
                    return s
        return []

    def resumen(self):
        """Lo que se guarda: por nodo, su estado y una muestra de lo que entró y salió."""
        nodos = {}
        for nid, r in self.resultados.items():
            nodos[nid] = {
                "estado": r["estado"], "ms": r.get("ms", 0), "orden": r.get("orden", 0), "error": r.get("error"),
                **({"fijado": True} if r.get("fijado") else {}),
                "registro": r.get("registro") or [],
                "entradas": [{"total": len(e), "muestra": e[:MUESTRA]} for e in r.get("entradas") or []],
                "salidas": [{"total": len(s), "muestra": s[:MUESTRA]} for s in r.get("salidas") or []],
            }
        datos = {"nodos": nodos}
        texto = json.dumps(datos, ensure_ascii=False, default=str)
        muestra = MUESTRA
        while len(texto.encode()) > MAX_GUARDADO and muestra > 1:
            muestra //= 2
            for n in nodos.values():
                for lado in ("entradas", "salidas"):
                    for x in n[lado]:
                        x["muestra"] = x["muestra"][:muestra]
            texto = json.dumps(datos, ensure_ascii=False, default=str)
        if len(texto.encode()) > MAX_GUARDADO:
            for n in nodos.values():
                for lado in ("entradas", "salidas"):
                    for x in n[lado]:
                        x["muestra"] = []
                        x["recortado"] = True
            texto = json.dumps(datos, ensure_ascii=False, default=str)
        return texto


class _FalloNodo(Exception):
    pass
