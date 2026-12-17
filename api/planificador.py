"""Lo que arranca los flujos solos: horarios (cron), intervalos y sondeos (sforms, carpetas con serena)."""

import re
import sys
import threading
import time
from datetime import datetime

from .expresiones import ZONA

NOMBRES_DIA = {"dom": 0, "lun": 1, "mar": 2, "mie": 3, "jue": 4, "vie": 5, "sab": 6,
               "sun": 0, "mon": 1, "tue": 2, "wed": 3, "thu": 4, "fri": 5, "sat": 6}
CAMPOS = [(0, 59), (0, 23), (1, 31), (1, 12), (0, 7)]


class ErrorCron(ValueError):
    pass


def _campo(texto, minimo, maximo, dias=False):
    valores = set()
    for trozo in texto.split(","):
        trozo = trozo.strip().lower()
        if dias:
            for nombre, n in NOMBRES_DIA.items():
                trozo = re.sub(rf"\b{nombre}\b", str(n), trozo)
        paso = 1
        if "/" in trozo:
            trozo, p = trozo.split("/", 1)
            if not p.isdigit() or int(p) == 0:
                raise ErrorCron(f"paso no válido en «{texto}»")
            paso = int(p)
        if trozo in ("*", ""):
            a, b = minimo, maximo
        elif "-" in trozo:
            a, b = trozo.split("-", 1)
            if not (a.isdigit() and b.isdigit()):
                raise ErrorCron(f"rango no válido en «{texto}»")
            a, b = int(a), int(b)
        elif trozo.isdigit():
            a = b = int(trozo)
            if paso > 1:
                b = maximo
        else:
            raise ErrorCron(f"«{texto}» no se entiende")
        if a < minimo or b > maximo or a > b:
            raise ErrorCron(f"«{texto}» se sale de {minimo}-{maximo}")
        valores.update(range(a, b + 1, paso))
    if dias and 7 in valores:
        valores.add(0)
    return valores


def leer_cron(expresion):
    partes = str(expresion or "").split()
    if len(partes) != 5:
        raise ErrorCron("Una expresión cron tiene 5 partes: minuto hora día mes día-de-la-semana.")
    conjuntos = [_campo(t, a, b, dias=(i == 4)) for i, (t, (a, b)) in enumerate(zip(partes, CAMPOS))]
    return conjuntos, partes[2] == "*", partes[4] == "*"


def encaja(expresion, momento):
    (minutos, horas, dias, meses, semana), dia_libre, semana_libre = leer_cron(expresion)
    dia_semana = momento.isoweekday() % 7
    if momento.minute not in minutos or momento.hour not in horas or momento.month not in meses:
        return False
    # como en cron: si se restringen día del mes y de la semana, vale cualquiera de los dos
    if dia_libre or semana_libre:
        return momento.day in dias and dia_semana in semana
    return momento.day in dias or dia_semana in semana


def cron_de(params):
    """La expresión cron que corresponde a los parámetros del nodo «A una hora»."""
    frecuencia = params.get("frecuencia") or "cada_dia"
    if frecuencia == "cron":
        return str(params.get("cron") or "").strip()
    if frecuencia == "cada_hora":
        return f"{int(params.get('minuto') or 0) % 60} * * * *"
    m = re.fullmatch(r"\s*(\d{1,2})[:.](\d{2})\s*", str(params.get("hora") or "09:00"))
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        raise ErrorCron("La hora tiene que ser HH:MM, por ejemplo 09:30.")
    hora, minuto = int(m.group(1)), int(m.group(2))
    if frecuencia == "dias":
        dias = [str(d) for d in params.get("dias") or [] if str(d) in "0123456"]
        if not dias:
            raise ErrorCron("Elige al menos un día.")
        return f"{minuto} {hora} * * {','.join(sorted(set(dias)))}"
    return f"{minuto} {hora} * * *"


class Planificador:
    """Un hilo que cada pocos segundos mira qué toca. `app` sabe listar los flujos activos y lanzarlos."""

    def __init__(self, app, sondeo_cada=60):
        self.app = app
        self.sondeo_cada = sondeo_cada
        self.parar = threading.Event()
        self._ultimo_minuto = None
        self._ultimo_intervalo = {}
        self._ultimo_sondeo = {}

    def arrancar(self):
        threading.Thread(target=self._bucle, daemon=True, name="planificador").start()

    def _bucle(self):
        while not self.parar.is_set():
            try:
                self.vuelta(datetime.now(ZONA), time.monotonic())
            except Exception as e:  # noqa: BLE001 — que un fallo no pare los demás flujos
                print(f"planificador: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
            self.parar.wait(5)

    def vuelta(self, momento, reloj):
        minuto = momento.replace(second=0, microsecond=0)
        nuevo_minuto = minuto != self._ultimo_minuto
        self._ultimo_minuto = minuto
        vivos = set()
        for flujo, nodo in self.app.disparadores_activos():
            clave = (flujo["id"], nodo["id"])
            vivos.add(clave)
            tipo, params = nodo["tipo"], nodo.get("params") or {}
            if tipo == "horario" and nuevo_minuto:
                try:
                    if encaja(cron_de(params), minuto):
                        self.app.lanzar(flujo, nodo, [{"momento": momento.isoformat(timespec="seconds")}], "horario")
                except ErrorCron:
                    pass
            elif tipo == "intervalo":
                cada = max(1.0, float(params.get("minutos") or 15)) * 60
                ultimo = self._ultimo_intervalo.setdefault(clave, reloj)
                if reloj - ultimo >= cada:
                    self._ultimo_intervalo[clave] = reloj
                    self.app.lanzar(flujo, nodo, [{"momento": momento.isoformat(timespec="seconds")}], "intervalo")
            elif tipo in ("sforms_respuesta", "serena_carpeta"):
                ultimo = self._ultimo_sondeo.get(clave, -1e9)
                if reloj - ultimo >= self.sondeo_cada:
                    self._ultimo_sondeo[clave] = reloj
                    self.app.sondear(flujo, nodo)
        for d in (self._ultimo_intervalo, self._ultimo_sondeo):
            for clave in [c for c in d if c not in vivos]:
                del d[clave]
