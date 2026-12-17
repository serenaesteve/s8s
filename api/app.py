"""s8s: cuentas, flujos, ejecuciones, credenciales y equipos con serena."""

import copy
import json
import re
import secrets
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from types import SimpleNamespace

from . import expresiones, motor, planificador, seguridad
from .cifrado import Cofre
from .expresiones import ZONA
from .nodos import NODOS, ErrorNodo
from .nodos.apps import CREDENCIALES
from .plantillas import PLANTILLAS, plantilla
from .puente import ErrorSerena, Puente

CORREO = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
RUTA_WEBHOOK = re.compile(r"^[A-Za-z0-9_-]{1,60}$")
DURACION_SESION = timedelta(days=30)
MAX_FLUJOS = 100
MAX_CREDENCIALES = 50
MAX_EQUIPOS = 5
MAX_DEFINICION = 512 * 1024
GUARDAR_EJECUCIONES = 150
EN_MARCHA_POR_CUENTA = 3
GUARDAR_VERSIONES = 50
VERSION_CADA = timedelta(minutes=10)
GUARDAR_MENSAJES = 400
MAX_NOTAS = 60
COLORES_NOTA = ("melocoton", "lila", "menta", "agua", "rosa")
SESION_CHAT = re.compile(r"[^A-Za-z0-9_-]")


def ahora(mas=None):
    """La hora de Madrid como la quiere SBD (texto). `mas`: un timedelta para fechas futuras."""
    d = datetime.now(ZONA)
    if mas:
        d += mas
    return d.strftime("%Y-%m-%d %H:%M:%S")


def normalizar_correo(texto):
    return str(texto or "").strip().lower()


class ErrorApi(Exception):
    def __init__(self, estado, mensaje, campo=None):
        super().__init__(mensaje)
        self.estado, self.mensaje, self.campo = estado, mensaje, campo


class Limitador:
    def __init__(self, maximo, segundos):
        self.maximo, self.segundos = maximo, segundos
        self._marcas = {}
        self._cerrojo = threading.Lock()

    def permitir(self, clave, anotar=True):
        with self._cerrojo:
            t = time.monotonic()
            marcas = [m for m in self._marcas.get(clave, []) if t - m < self.segundos]
            self._marcas[clave] = marcas
            if len(marcas) >= self.maximo:
                return False
            if anotar:
                marcas.append(t)
            return True

    def anotar(self, clave):
        with self._cerrojo:
            self._marcas.setdefault(clave, []).append(time.monotonic())


class Memoria:
    """La memoria de un flujo (nodo Memoria y herramientas del agente)."""

    def __init__(self, bd, flujo_id):
        self.bd, self.flujo_id = bd, flujo_id

    def leer(self, clave):
        with self.bd.conexion("memoria") as con:
            v = con.valor("buscar memoria donde flujo_id = ? y clave = ? mostrar valor", [self.flujo_id, str(clave)[:120]])
        return json.loads(v) if v else None

    def guardar(self, clave, valor):
        texto = json.dumps(valor, ensure_ascii=False, default=str)
        if len(texto) > 100_000:
            raise ErrorNodo("Ese valor es demasiado grande para la memoria (100 KB como mucho).")
        with self.bd.conexion("memoria") as con:
            if con.valor("buscar memoria donde flujo_id = ? mostrar contar()", [self.flujo_id]) >= 500 and \
                    not con.una("buscar memoria donde flujo_id = ? y clave = ? mostrar id", [self.flujo_id, str(clave)[:120]]):
                raise ErrorNodo("La memoria de este flujo ya tiene 500 claves.")
            con.ejecutar("insertar o actualizar en memoria { flujo_id: ?, clave: ?, valor: ?, cambiado_en: ? }",
                         [self.flujo_id, str(clave)[:120], texto, ahora()])

    def borrar(self, clave):
        with self.bd.conexion("memoria") as con:
            con.ejecutar("borrar de memoria donde flujo_id = ? y clave = ?", [self.flujo_id, str(clave)[:120]])

    def todo(self):
        with self.bd.conexion("memoria") as con:
            filas = con.consultar("buscar memoria donde flujo_id = ? ordenar clave mostrar clave, valor", [self.flujo_id])
        return {f["clave"]: json.loads(f["valor"]) for f in filas}


class Entorno:
    """Lo que el motor le pide a la app mientras ejecuta un flujo de una cuenta."""

    def __init__(self, app, usuario_id):
        self.app, self.usuario_id = app, usuario_id

    def credencial(self, cid, tipos=None):
        if not cid:
            raise ErrorNodo("Elige una credencial en el nodo.")
        with self.app.bd.conexion("credencial") as con:
            fila = con.una("buscar credenciales donde id = ? y usuario_id = ? mostrar tipo, datos", [int(cid), self.usuario_id])
        if not fila:
            raise ErrorNodo("Esa credencial ya no existe.")
        if tipos and fila["tipo"] not in tipos:
            raise ErrorNodo("Esa credencial no es del tipo que pide el nodo.")
        try:
            return self.app.cofre.abrir(self.usuario_id, fila["datos"])
        except ValueError:
            raise ErrorNodo("No se puede abrir esa credencial: vuelve a crearla.") from None

    def equipo_unico(self):
        """Si solo hay un ordenador emparejado, es el de serena aunque el nodo no lo diga."""
        with self.app.bd.conexion("equipo") as con:
            filas = con.consultar("buscar equipos donde usuario_id = ? limite 2 mostrar id", [self.usuario_id])
        return filas[0]["id"] if len(filas) == 1 else None

    def serena(self, equipo, accion, args, ej):
        equipo = equipo or self.equipo_unico()
        if not equipo:
            raise ErrorNodo("Elige en qué ordenador lo hace serena (o empareja uno en Ordenadores).")
        with self.app.bd.conexion("equipo") as con:
            fila = con.una("buscar equipos donde id = ? y usuario_id = ? mostrar id, nombre", [int(equipo), self.usuario_id])
        if not fila:
            raise ErrorNodo("Ese ordenador ya no está emparejado.")
        try:
            return self.app.puente.encargar(fila["id"], accion, args, origen={"flujo": ej.flujo_nombre},
                                            cancelado=lambda: getattr(ej, "detenida", ej.parar))
        except ErrorSerena as e:
            raise ErrorNodo(f"serena ({fila['nombre']}): {e}") from None

    def memoria(self, flujo_id):
        return Memoria(self.app.bd, flujo_id)

    def subflujo(self, fid, elementos, ctx):
        """Nodo «Ejecutar otro flujo»: lo ejecuta entero, espera y devuelve lo que sale de su final."""
        padre = ctx.ej
        if padre.profundidad >= motor.MAX_PROFUNDIDAD:
            raise ErrorNodo(f"Hay demasiados flujos uno dentro de otro ({motor.MAX_PROFUNDIDAD} como mucho).")
        if int(fid) == padre.flujo_id:
            raise ErrorNodo("Un flujo no puede llamarse a sí mismo.")
        with self.app.bd.conexion("subflujo") as con:
            fila = con.una("buscar flujos donde id = ? y usuario_id = ? mostrar id, nombre, definicion", [int(fid), self.usuario_id])
        if not fila:
            raise ErrorNodo("Ese flujo ya no existe.")
        fila["definicion"] = json.loads(fila["definicion"])
        nodo = next((n for n in fila["definicion"].get("nodos", []) if n["tipo"] == "llamada" and not n.get("desactivado")), None)
        if not nodo:
            raise ErrorNodo(f"«{fila['nombre']}» no empieza por «Al llamarlo desde otro flujo».")
        ej = self.app._empezar(self.usuario_id, fila, "subflujo", padre=padre, contar=False)
        ctx.evento({"tipo": "subflujo", "flujo": fila["nombre"], "ejecucion": ej.id})
        try:
            estado, error = ej.correr(nodo["id"], elementos)
        except motor.ErrorFlujo as e:
            estado, error = "error", str(e)
        self.app._terminar(self.usuario_id, ej, estado, error, contar=False)
        if estado == "parada":
            raise motor.Parada(error)
        if estado != "bien":
            raise ErrorNodo(f"«{fila['nombre']}» ha fallado: {error}")
        return ej.ultima_salida()

    def anotar_fallo(self, tipo, error):
        print(f"nodo {tipo}: {type(error).__name__}: {error}", file=sys.stderr, flush=True)


class S8s:
    def __init__(self, bd, datos, iteraciones=None):
        self.bd = bd
        self.iteraciones = iteraciones
        self.registro = True
        self.cofre = Cofre(datos)
        self.puente = Puente()
        self.limite_registro = Limitador(3, 3600)
        self.limite_acceso = Limitador(10, 900)
        self.limite_webhook = Limitador(60, 60)
        self.limite_emparejar = Limitador(10, 900)
        self.limite_chat = Limitador(30, 300)
        self.limite_expresion = Limitador(240, 60)
        self.trabajadores = ThreadPoolExecutor(max_workers=4, thread_name_prefix="flujo")
        self._en_marcha = {}          # id de ejecución → Ejecucion
        self._por_cuenta = {}
        self._cerrojo = threading.Lock()
        self.planificador = planificador.Planificador(self)
        self._marcar_interrumpidas()

    def _marcar_interrumpidas(self):
        with self.bd.conexion("arranque") as con:
            con.ejecutar("""actualizar ejecuciones poner estado = "parada", error = "El servidor se reinició mientras corría."
                            donde estado = "corriendo" """)

    # ═══ cuentas ═══════════════════════════════════════════════════════

    def usuario_de(self, token):
        if not token or len(token) > 100:
            return None
        with self.bd.conexion("sesion") as con:
            fila = con.una("""buscar sesiones como s { unir usuarios como u en u.id = s.usuario_id
                              donde s.token_hash = ? y s.expira_en > ? mostrar u.id como id, u.correo como correo, u.nombre como nombre }""",
                           [seguridad.huella_token(token), ahora()])
        return fila

    def _abrir_sesion(self, con, uid):
        token = seguridad.nuevo_token()
        con.ejecutar("insertar en sesiones { token_hash: ?, usuario_id: ?, expira_en: ? }",
                     [seguridad.huella_token(token), uid, ahora(DURACION_SESION)])
        con.ejecutar("actualizar usuarios poner ultimo_acceso = ? donde id = ?", [ahora(), uid])
        return token

    @staticmethod
    def _contrasena_nueva(contrasena, campo="contrasena"):
        if len(contrasena) < 8:
            raise ErrorApi(400, "La contraseña necesita 8 caracteres como mínimo.", campo)
        if len(contrasena) > 200:
            raise ErrorApi(400, "La contraseña es demasiado larga.", campo)

    def registrar(self, datos):
        if not self.registro:
            raise ErrorApi(403, "Ahora mismo no se pueden crear cuentas nuevas.")
        correo = normalizar_correo(datos.get("correo"))
        nombre = re.sub(r"\s+", " ", str(datos.get("nombre") or "")).strip()
        contrasena = str(datos.get("contrasena") or "")
        if not nombre:
            raise ErrorApi(400, "Dime cómo te llamas.", "nombre")
        if len(nombre) > 80:
            raise ErrorApi(400, "El nombre es demasiado largo (80 caracteres como mucho).", "nombre")
        if len(correo) > 120 or not CORREO.match(correo):
            raise ErrorApi(400, "Ese correo no parece válido: falta la @ o el dominio.", "correo")
        self._contrasena_nueva(contrasena)
        resumen = seguridad.cifrar_contrasena(contrasena, self.iteraciones)
        with self.bd.conexion("registro") as con:
            with con.transaccion():
                if con.una("buscar usuarios donde correo = ? mostrar id", [correo]):
                    raise ErrorApi(409, "Ya hay una cuenta con ese correo. Entra con tu contraseña.", "correo")
                uid = con.ejecutar("insertar en usuarios { correo: ?, nombre: ?, hash_contrasena: ?, creado_en: ? } devolver id",
                                   [correo, nombre, resumen, ahora()]).scalar()
                token = self._abrir_sesion(con, uid)
        # Su primer flujo, para que el lienzo no esté vacío al entrar
        self.crear_flujo({"id": uid}, {"plantilla": "descargas"})
        return token

    def entrar(self, datos):
        correo = normalizar_correo(datos.get("correo"))
        contrasena = str(datos.get("contrasena") or "")
        with self.bd.conexion("acceso") as con:
            fila = con.una("buscar usuarios donde correo = ? mostrar id, hash_contrasena", [correo])
            ok = seguridad.comprobar_contrasena(contrasena, fila["hash_contrasena"] if fila else seguridad.hash_senuelo())
            if not fila or not ok:
                raise ErrorApi(401, "El correo o la contraseña no coinciden.")
            with con.transaccion():
                con.ejecutar("borrar de sesiones donde usuario_id = ? y expira_en < ?", [fila["id"], ahora()])
                return self._abrir_sesion(con, fila["id"])

    def salir(self, token):
        if token:
            with self.bd.conexion("salir") as con:
                con.ejecutar("borrar de sesiones donde token_hash = ?", [seguridad.huella_token(token)])

    def _comprobar(self, con, yo, contrasena):
        h = con.valor("buscar usuarios donde id = ? mostrar hash_contrasena", [yo["id"]])
        if not seguridad.comprobar_contrasena(str(contrasena or ""), h):
            raise ErrorApi(400, "La contraseña no es correcta.", "actual")

    def cambiar_cuenta(self, yo, datos, token):
        nombre = re.sub(r"\s+", " ", str(datos.get("nombre") or yo["nombre"])).strip()[:80]
        if not nombre:
            raise ErrorApi(400, "El nombre no puede quedar vacío.", "nombre")
        with self.bd.conexion("cuenta") as con:
            with con.transaccion():
                con.ejecutar("actualizar usuarios poner nombre = ? donde id = ?", [nombre, yo["id"]])
                if datos.get("nueva"):
                    self._comprobar(con, yo, datos.get("actual"))
                    nueva = str(datos["nueva"])
                    self._contrasena_nueva(nueva, "nueva")
                    con.ejecutar("actualizar usuarios poner hash_contrasena = ? donde id = ?",
                                 [seguridad.cifrar_contrasena(nueva, self.iteraciones), yo["id"]])
                    con.ejecutar("borrar de sesiones donde usuario_id = ? y token_hash != ?", [yo["id"], seguridad.huella_token(token)])
        return {"ok": True, "nombre": nombre}

    def borrar_cuenta(self, yo, datos):
        with self.bd.conexion("baja") as con:
            self._comprobar(con, yo, datos.get("contrasena"))
            equipos = [f["id"] for f in con.consultar("buscar equipos donde usuario_id = ? mostrar id", [yo["id"]])]
            con.ejecutar("borrar de usuarios donde id = ?", [yo["id"]])
        for e in equipos:
            self.puente.olvidar(e)
        return {"ok": True}

    # ═══ flujos ════════════════════════════════════════════════════════

    def _flujo(self, con, yo, fid):
        fila = con.una("buscar flujos donde id = ? y usuario_id = ?", [int(fid), yo["id"]])
        if not fila:
            raise ErrorApi(404, "Ese flujo no existe.")
        fila["definicion"] = json.loads(fila["definicion"])
        return fila

    def flujos(self, yo):
        with self.bd.conexion("flujos") as con:
            filas = con.consultar("""buscar flujos donde usuario_id = ? ordenar cambiado_en desc
                                     mostrar id, nombre, activo, definicion, creado_en, cambiado_en""", [yo["id"]])
            ultimas = {f["flujo_id"]: f for f in con.consultar(
                """buscar ejecuciones donde usuario_id = ? agrupar flujo_id
                   mostrar flujo_id, contar() como total, maximo(inicio) como ultima""", [yo["id"]])}
            estados = {}
            for f in filas:
                e = con.una("buscar ejecuciones donde flujo_id = ? ordenar id desc limite 1 mostrar estado, inicio", [f["id"]])
                estados[f["id"]] = e
        salida = []
        for f in filas:
            d = json.loads(f["definicion"])
            u = ultimas.get(f["id"]) or {}
            salida.append({
                "id": f["id"], "nombre": f["nombre"], "activo": f["activo"], "cambiado_en": f["cambiado_en"],
                "nodos": [{"id": n["id"], "tipo": n["tipo"], "x": n.get("x", 0), "y": n.get("y", 0)} for n in d.get("nodos", [])],
                "conexiones": d.get("conexiones", []),
                "ejecuciones": u.get("total", 0), "ultima": estados.get(f["id"]),
                "chat": any(n["tipo"] == "chat_mensaje" for n in d.get("nodos", [])),
                "llamable": any(n["tipo"] == "llamada" for n in d.get("nodos", [])),
                "errores": any(n["tipo"] == "fallo" for n in d.get("nodos", [])),
            })
        return {"flujos": salida, "plantillas": [{k: p[k] for k in ("id", "nombre", "descripcion")} for p in PLANTILLAS]}

    def crear_flujo(self, yo, datos):
        base = plantilla(str(datos.get("plantilla") or "vacio"))
        if datos.get("definicion") is not None:
            definicion = self._definicion_valida(datos.get("definicion"))
            nombre = str(datos.get("nombre") or "Flujo importado").strip()[:80] or "Flujo importado"
        else:
            definicion = copy.deepcopy(base["definicion"])
            nombre = str(datos.get("nombre") or base["nombre"]).strip()[:80] or "Flujo sin nombre"
        with self.bd.conexion("crear flujo") as con:
            if con.valor("buscar flujos donde usuario_id = ? mostrar contar()", [yo["id"]]) >= MAX_FLUJOS:
                raise ErrorApi(400, f"Ya tienes {MAX_FLUJOS} flujos: borra alguno antes de crear otro.")
            fid = con.ejecutar("""insertar en flujos { usuario_id: ?, nombre: ?, definicion: ?, gancho: ?, creado_en: ?, cambiado_en: ? }
                                  devolver id""",
                               [yo["id"], nombre, json.dumps(definicion, ensure_ascii=False), secrets.token_urlsafe(18),
                                ahora(), ahora()]).scalar()
        return {"id": fid}

    def _definicion_valida(self, d):
        if not isinstance(d, dict):
            raise ErrorApi(400, "El flujo no tiene la forma esperada.")
        if len(json.dumps(d, ensure_ascii=False)) > MAX_DEFINICION:
            raise ErrorApi(400, "El flujo es demasiado grande (512 KB como mucho).")
        try:
            por_id, conexiones = motor.validar(copy.deepcopy(d))
        except motor.ErrorFlujo as e:
            raise ErrorApi(400, str(e)) from None
        nodos = []
        for n in d.get("nodos", []):
            nodos.append({"id": str(n["id"])[:40], "tipo": n["tipo"], "nombre": str(n["nombre"]).strip()[:60],
                          "x": round(float(n.get("x") or 0), 1), "y": round(float(n.get("y") or 0), 1),
                          "params": n.get("params") if isinstance(n.get("params"), dict) else {},
                          **({"desactivado": True} if n.get("desactivado") else {}),
                          **({"seguir_si_falla": True} if n.get("seguir_si_falla") else {}),
                          **({"nota": str(n.get("nota"))[:500]} if n.get("nota") else {}),
                          **({"fijado": fijado} if (fijado := motor.fijado_valido(n.get("fijado"))) else {})})
        notas = []
        for x in (d.get("notas") or [])[:MAX_NOTAS]:
            if not isinstance(x, dict):
                continue
            try:
                notas.append({"id": str(x.get("id") or secrets.token_hex(4))[:40],
                              "x": round(float(x.get("x") or 0), 1), "y": round(float(x.get("y") or 0), 1),
                              "ancho": max(140, min(900, int(x.get("ancho") or 260))),
                              "alto": max(80, min(900, int(x.get("alto") or 160))),
                              "texto": str(x.get("texto") or "")[:3000],
                              "color": x.get("color") if x.get("color") in COLORES_NOTA else "melocoton"})
            except (TypeError, ValueError):
                raise ErrorApi(400, "Hay una nota mal formada.") from None
        ajustes = {}
        a = d.get("ajustes") if isinstance(d.get("ajustes"), dict) else {}
        for clave in ("avisar_equipo", "flujo_errores"):
            if a.get(clave):
                try:
                    ajustes[clave] = int(a[clave])
                except (TypeError, ValueError):
                    pass
        return {"nodos": nodos, "conexiones": conexiones, **({"notas": notas} if notas else {}),
                **({"ajustes": ajustes} if ajustes else {})}

    def flujo(self, yo, fid):
        with self.bd.conexion("flujo") as con:
            f = self._flujo(con, yo, fid)
        return {"id": f["id"], "nombre": f["nombre"], "activo": f["activo"], "definicion": f["definicion"],
                "gancho": f["gancho"], "cambiado_en": f["cambiado_en"]}

    def guardar_flujo(self, yo, fid, datos):
        with self.bd.conexion("guardar flujo") as con:
            f = self._flujo(con, yo, fid)
            nombre = str(datos.get("nombre") or f["nombre"]).strip()[:80] or f["nombre"]
            definicion = self._definicion_valida(datos["definicion"]) if "definicion" in datos else f["definicion"]
            activo, motivo = f["activo"], None
            if activo:
                try:
                    self._comprobar_activable(definicion)
                except ErrorApi as e:
                    activo, motivo = False, f"Se ha desactivado: {e.mensaje}"
            con.ejecutar("actualizar flujos poner nombre = ?, definicion = ?, activo = ?, cambiado_en = ? donde id = ?",
                         [nombre, json.dumps(definicion, ensure_ascii=False), activo, ahora(), f["id"]])
            version = self._version(con, f["id"], nombre, definicion, "Guardada a mano" if datos.get("version") else None)
        return {"ok": True, "cambiado_en": ahora(), "activo": activo, "aviso": motivo, "version": version}

    # ═══ versiones ═════════════════════════════════════════════════════

    def _version(self, con, fid, nombre, definicion, motivo=None):
        """Guarda una foto del flujo: siempre si hay `motivo`; si no, solo si la última tiene más de 10 minutos
        y el flujo ha cambiado desde entonces. Devuelve el id de la versión nueva (o None)."""
        texto = json.dumps(definicion, ensure_ascii=False)
        ultima = con.una("buscar versiones donde flujo_id = ? ordenar id desc limite 1 mostrar definicion, creado_en", [fid])
        if ultima and ultima["definicion"] == texto and motivo != "Guardada a mano":
            return None
        if not motivo:
            if ultima and str(ultima["creado_en"]) > ahora(-VERSION_CADA):
                return None
            motivo = "Guardada sola"
        vid = con.ejecutar("insertar en versiones { flujo_id: ?, nombre: ?, definicion: ?, motivo: ?, creado_en: ? } devolver id",
                           [fid, nombre, texto, motivo, ahora()]).scalar()
        for v in con.consultar("buscar versiones donde flujo_id = ? ordenar id desc saltar ? mostrar id", [fid, GUARDAR_VERSIONES]):
            con.ejecutar("borrar de versiones donde id = ?", [v["id"]])
        return vid

    def versiones(self, yo, fid):
        with self.bd.conexion("versiones") as con:
            self._flujo(con, yo, fid)
            filas = con.consultar("buscar versiones donde flujo_id = ? ordenar id desc mostrar id, nombre, motivo, creado_en, definicion", [int(fid)])
        for f in filas:
            d = json.loads(f.pop("definicion"))
            f["nodos"] = [{"id": n["id"], "tipo": n["tipo"], "x": n.get("x", 0), "y": n.get("y", 0)} for n in d.get("nodos", [])]
            f["conexiones"] = d.get("conexiones", [])
        return filas

    def restaurar_version(self, yo, fid, vid):
        """Vuelve a una versión. Lo que había se guarda antes como versión, por si acaso."""
        with self.bd.conexion("restaurar") as con:
            f = self._flujo(con, yo, fid)
            v = con.una("buscar versiones donde id = ? y flujo_id = ? mostrar definicion, creado_en", [int(vid), f["id"]])
            if not v:
                raise ErrorApi(404, "Esa versión no existe.")
            definicion = self._definicion_valida(json.loads(v["definicion"]))
            with con.transaccion():
                self._version(con, f["id"], f["nombre"], f["definicion"], "Antes de restaurar")
                activo = f["activo"]
                if activo:
                    try:
                        self._comprobar_activable(definicion)
                    except ErrorApi:
                        activo = False
                con.ejecutar("actualizar flujos poner definicion = ?, activo = ?, cambiado_en = ? donde id = ?",
                             [json.dumps(definicion, ensure_ascii=False), activo, ahora(), f["id"]])
        return {"ok": True, "definicion": definicion, "activo": activo, "desde": v["creado_en"]}

    def _comprobar_activable(self, definicion):
        """Un flujo activo necesita un disparador que arranque solo y bien configurado."""
        solos = [n for n in definicion.get("nodos", []) if NODOS[n["tipo"]]["disparador"] in ("webhook", "horario", "intervalo", "sondeo")
                 and not n.get("desactivado")]
        if not solos:
            raise ErrorApi(400, "Para activarlo hace falta un disparador que arranque solo: webhook, a una hora, cada cierto tiempo o un sondeo.")
        rutas = set()
        for n in solos:
            p = n.get("params") or {}
            if n["tipo"] == "horario":
                try:
                    planificador.cron_de(p)
                except planificador.ErrorCron as e:
                    raise ErrorApi(400, f"«{n['nombre']}»: {e}") from None
            if n["tipo"] == "webhook":
                ruta = str(p.get("ruta") or "entrada")
                if not RUTA_WEBHOOK.match(ruta):
                    raise ErrorApi(400, f"«{n['nombre']}»: la ruta solo admite letras, números, - y _.")
                if ruta in rutas:
                    raise ErrorApi(400, "Dos webhooks del flujo tienen la misma ruta.")
                rutas.add(ruta)
            if n["tipo"] == "sforms_respuesta" and not (p.get("credencial") and p.get("formulario")):
                raise ErrorApi(400, f"«{n['nombre']}»: falta la cuenta o el número de formulario.")
            if n["tipo"] == "serena_carpeta" and not p.get("equipo"):
                raise ErrorApi(400, f"«{n['nombre']}»: elige el ordenador.")

    def activar(self, yo, fid, datos):
        activo = bool(datos.get("activo"))
        with self.bd.conexion("activar") as con:
            f = self._flujo(con, yo, fid)
            if activo:
                self._comprobar_activable(f["definicion"])
            con.ejecutar("actualizar flujos poner activo = ? donde id = ?", [activo, f["id"]])
            if activo:
                self._version(con, f["id"], f["nombre"], f["definicion"], "Al activarlo")
        return {"ok": True, "activo": activo}

    def borrar_flujo(self, yo, fid):
        with self.bd.conexion("borrar flujo") as con:
            f = self._flujo(con, yo, fid)
            con.ejecutar("borrar de flujos donde id = ?", [f["id"]])
        return {"ok": True}

    def duplicar_flujo(self, yo, fid):
        f = self.flujo(yo, fid)
        return self.crear_flujo(yo, {"definicion": f["definicion"], "nombre": f"{f['nombre']} (copia)"[:80]})

    # ═══ ejecutar ══════════════════════════════════════════════════════

    def _empezar(self, usuario_id, flujo, modo, fijados=False, padre=None, contar=True):
        """Apunta una ejecución nueva. Los subflujos no cuentan para el límite de la cuenta (ya cuenta su padre)."""
        with self.bd.conexion("ejecución") as con:
            eid = con.ejecutar("""insertar en ejecuciones { flujo_id: ?, usuario_id: ?, modo: ?, estado: "corriendo", inicio: ? }
                                  devolver id""", [flujo["id"], usuario_id, modo, ahora()]).scalar()
        ej = motor.Ejecucion(Entorno(self, usuario_id), flujo, modo, id_=eid, fijados=fijados, padre=padre)
        with self._cerrojo:
            self._en_marcha[eid] = ej
            if contar:
                self._por_cuenta[usuario_id] = self._por_cuenta.get(usuario_id, 0) + 1
        return ej

    def _terminar(self, usuario_id, ej, estado, error, contar=True):
        with self._cerrojo:
            self._en_marcha.pop(ej.id, None)
            if contar:
                self._por_cuenta[usuario_id] = max(0, self._por_cuenta.get(usuario_id, 1) - 1)
        ms = int((time.monotonic() - ej.inicio) * 1000)
        with self.bd.conexion("fin de ejecución") as con:
            con.ejecutar("actualizar ejecuciones poner estado = ?, fin = ?, duracion_ms = ?, error = ?, datos = ? donde id = ?",
                         [estado, ahora(), ms, error, ej.resumen(), ej.id])
            viejas = con.consultar("buscar ejecuciones donde flujo_id = ? ordenar id desc saltar ? mostrar id",
                                   [ej.flujo_id, GUARDAR_EJECUCIONES])
            for v in viejas:
                con.ejecutar("borrar de ejecuciones donde id = ?", [v["id"]])
        return ms

    def _ocupada(self, usuario_id):
        with self._cerrojo:
            return self._por_cuenta.get(usuario_id, 0) >= EN_MARCHA_POR_CUENTA

    def ejecutar_en_editor(self, yo, fid, datos, al_evento):
        """«Ejecutar» en el editor: con el dibujo que hay en pantalla (aunque no se haya guardado)."""
        with self.bd.conexion("ejecutar") as con:
            f = self._flujo(con, yo, fid)
        definicion = self._definicion_valida(datos.get("definicion") or f["definicion"])
        nodos = {n["id"]: n for n in definicion["nodos"]}
        hasta = str(datos.get("hasta") or "") or None
        if hasta and hasta not in nodos:
            raise ErrorApi(400, "Ese nodo ya no está en el flujo.")
        inicio = str(datos.get("desde") or "")
        if hasta and NODOS[nodos[hasta]["tipo"]]["disparador"]:
            inicio = hasta
        if inicio not in nodos:
            disparadores = [n for n in definicion["nodos"] if NODOS[n["tipo"]]["disparador"] and not n.get("desactivado")]
            if not disparadores:
                raise ErrorApi(400, "El flujo necesita un disparador (por ejemplo «Al pulsar Ejecutar»).")
            if hasta:  # el disparador del que cuelga ese nodo
                disparadores = [n for n in disparadores if self._llega(definicion, n["id"], hasta)] or disparadores
            manuales = [n for n in disparadores if n["tipo"] == "manual"]
            inicio = (manuales or disparadores)[0]["id"]
        if not NODOS[nodos[inicio]["tipo"]]["disparador"]:
            raise ErrorApi(400, "Solo se puede ejecutar desde un disparador.")
        if self._ocupada(yo["id"]):
            raise ErrorApi(429, f"Ya tienes {EN_MARCHA_POR_CUENTA} ejecuciones en marcha. Espera a que acabe alguna.")
        flujo = {"id": f["id"], "nombre": f["nombre"], "definicion": definicion}
        ej = self._empezar(yo["id"], flujo, "prueba", fijados=True)
        ej.al_evento = al_evento
        al_evento({"tipo": "inicio", "ejecucion": ej.id, "desde": inicio, "hasta": hasta})
        try:
            estado, error = ej.correr(inicio, None, hasta=hasta)
        except motor.ErrorFlujo as e:
            estado, error = "error", str(e)
        ms = self._terminar(yo["id"], ej, estado, error)
        return {"ejecucion": ej.id, "estado": estado, "error": error, "ms": ms}

    @staticmethod
    def _llega(definicion, desde, hasta):
        pila, vistos = [desde], set()
        while pila:
            x = pila.pop()
            if x == hasta:
                return True
            if x not in vistos:
                vistos.add(x)
                pila.extend(c["a"] for c in definicion.get("conexiones", []) if c["de"] == x)
        return False

    def parar(self, yo, eid):
        with self._cerrojo:
            ej = self._en_marcha.get(int(eid))
        if not ej or ej.entorno.usuario_id != yo["id"]:
            raise ErrorApi(404, "Esa ejecución ya no está en marcha.")
        ej.parar = True
        return {"ok": True}

    def lanzar(self, flujo, nodo, elementos, modo, esperar=False):
        """Arranca una ejecución en segundo plano (o espera a que acabe, para los webhooks que responden al final)."""
        uid = flujo["usuario_id"]
        if self._ocupada(uid):
            print(f"flujo {flujo['id']}: se salta un disparo de {modo} (ya hay {EN_MARCHA_POR_CUENTA} en marcha)", file=sys.stderr, flush=True)
            if esperar:
                raise ErrorApi(429, "Ese flujo está ocupado. Prueba en un momento.")
            return None
        ej = self._empezar(uid, flujo, modo)

        def trabajo():
            try:
                estado, error = ej.correr(nodo["id"], elementos)
            except motor.ErrorFlujo as e:
                estado, error = "error", str(e)
            except Exception as e:  # noqa: BLE001
                estado, error = "error", f"Fallo inesperado: {e}"
            self._terminar(uid, ej, estado, error)
            if estado == "error" and modo != "fallo":
                self._al_fallar(flujo, ej, error)
            return ej, estado, error
        if esperar:
            return trabajo()
        self.trabajadores.submit(trabajo)
        return ej

    def _al_fallar(self, flujo, ej, error):
        """Un flujo que arranca solo ha fallado: avisa en el ordenador y/o lanza el flujo de errores, según sus ajustes."""
        ajustes = (flujo.get("definicion") or {}).get("ajustes") or {}
        uid = flujo["usuario_id"]
        fallo = {"flujo": {"id": flujo["id"], "nombre": flujo["nombre"]}, "ejecucion": ej.id, "modo": ej.modo,
                 "nodo": ej.nodo_fallido, "error": error, "momento": ahora(), "enlace": f"/flujo/{flujo['id']}"}
        if ajustes.get("avisar_equipo"):
            def avisar():
                falso = SimpleNamespace(flujo_nombre=flujo["nombre"], parar=False)
                texto = f"{ej.nodo_fallido}: {error}" if ej.nodo_fallido and not str(error).startswith("«") else error
                try:
                    Entorno(self, uid).serena(ajustes["avisar_equipo"], "escritorio.aviso",
                                              {"titulo": f"«{flujo['nombre']}» ha fallado", "texto": str(texto)[:300]}, falso)
                except ErrorNodo as e:
                    print(f"aviso de fallo del flujo {flujo['id']}: {e}", file=sys.stderr, flush=True)
            self.trabajadores.submit(avisar)
        destino = ajustes.get("flujo_errores")
        if destino and int(destino) != flujo["id"]:
            with self.bd.conexion("flujo de errores") as con:
                f = con.una("buscar flujos donde id = ? y usuario_id = ? mostrar id, usuario_id, nombre, definicion", [int(destino), uid])
            if f:
                f["definicion"] = json.loads(f["definicion"])
                nodo = next((n for n in f["definicion"].get("nodos", []) if n["tipo"] == "fallo" and not n.get("desactivado")), None)
                if nodo:
                    self.lanzar(f, nodo, [fallo], "fallo")

    def disparadores_activos(self):
        with self.bd.conexion("planificador") as con:
            filas = con.consultar("buscar flujos donde activo = verdadero mostrar id, usuario_id, nombre, definicion")
        for f in filas:
            f["definicion"] = json.loads(f["definicion"])
            for n in f["definicion"].get("nodos", []):
                if NODOS.get(n["tipo"], {}).get("disparador") in ("horario", "intervalo", "sondeo") and not n.get("desactivado"):
                    yield f, n

    def sondear(self, flujo, nodo):
        """Mira si hay algo nuevo desde la última vez; si lo hay, lanza el flujo con ello."""
        uid, p = flujo["usuario_id"], nodo.get("params") or {}
        entorno = Entorno(self, uid)
        with self.bd.conexion("sondeo") as con:
            v = con.valor("buscar sondeos donde flujo_id = ? y nodo = ? mostrar valor", [flujo["id"], nodo["id"]])
        estado = json.loads(v) if v else None
        nuevos, siguiente = [], estado
        try:
            if nodo["tipo"] == "sforms_respuesta":
                from .nodos.apps import sforms_respuestas
                falso = SimpleNamespace(credencial=entorno.credencial, ej=SimpleNamespace())
                respuestas = sforms_respuestas(falso, p.get("credencial"), int(p.get("formulario") or 0))
                maximo = max((int(r["id"]) for r in respuestas if str(r.get("id", "")).isdigit()), default=0)
                if estado is not None:
                    nuevos = [r for r in respuestas if int(r.get("id") or 0) > int(estado)]
                siguiente = maximo if estado is None else max(maximo, int(estado))
            else:
                equipo = int(p.get("equipo") or 0)
                if not self.puente.conectado(equipo):
                    return
                ej = SimpleNamespace(flujo_nombre=flujo["nombre"], parar=False)
                r = entorno.serena(equipo, "archivos.buscar", {"carpeta": p.get("carpeta") or "~/Descargas",
                                                               "patron": p.get("patron") or "*", "recursivo": False, "limite": 500}, ej)
                archivos = r.get("archivos") or []
                rutas = [a.get("ruta") for a in archivos if a.get("ruta")]
                if estado is not None:
                    vistos = set(estado)
                    nuevos = [a for a in archivos if a.get("ruta") not in vistos]
                siguiente = rutas[-2000:]
        except (ErrorNodo, ValueError) as e:
            print(f"sondeo del flujo {flujo['id']}: {e}", file=sys.stderr, flush=True)
            return
        if siguiente != estado:
            with self.bd.conexion("sondeo") as con:
                con.ejecutar("insertar o actualizar en sondeos { flujo_id: ?, nodo: ?, valor: ? }",
                             [flujo["id"], nodo["id"], json.dumps(siguiente, ensure_ascii=False)])
        if nuevos:
            self.lanzar(flujo, nodo, nuevos[:100], "sondeo")

    def webhook(self, gancho, ruta, metodo, cuerpo, consulta, cabeceras, ip):
        if not self.limite_webhook.permitir(f"{gancho}:{ip}"):
            raise ErrorApi(429, "Demasiadas llamadas seguidas.")
        with self.bd.conexion("webhook") as con:
            f = con.una("buscar flujos donde gancho = ? mostrar id, usuario_id, nombre, definicion, activo", [gancho])
        if not f or not f["activo"]:
            raise ErrorApi(404, "No hay ningún flujo activo en esa dirección.")
        f["definicion"] = json.loads(f["definicion"])
        nodo = next((n for n in f["definicion"].get("nodos", []) if n["tipo"] == "webhook" and not n.get("desactivado")
                     and str((n.get("params") or {}).get("ruta") or "entrada") == ruta), None)
        if not nodo:
            raise ErrorApi(404, "No hay ningún flujo activo en esa dirección.")
        p = nodo.get("params") or {}
        esperado = str(p.get("metodo") or "POST")
        if esperado != "cualquiera" and esperado != metodo:
            raise ErrorApi(405, f"Este webhook espera {esperado}.")
        clave = str(p.get("clave") or "")
        if clave and not secrets.compare_digest(clave, str(cabeceras.get("X-Clave") or "")):
            raise ErrorApi(401, "Falta la clave (cabecera X-Clave) o no es la buena.")
        elemento = {"cuerpo": cuerpo, "consulta": consulta, "metodo": metodo,
                    "cabeceras": {k: v for k, v in cabeceras.items() if k.lower() in ("content-type", "user-agent")}}
        if p.get("responder") == "al_terminar":
            ej, estado, error = self.lanzar(f, nodo, [elemento], "webhook", esperar=True)
            if estado != "bien":
                return 500, {"error": error or "El flujo ha fallado."}
            if ej.respuesta_webhook:
                return ej.respuesta_webhook["estado"], ej.respuesta_webhook["cuerpo"]
            salida = ej.ultima_salida()
            return 200, salida[0] if len(salida) == 1 else salida
        ej = self.lanzar(f, nodo, [elemento], "webhook")
        if ej is None:
            raise ErrorApi(429, "Ese flujo está ocupado. Prueba en un momento.")
        return 202, {"ok": True, "ejecucion": ej.id}

    # ═══ chat ══════════════════════════════════════════════════════════

    def _nodo_chat(self, f, definicion=None):
        definicion = definicion or f["definicion"]
        nodo = next((n for n in definicion.get("nodos", []) if n["tipo"] == "chat_mensaje" and not n.get("desactivado")), None)
        if not nodo:
            raise ErrorApi(400, f"«{f['nombre']}» no tiene el disparador «Chat».")
        return nodo

    @staticmethod
    def _sesion(texto):
        return SESION_CHAT.sub("", str(texto or ""))[:40] or "general"

    def conversacion(self, yo, fid, sesion):
        with self.bd.conexion("chat") as con:
            f = self._flujo(con, yo, fid)
            nodo = self._nodo_chat(f)
            filas = con.consultar("""buscar mensajes donde flujo_id = ? y sesion = ? ordenar id desc limite 100
                                     mostrar id, rol, texto, pasos, ejecucion, creado_en""", [f["id"], self._sesion(sesion)])
        for m in filas:
            m["pasos"] = json.loads(m["pasos"]) if m.get("pasos") else []
        p = nodo.get("params") or {}
        return {"flujo": {"id": f["id"], "nombre": f["nombre"]}, "mensajes": filas[::-1],
                "bienvenida": p.get("bienvenida") if p.get("bienvenida") is not None else "¡Hola! Soy serena. ¿Qué hago por ti?"}

    def olvidar_conversacion(self, yo, fid, sesion):
        with self.bd.conexion("chat") as con:
            f = self._flujo(con, yo, fid)
            con.ejecutar("borrar de mensajes donde flujo_id = ? y sesion = ?", [f["id"], self._sesion(sesion)])
        return {"ok": True}

    @staticmethod
    def _texto_respuesta(salida):
        """Lo que se enseña en el chat: el campo de texto que traiga el último elemento, o el elemento en JSON."""
        if not salida:
            return "He terminado, pero el flujo no ha devuelto nada."
        item = salida[0]
        for clave in ("respuesta", "texto", "mensaje", "salida", "resultado"):
            if isinstance(item.get(clave), str) and item[clave].strip():
                return item[clave].strip()
        utiles = {k: v for k, v in item.items() if k not in ("historial", "sesion", "pasos")}
        if len(utiles) == 1:
            v = next(iter(utiles.values()))
            return v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, indent=2)
        return json.dumps(utiles if len(salida) == 1 else salida[:20], ensure_ascii=False, indent=2, default=str)[:6000]

    def chatear(self, yo, fid, datos, al_evento):
        mensaje = str(datos.get("mensaje") or "").strip()[:4000]
        if not mensaje:
            raise ErrorApi(400, "El mensaje está vacío.")
        if not self.limite_chat.permitir(yo["id"]):
            raise ErrorApi(429, "Muchos mensajes seguidos. Espera un poco.")
        sesion = self._sesion(datos.get("sesion"))
        with self.bd.conexion("chat") as con:
            f = self._flujo(con, yo, fid)
            definicion = self._definicion_valida(datos["definicion"]) if datos.get("definicion") else f["definicion"]
            nodo = self._nodo_chat(f, definicion)
            try:
                recordar = max(0, min(30, int((nodo.get("params") or {}).get("recordar", 10) or 0)))
            except (TypeError, ValueError):
                recordar = 10
            previos = con.consultar("buscar mensajes donde flujo_id = ? y sesion = ? ordenar id desc limite ? mostrar rol, texto",
                                    [f["id"], sesion, recordar]) if recordar else []
            if self._ocupada(yo["id"]):
                raise ErrorApi(429, f"Ya tienes {EN_MARCHA_POR_CUENTA} ejecuciones en marcha. Espera a que acabe alguna.")
            con.ejecutar("insertar en mensajes { flujo_id: ?, sesion: ?, rol: \"persona\", texto: ?, creado_en: ? }",
                         [f["id"], sesion, mensaje, ahora()])
        flujo = {"id": f["id"], "nombre": f["nombre"], "definicion": definicion}
        ej = self._empezar(yo["id"], flujo, "chat")
        ej.al_evento = al_evento
        al_evento({"tipo": "inicio", "ejecucion": ej.id, "desde": nodo["id"]})
        try:
            estado, error = ej.correr(nodo["id"], [{"mensaje": mensaje, "sesion": sesion, "historial": previos[::-1]}])
        except motor.ErrorFlujo as e:
            estado, error = "error", str(e)
        ms = self._terminar(yo["id"], ej, estado, error)
        salida = ej.ultima_salida() if estado == "bien" else []
        if estado == "bien":
            texto = self._texto_respuesta(salida)
        elif estado == "parada":
            texto = "Lo he dejado a medias: has parado la ejecución."
        else:
            texto = f"No he podido terminarlo. {error}"
        pasos = [{"herramienta": x.get("herramienta"), "ok": x.get("ok")} for x in (salida[0].get("pasos") or [])[:12]
                 if isinstance(x, dict)] if salida and isinstance(salida[0].get("pasos"), list) else []
        with self.bd.conexion("chat") as con:
            mid = con.ejecutar("""insertar en mensajes { flujo_id: ?, sesion: ?, rol: \"serena\", texto: ?, pasos: ?, ejecucion: ?, creado_en: ? }
                                  devolver id""", [f["id"], sesion, texto[:8000], json.dumps(pasos, ensure_ascii=False), ej.id, ahora()]).scalar()
            for v in con.consultar("buscar mensajes donde flujo_id = ? ordenar id desc saltar ? mostrar id", [f["id"], GUARDAR_MENSAJES]):
                con.ejecutar("borrar de mensajes donde id = ?", [v["id"]])
        al_evento({"tipo": "respuesta", "id": mid, "texto": texto, "pasos": pasos, "estado": estado})
        return {"ejecucion": ej.id, "estado": estado, "error": error, "ms": ms}

    # ═══ probar una expresión (vista previa en la ficha) ════════════════

    def probar_expresion(self, yo, datos):
        if not self.limite_expresion.permitir(yo["id"]):
            raise ErrorApi(429, "Demasiadas pruebas seguidas.")
        valor = datos.get("valor")
        if not isinstance(valor, str) or len(valor) > 20_000:
            raise ErrorApi(400, "La expresión tiene que ser un texto (20.000 caracteres como mucho).")
        actual = datos.get("json") if isinstance(datos.get("json"), dict) else {}
        entrada = [x for x in (datos.get("entrada") or [])[:25] if isinstance(x, dict)] or [actual]
        otros = datos.get("nodos") if isinstance(datos.get("nodos"), dict) else {}

        def ver_nodo(nombre):
            r = otros.get(nombre)
            if not isinstance(r, dict):
                raise expresiones.ErrorExpresion(f"nodo(«{nombre}»): no hay datos de ese nodo en la última ejecución")
            items = [x for x in (r.get("items") or []) if isinstance(x, dict)]
            return {"json": items[0] if items else {}, "items": items, "salidas": [items]}
        variables = {"json": actual, "indice": 0, "entrada": entrada, "nodo": ver_nodo,
                     "ejecucion": {"id": 0, "modo": "prueba"}, "flujo": {"id": 0, "nombre": str(datos.get("flujo") or "")}}
        try:
            return {"resultado": motor.limpio(expresiones.resolver(valor, variables))}
        except (expresiones.ErrorExpresion, expresiones.Limite) as e:
            return {"error": str(e)}

    # ═══ ejecuciones ═══════════════════════════════════════════════════

    def ejecuciones(self, yo, fid):
        with self.bd.conexion("ejecuciones") as con:
            self._flujo(con, yo, fid)
            return con.consultar("""buscar ejecuciones donde flujo_id = ? ordenar id desc limite 60
                                    mostrar id, modo, estado, inicio, duracion_ms, error""", [int(fid)])

    def ejecucion(self, yo, eid):
        with self.bd.conexion("ejecución") as con:
            fila = con.una("buscar ejecuciones donde id = ? y usuario_id = ?", [int(eid), yo["id"]])
        if not fila:
            raise ErrorApi(404, "Esa ejecución no existe.")
        fila["datos"] = json.loads(fila["datos"]) if fila.get("datos") else None
        return fila

    def borrar_ejecuciones(self, yo, fid):
        with self.bd.conexion("ejecuciones") as con:
            self._flujo(con, yo, fid)
            con.ejecutar("borrar de ejecuciones donde flujo_id = ? y estado != \"corriendo\"", [int(fid)])
        return {"ok": True}

    # ═══ credenciales ══════════════════════════════════════════════════

    def credenciales(self, yo):
        with self.bd.conexion("credenciales") as con:
            filas = con.consultar("buscar credenciales donde usuario_id = ? ordenar nombre mostrar id, nombre, tipo, datos, creado_en", [yo["id"]])
        salida = []
        for f in filas:
            try:
                datos = self.cofre.abrir(yo["id"], f.pop("datos"))
            except ValueError:
                datos = {}
            tipo = CREDENCIALES.get(f["tipo"], {"campos": []})
            f["visibles"] = {c["nombre"]: datos.get(c["nombre"]) for c in tipo["campos"] if not c.get("secreto")}
            salida.append(f)
        return {"credenciales": salida, "tipos": CREDENCIALES}

    def _datos_credencial(self, tipo, datos, previos=None):
        if tipo not in CREDENCIALES:
            raise ErrorApi(400, "Ese tipo de credencial no existe.")
        limpio = {}
        for c in CREDENCIALES[tipo]["campos"]:
            v = str((datos or {}).get(c["nombre"]) or "").strip()
            if not v and previos and c.get("secreto"):
                v = previos.get(c["nombre"], "")
            if len(v) > 2000:
                raise ErrorApi(400, f"«{c['etiqueta']}» es demasiado largo.", c["nombre"])
            limpio[c["nombre"]] = v or c.get("defecto", "")
        return limpio

    def guardar_credencial(self, yo, datos, cid=None):
        nombre = str(datos.get("nombre") or "").strip()[:80]
        if not nombre:
            raise ErrorApi(400, "Ponle un nombre para reconocerla.", "nombre")
        with self.bd.conexion("credencial") as con:
            if cid:
                fila = con.una("buscar credenciales donde id = ? y usuario_id = ?", [int(cid), yo["id"]])
                if not fila:
                    raise ErrorApi(404, "Esa credencial no existe.")
                previos = self.cofre.abrir(yo["id"], fila["datos"])
                limpio = self._datos_credencial(fila["tipo"], datos.get("datos"), previos)
                con.ejecutar("actualizar credenciales poner nombre = ?, datos = ? donde id = ?",
                             [nombre, self.cofre.cerrar(yo["id"], limpio), fila["id"]])
                return {"id": fila["id"]}
            tipo = str(datos.get("tipo") or "")
            limpio = self._datos_credencial(tipo, datos.get("datos"))
            if con.valor("buscar credenciales donde usuario_id = ? mostrar contar()", [yo["id"]]) >= MAX_CREDENCIALES:
                raise ErrorApi(400, f"Ya tienes {MAX_CREDENCIALES} credenciales.")
            nuevo = con.ejecutar("insertar en credenciales { usuario_id: ?, nombre: ?, tipo: ?, datos: ?, creado_en: ? } devolver id",
                                 [yo["id"], nombre, tipo, self.cofre.cerrar(yo["id"], limpio), ahora()]).scalar()
        return {"id": nuevo}

    def borrar_credencial(self, yo, cid):
        with self.bd.conexion("credencial") as con:
            if not con.ejecutar("borrar de credenciales donde id = ? y usuario_id = ?", [int(cid), yo["id"]]).rowcount:
                raise ErrorApi(404, "Esa credencial no existe.")
        return {"ok": True}

    # ═══ equipos (serena) ══════════════════════════════════════════════

    def equipos(self, yo):
        with self.bd.conexion("equipos") as con:
            filas = con.consultar("""buscar equipos donde usuario_id = ? ordenar creado_en
                                     mostrar id, nombre, sistema, version, creado_en, ultimo_contacto""", [yo["id"]])
        for f in filas:
            f["conectado"] = self.puente.conectado(f["id"])
        return filas

    def codigo_emparejar(self, yo):
        with self.bd.conexion("emparejar") as con:
            if con.valor("buscar equipos donde usuario_id = ? mostrar contar()", [yo["id"]]) >= MAX_EQUIPOS:
                raise ErrorApi(400, f"Ya tienes {MAX_EQUIPOS} ordenadores emparejados: quita alguno primero.")
            con.ejecutar("borrar de emparejamientos donde expira_en < ?", [ahora()])
            con.ejecutar("borrar de emparejamientos donde usuario_id = ?", [yo["id"]])
            while True:
                codigo = f"{secrets.randbelow(1_000_000):06d}"
                if not con.una("buscar emparejamientos donde codigo = ?", [codigo]):
                    break
            caduca = ahora(timedelta(minutes=10))
            con.ejecutar("insertar en emparejamientos { codigo: ?, usuario_id: ?, expira_en: ? }", [codigo, yo["id"], caduca])
        return {"codigo": codigo, "caduca": caduca}

    def emparejar(self, datos, ip):
        """Lo llama serena desde el ordenador con el código que se ve en s8s. Devuelve su token (solo esta vez)."""
        if not self.limite_emparejar.permitir(ip):
            raise ErrorApi(429, "Demasiados intentos. Espera unos minutos.")
        codigo = re.sub(r"\D", "", str(datos.get("codigo") or ""))
        nombre = re.sub(r"\s+", " ", str(datos.get("nombre") or "Mi ordenador")).strip()[:80] or "Mi ordenador"
        with self.bd.conexion("emparejar") as con:
            with con.transaccion():
                fila = con.una("buscar emparejamientos donde codigo = ? y expira_en > ?", [codigo, ahora()])
                if not fila:
                    raise ErrorApi(400, "Ese código no vale o ha caducado. Pide otro en s8s (Ordenadores → Emparejar).")
                con.ejecutar("borrar de emparejamientos donde codigo = ?", [codigo])
                token = "srn_" + secrets.token_urlsafe(32)
                eid = con.ejecutar("""insertar en equipos { usuario_id: ?, nombre: ?, sistema: ?, version: ?, token_hash: ?,
                                      creado_en: ?, ultimo_contacto: ? } devolver id""",
                                   [fila["usuario_id"], nombre, str(datos.get("sistema") or "")[:120], str(datos.get("version") or "")[:20],
                                    seguridad.huella_token(token), ahora(), ahora()]).scalar()
                cuenta = con.una("buscar usuarios donde id = ? mostrar nombre, correo", [fila["usuario_id"]])
        return {"token": token, "equipo": eid, "cuenta": cuenta["nombre"]}

    def equipo_de(self, token):
        if not token or not token.startswith("srn_") or len(token) > 100:
            return None
        with self.bd.conexion("equipo") as con:
            return con.una("buscar equipos donde token_hash = ? mostrar id, usuario_id, nombre", [seguridad.huella_token(token)])

    def tocar_equipo(self, equipo, datos=None):
        with self.bd.conexion("equipo") as con:
            if datos:
                con.ejecutar("actualizar equipos poner ultimo_contacto = ?, sistema = ?, version = ? donde id = ?",
                             [ahora(), str(datos.get("sistema") or "")[:120], str(datos.get("version") or "")[:20], equipo["id"]])
            else:
                con.ejecutar("actualizar equipos poner ultimo_contacto = ? donde id = ?", [ahora(), equipo["id"]])

    def renombrar_equipo(self, yo, eid, datos):
        nombre = re.sub(r"\s+", " ", str(datos.get("nombre") or "")).strip()[:80]
        if not nombre:
            raise ErrorApi(400, "El nombre no puede quedar vacío.", "nombre")
        with self.bd.conexion("equipo") as con:
            con.ejecutar("actualizar equipos poner nombre = ? donde id = ? y usuario_id = ?", [nombre, int(eid), yo["id"]])
        return {"ok": True}

    def quitar_equipo(self, yo, eid):
        with self.bd.conexion("equipo") as con:
            con.ejecutar("borrar de equipos donde id = ? y usuario_id = ?", [int(eid), yo["id"]])
        self.puente.olvidar(int(eid))
        return {"ok": True}

    def probar_equipo(self, yo, eid):
        ej = SimpleNamespace(flujo_nombre="prueba de conexión", parar=False)
        try:
            r = Entorno(self, yo["id"]).serena(int(eid), "sistema.info", {}, ej)
        except ErrorNodo as e:
            raise ErrorApi(409, str(e)) from None
        return {"ok": True, "info": r}

