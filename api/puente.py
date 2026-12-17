"""El puente con serena: las tareas esperan aquí a que su ordenador venga a por ellas.

serena no abre ningún puerto en tu equipo: es ella la que llama a s8s (POST /api/serena/esperar) y se
queda esperando hasta 25 s a que haya algo que hacer. Cuando acaba, devuelve el resultado
(POST /api/serena/resultado) y el nodo que lo pidió sigue.
"""

import itertools
import threading
import time
from collections import defaultdict, deque

VIVO = 45                    # segundos sin llamar para darla por desconectada
ESPERA = 25
# Lo que puede necesitar que respondas a la pregunta de serena tiene más margen.
TIEMPO = {"comando": 330, "archivos.escribir": 300, "archivos.mover": 300, "archivos.copiar": 300, "archivos.borrar": 300,
          "archivos.carpeta": 300, "archivos.comprimir": 300, "escritorio.abrir": 300, "portapapeles.escribir": 300,
          "pantalla.captura": 300}


class ErrorSerena(Exception):
    pass


class Puente:
    def __init__(self):
        self._cond = threading.Condition()
        self._colas = defaultdict(deque)
        self._tareas = {}
        self._visto = {}
        self._ids = itertools.count(1)

    def conectado(self, equipo):
        return time.monotonic() - self._visto.get(equipo, -1e9) < VIVO

    def encargar(self, equipo, accion, args, origen=None, cancelado=None, tiempo=None):
        """Manda la tarea y espera su resultado. Devuelve el diccionario que devuelva serena."""
        if not self.conectado(equipo):
            raise ErrorSerena("no está en marcha en ese ordenador. Arráncala escribiendo «serena» en una terminal (o desde las aplicaciones) y vuelve a probar.")
        limite = tiempo or TIEMPO.get(accion, 90)
        if accion == "comando":
            limite = TIEMPO["comando"] + min(600, int((args or {}).get("tiempo") or 60))
        with self._cond:
            tid = f"t{next(self._ids)}"
            tarea = {"id": tid, "accion": accion, "args": args or {}, "origen": origen or {}}
            self._tareas[tid] = {"equipo": equipo, "tarea": tarea, "hecho": threading.Event(), "resultado": None}
            self._colas[equipo].append(tid)
            self._cond.notify_all()
        espera = self._tareas[tid]
        fin = time.monotonic() + limite
        try:
            while not espera["hecho"].wait(0.5):
                if cancelado and cancelado():
                    raise ErrorSerena("Ejecución parada.")
                if time.monotonic() > fin:
                    raise ErrorSerena("serena no ha contestado a tiempo (¿se quedó una pregunta sin responder?).")
                if not self.conectado(equipo) and tid in self._colas[equipo]:
                    raise ErrorSerena("serena se ha desconectado antes de recoger la tarea.")
        finally:
            with self._cond:
                self._tareas.pop(tid, None)
                try:
                    self._colas[equipo].remove(tid)
                except ValueError:
                    pass
        r = espera["resultado"] or {}
        if not r.get("ok"):
            raise ErrorSerena(r.get("error") or "serena no ha podido hacerlo.")
        return r.get("resultado") or {}

    def esperar(self, equipo, segundos=ESPERA):
        """Lo que llama serena: devuelve las tareas pendientes (o ninguna tras `segundos`)."""
        self._visto[equipo] = time.monotonic()
        fin = time.monotonic() + segundos
        with self._cond:
            while not self._colas[equipo]:
                queda = fin - time.monotonic()
                if queda <= 0:
                    break
                self._cond.wait(min(queda, 5))
                self._visto[equipo] = time.monotonic()
            tareas = []
            while self._colas[equipo] and len(tareas) < 4:
                tid = self._colas[equipo].popleft()
                if tid in self._tareas:
                    tareas.append(self._tareas[tid]["tarea"])
        self._visto[equipo] = time.monotonic()
        return tareas

    def resultado(self, equipo, tid, datos):
        with self._cond:
            espera = self._tareas.get(str(tid))
            if not espera or espera["equipo"] != equipo:
                return False
            espera["resultado"] = datos if isinstance(datos, dict) else {"ok": False, "error": "respuesta no válida"}
            espera["hecho"].set()
            return True

    def olvidar(self, equipo):
        self._visto.pop(equipo, None)
