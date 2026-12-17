"""Pruebas de punta a punta de s8s: la API, el motor, el intérprete, los webhooks y serena.

    python3 -m unittest discover -s pruebas -t .

No usan Ollama de verdad (hay uno falso en pruebas/ollama_falso.py) ni tocan nada fuera de una
carpeta temporal: serena trabaja en un HOME inventado.
"""

import http.cookiejar
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from pruebas import ollama_falso

OLLAMA = ollama_falso.arrancar()
os.environ["S8S_OLLAMA"] = f"http://127.0.0.1:{OLLAMA.server_address[1]}"
os.environ.setdefault("S8S_ITERACIONES", "1000")
os.environ["S8S_SILENCIO"] = "1"

import servidor  # noqa: E402
from api import expresiones  # noqa: E402
from api.expresiones import ErrorExpresion, Interprete, Limite, ejecutar_codigo, resolver  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent


class Cliente:
    def __init__(self, base):
        self.base = base
        self.abridor = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def pedir(self, metodo, ruta, datos=None, cabeceras=None, cabecera=True):
        cab = {"Content-Type": "application/json", **(cabeceras or {})}
        if cabecera:
            cab["X-S8s"] = "1"
        cuerpo = json.dumps(datos).encode() if datos is not None else None
        pet = urllib.request.Request(self.base + ruta, cuerpo, cab, method=metodo)
        try:
            with self.abridor.open(pet, timeout=60) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def api(self, metodo, ruta, datos=None, **kw):
        estado, cuerpo = self.pedir(metodo, ruta, datos, **kw)
        return estado, json.loads(cuerpo)

    def ok(self, metodo, ruta, datos=None):
        estado, cuerpo = self.api(metodo, ruta, datos)
        assert estado == 200, (estado, cuerpo)
        return cuerpo

    def ejecutar(self, fid, definicion, elementos=None):
        """Ejecuta en el editor y devuelve (eventos, ejecución guardada)."""
        estado, cuerpo = self.pedir("POST", f"/api/flujos/{fid}/ejecutar", {"definicion": definicion, "elementos": elementos})
        assert estado == 200, cuerpo
        eventos = [json.loads(l) for l in cuerpo.decode().splitlines() if l.strip()]
        fin = eventos[-1]
        return eventos, self.ok("GET", f"/api/ejecuciones/{fin['ejecucion']}")


def nodo(id_, tipo, nombre=None, **params):
    return {"id": id_, "tipo": tipo, "nombre": nombre or id_, "x": 0, "y": 0, "params": params}


def muestra(ejecucion, nid, salida=0):
    return ejecucion["datos"]["nodos"][nid]["salidas"][salida]["muestra"]


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="s8s-pruebas-")
        cls.srv, cls.app, cls.bd = servidor.crear_servidor(Path(cls.tmp) / "datos", puerto=0)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def cuenta(self, correo):
        self.app.limite_registro.__init__(3, 3600)  # todas las cuentas de prueba salen de 127.0.0.1
        c = Cliente(self.base)
        estado, r = c.api("POST", "/api/registro", {"nombre": "Prueba", "correo": correo, "contrasena": "contraseña-larga"})
        self.assertEqual(estado, 200, r)
        return c


class Interprete_(unittest.TestCase):
    ctx = {"json": {"nombre": "Ana", "edad": 31, "tags": ["a", "b"]}}

    def test_expresiones(self):
        self.assertEqual(resolver("Hola {{ json.nombre.upper() }}, {{ json.edad + 1 }}", self.ctx), "Hola ANA, 32")
        self.assertEqual(resolver("{{ json.tags }}", self.ctx), ["a", "b"])
        self.assertEqual(resolver("{{ [t * 2 for t in json.tags if t != 'b'] }}", self.ctx), ["aa"])

    def test_codigo(self):
        resultado, impreso = ejecutar_codigo(
            "def doble(x, y=2):\n    return x * y\n"
            "r = []\nfor i in range(5):\n    if i == 3:\n        continue\n    r.append(doble(i))\n"
            "try:\n    1 / 0\nexcept ZeroDivisionError as e:\n    print('pillado')\n"
            "return {'r': r, 'n': numero('1.234,5')}", {})
        self.assertEqual(resultado, {"r": [0, 2, 4, 8], "n": 1234.5})
        self.assertIn("pillado", impreso)

    def test_nada_peligroso(self):
        for mala in ["().__class__", "''.format", "''.join.__self__", "'a' * 10**8", "2 ** 10 ** 9",
                     "[i for i in range(10**7)]", "open('x')", "__import__('os')", "type(1)",
                     "(lambda: 1).__globals__", "'%s' % 1", "getattr(1, 'x')", "f'{1:>100000000}'"]:
            with self.subTest(mala=mala), self.assertRaises((ErrorExpresion, Limite)):
                Interprete(self.ctx).expresion(mala)

    def test_limites_que_no_se_pueden_capturar(self):
        with self.assertRaises(Limite):
            ejecutar_codigo("while True:\n    pass", {}, max_pasos=100_000)
        with self.assertRaises(Limite):
            ejecutar_codigo("def f(n):\n    return f(n + 1)\nreturn f(0)", {})
        with self.assertRaises(Limite):
            ejecutar_codigo("try:\n    while True:\n        pass\nexcept Exception:\n    return 1", {}, max_pasos=10_000)


class Cuentas(Base):
    def test_registro_entrada_y_cabecera(self):
        c = self.cuenta("ana@ejemplo.es")
        yo = c.ok("GET", "/api/yo")
        self.assertEqual(yo["usuario"]["correo"], "ana@ejemplo.es")
        # sin la cabecera X-S8s no se cambia nada (CSRF)
        estado, _ = c.pedir("POST", "/api/flujos", {"plantilla": "vacio"}, cabecera=False)
        self.assertEqual(estado, 403)
        # la cuenta nueva trae el flujo de ejemplo de serena
        self.assertIn("Ordenar mis Descargas", [f["nombre"] for f in c.ok("GET", "/api/flujos")["flujos"]])
        otra = Cliente(self.base)
        estado, _ = otra.api("POST", "/api/entrar", {"correo": "ana@ejemplo.es", "contrasena": "otra-cualquiera"})
        self.assertEqual(estado, 401)
        estado, _ = otra.api("POST", "/api/entrar", {"correo": "ana@ejemplo.es", "contrasena": "contraseña-larga"})
        self.assertEqual(estado, 200)

    def test_cada_cuenta_ve_lo_suyo(self):
        a, b = self.cuenta("a@ejemplo.es"), self.cuenta("b@ejemplo.es")
        fid = a.ok("POST", "/api/flujos", {"plantilla": "vacio"})["id"]
        for metodo in ("GET", "DELETE"):
            estado, _ = b.api(metodo, f"/api/flujos/{fid}")
            self.assertEqual(estado, 404)
        cred = a.ok("POST", "/api/credenciales", {"nombre": "Mi SBD", "tipo": "sbd", "datos": {"servidor": "https://sbd.ejemplo.es", "clave": "sbd_secreta"}})
        self.assertNotIn("sbd_secreta", json.dumps(a.ok("GET", "/api/credenciales")))
        self.assertEqual(b.ok("GET", "/api/credenciales")["credenciales"], [])
        estado, _ = b.api("DELETE", f"/api/credenciales/{cred['id']}")
        self.assertEqual(estado, 404)
        # el secreto se guarda cifrado en la base
        self.assertNotIn(b"sbd_secreta", b"".join(p.read_bytes() for p in Path(self.tmp).rglob("*") if p.is_file()))


class Motor(Base):
    def test_ramas_combinar_y_codigo(self):
        c = self.cuenta("motor@ejemplo.es")
        fid = c.ok("POST", "/api/flujos", {"plantilla": "vacio"})["id"]
        d = {"nodos": [
            nodo("a", "manual", "Inicio", prueba='[{"n": 1, "t": "x"}, {"n": 5, "t": "y"}, {"n": 9, "t": "x"}]'),
            nodo("b", "si", "Grande", condiciones=[{"valor": "{{ json.n }}", "operador": "mayor", "comparar": "3"}]),
            nodo("c", "editar", "Marca", campos=[{"nombre": "etiqueta", "valor": "grande-{{ json.t }}"}]),
            nodo("d", "switch", "Tipo", reglas=[{"nombre": "X", "valor": "{{ json.t }}", "operador": "igual", "comparar": "x"}]),
            nodo("e", "combinar", "Junta", modo="anadir"),
            nodo("f", "agregar", "Suma", modo="resumen", campo="n", operacion="suma"),
            nodo("g", "codigo", "Cod", codigo="return [{'total': nodo('Suma').json.suma_n, 'items': len(items)}]")],
            "conexiones": [{"de": "a", "a": "b"}, {"de": "b", "a": "c"}, {"de": "a", "a": "d"}, {"de": "c", "a": "e"},
                           {"de": "d", "salida": 1, "a": "e", "entrada": 1}, {"de": "e", "a": "f"}, {"de": "f", "a": "g"}]}
        eventos, e = c.ejecutar(fid, d)
        self.assertEqual(e["estado"], "bien")
        # 5 y 9 son grandes (c); «y» no es x (d → Otro); juntos: 5 + 9 + 5 = 19
        self.assertEqual(muestra(e, "g"), [{"total": 19, "items": 1}])
        self.assertIn("nodo_inicio", {ev["tipo"] for ev in eventos})

    def test_ciclos_y_fallos(self):
        c = self.cuenta("ciclos@ejemplo.es")
        fid = c.ok("POST", "/api/flujos", {"plantilla": "vacio"})["id"]
        ciclo = {"nodos": [nodo("a", "manual"), nodo("b", "codigo", codigo="return items"), nodo("c", "codigo", codigo="return items")],
                 "conexiones": [{"de": "a", "a": "b"}, {"de": "b", "a": "c"}, {"de": "c", "a": "b"}]}
        estado, _ = c.api("PUT", f"/api/flujos/{fid}", {"definicion": ciclo})
        self.assertEqual(estado, 400)
        falla = {"nodos": [nodo("a", "manual"), {**nodo("b", "codigo", codigo="return 1 / 0"), "seguir_si_falla": True},
                           nodo("c", "codigo", codigo="return [{'visto': len(items)}]")],
                 "conexiones": [{"de": "a", "a": "b"}, {"de": "b", "a": "c"}]}
        _, e = c.ejecutar(fid, falla)
        self.assertEqual(e["estado"], "bien")
        self.assertEqual(muestra(e, "c"), [{"visto": 1}])

    def test_webhook_de_la_plantilla(self):
        c = self.cuenta("webhook@ejemplo.es")
        fid = c.ok("POST", "/api/flujos", {"plantilla": "api"})["id"]
        f = c.ok("GET", f"/api/flujos/{fid}")
        c.ok("POST", f"/api/flujos/{fid}/activo", {"activo": True})
        pet = urllib.request.Request(f"{self.base}/w/{f['gancho']}/iva", json.dumps({"importe": "1.000,50", "tipo": 10}).encode(),
                                     {"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(pet, timeout=30) as r:
            self.assertEqual(json.load(r), {"base": 1000.5, "iva": 100.05, "total": 1100.55})
        # un gancho que no existe o un flujo en pausa no responden
        c.ok("POST", f"/api/flujos/{fid}/activo", {"activo": False})
        with self.assertRaises(urllib.error.HTTPError) as error:
            urllib.request.urlopen(pet, timeout=30)
        self.assertEqual(error.exception.code, 404)

    def test_http_no_llega_a_la_red_local(self):
        c = self.cuenta("ssrf@ejemplo.es")
        fid = c.ok("POST", "/api/flujos", {"plantilla": "vacio"})["id"]
        for url in (f"{self.base}/api/estado", "http://169.254.169.254/latest/meta-data/", "http://[::1]:8090/"):
            d = {"nodos": [nodo("a", "manual"), nodo("b", "http", metodo="GET", url=url)], "conexiones": [{"de": "a", "a": "b"}]}
            with self.subTest(url=url):
                _, e = c.ejecutar(fid, d)
                self.assertEqual(e["estado"], "error")


class Mejoras(Base):
    def test_datos_fijados_y_ejecutar_hasta_un_nodo(self):
        c = self.cuenta("fijar@ejemplo.es")
        fid = c.ok("POST", "/api/flujos", {"plantilla": "vacio"})["id"]
        d = {"nodos": [nodo("a", "manual", "Inicio", prueba='{"n": 1}'),
                       nodo("b", "codigo", "Caro", codigo="print('he corrido')\nreturn [{'n': json.n * 10}]", modo="cada"),
                       nodo("c", "codigo", "Suma", codigo="return [{'n': json.n + 1}]", modo="cada")],
             "conexiones": [{"de": "a", "a": "b"}, {"de": "b", "a": "c"}]}
        # hasta «Caro»: no llega a «Suma»
        estado, cuerpo = c.pedir("POST", f"/api/flujos/{fid}/ejecutar", {"definicion": d, "hasta": "b"})
        fin = json.loads(cuerpo.decode().splitlines()[-1])
        e = c.ok("GET", f"/api/ejecuciones/{fin['ejecucion']}")
        self.assertEqual(set(e["datos"]["nodos"]), {"a", "b"})
        self.assertEqual(muestra(e, "b"), [{"n": 10}])
        # con «Caro» fijado, no se vuelve a ejecutar ni él ni lo de antes
        d["nodos"][1]["fijado"] = [[{"n": 7}]]
        estado, cuerpo = c.pedir("POST", f"/api/flujos/{fid}/ejecutar", {"definicion": d, "hasta": "c"})
        fin = json.loads(cuerpo.decode().splitlines()[-1])
        e = c.ok("GET", f"/api/ejecuciones/{fin['ejecucion']}")
        self.assertEqual(set(e["datos"]["nodos"]), {"b", "c"})
        self.assertTrue(e["datos"]["nodos"]["b"]["fijado"])
        self.assertEqual(muestra(e, "c"), [{"n": 8}])
        # lo fijado se guarda con el flujo, pero un flujo activo no lo usa
        c.ok("PUT", f"/api/flujos/{fid}", {"definicion": d})
        self.assertEqual(c.ok("GET", f"/api/flujos/{fid}")["definicion"]["nodos"][1]["fijado"], [[{"n": 7}]])

    def test_subflujos(self):
        c = self.cuenta("sub@ejemplo.es")
        hijo = c.ok("POST", "/api/flujos", {"plantilla": "vacio"})["id"]
        c.ok("PUT", f"/api/flujos/{hijo}", {"nombre": "Doblar", "definicion": {
            "nodos": [nodo("a", "llamada", "Llamada"), nodo("b", "codigo", "Doble", codigo="return [{'n': json.n * 2}]", modo="cada")],
            "conexiones": [{"de": "a", "a": "b"}]}})
        padre = c.ok("POST", "/api/flujos", {"plantilla": "vacio"})["id"]
        d = {"nodos": [nodo("a", "manual", "Inicio", prueba='[{"n": 1}, {"n": 4}]'), nodo("b", "subflujo", "Llama", flujo=hijo, modo="cada")],
             "conexiones": [{"de": "a", "a": "b"}]}
        eventos, e = c.ejecutar(padre, d)
        self.assertEqual(e["estado"], "bien", e["error"])
        self.assertEqual(muestra(e, "b"), [{"n": 2}, {"n": 8}])
        self.assertIn("subflujo", {ev["tipo"] for ev in eventos})
        self.assertEqual([x["modo"] for x in c.ok("GET", f"/api/flujos/{hijo}/ejecuciones")], ["subflujo", "subflujo"])
        # a sí mismo no
        d["nodos"][1]["params"]["flujo"] = padre
        _, e = c.ejecutar(padre, d)
        self.assertEqual(e["estado"], "error")
        self.assertIn("a sí mismo", e["error"])

    def test_versiones(self):
        c = self.cuenta("versiones@ejemplo.es")
        fid = c.ok("POST", "/api/flujos", {"plantilla": "api"})["id"]
        original = c.ok("GET", f"/api/flujos/{fid}")["definicion"]
        c.ok("PUT", f"/api/flujos/{fid}", {"definicion": original, "version": True})
        cambiado = {**original, "nodos": original["nodos"][:1], "conexiones": [],
                    "notas": [{"id": "x", "x": 10, "y": 20, "texto": "Hay que revisar esto", "color": "lila"}]}
        c.ok("PUT", f"/api/flujos/{fid}", {"definicion": cambiado, "version": True})
        guardado = c.ok("GET", f"/api/flujos/{fid}")["definicion"]
        self.assertEqual(guardado["notas"][0]["texto"], "Hay que revisar esto")
        # un guardado automático a los pocos minutos no hace versión nueva
        guardado["notas"][0]["texto"] = "Revisado"
        c.ok("PUT", f"/api/flujos/{fid}", {"definicion": guardado})
        versiones = c.ok("GET", f"/api/flujos/{fid}/versiones")
        self.assertEqual([len(v["nodos"]) for v in versiones], [1, 3])
        r = c.ok("POST", f"/api/flujos/{fid}/versiones/{versiones[1]['id']}/restaurar")
        self.assertEqual(len(r["definicion"]["nodos"]), 3)
        self.assertEqual(c.ok("GET", f"/api/flujos/{fid}/versiones")[0]["motivo"], "Antes de restaurar")
        otra = self.cuenta("versiones2@ejemplo.es")
        estado, _ = otra.api("POST", f"/api/flujos/{fid}/versiones/{versiones[1]['id']}/restaurar")
        self.assertEqual(estado, 404)

    def test_flujo_de_errores(self):
        c = self.cuenta("fallos@ejemplo.es")
        errores = c.ok("POST", "/api/flujos", {"plantilla": "vacio"})["id"]
        c.ok("PUT", f"/api/flujos/{errores}", {"definicion": {
            "nodos": [nodo("a", "fallo", "Fallo"), nodo("b", "memoria", "Apunta", accion="guardar", clave="ultimo", valor="{{ json }}")],
            "conexiones": [{"de": "a", "a": "b"}]}})
        roto = c.ok("POST", "/api/flujos", {"plantilla": "vacio"})["id"]
        c.ok("PUT", f"/api/flujos/{roto}", {"nombre": "Roto", "definicion": {
            "nodos": [nodo("a", "webhook", "Webhook", ruta="roto"), nodo("b", "error", "Se rompe", mensaje="No cuadra")],
            "conexiones": [{"de": "a", "a": "b"}], "ajustes": {"flujo_errores": errores}}})
        c.ok("POST", f"/api/flujos/{roto}/activo", {"activo": True})
        gancho = c.ok("GET", f"/api/flujos/{roto}")["gancho"]
        pet = urllib.request.Request(f"{self.base}/w/{gancho}/roto", b"{}", {"Content-Type": "application/json"}, method="POST")
        urllib.request.urlopen(pet, timeout=10).read()
        for _ in range(50):
            hechas = c.ok("GET", f"/api/flujos/{errores}/ejecuciones")
            if hechas and hechas[0]["estado"] != "corriendo":
                break
            time.sleep(0.1)
        self.assertEqual([(x["modo"], x["estado"]) for x in hechas], [("fallo", "bien")])
        e = c.ok("GET", f"/api/ejecuciones/{hechas[0]['id']}")
        recibido = muestra(e, "a")[0]
        self.assertEqual((recibido["flujo"]["nombre"], recibido["nodo"]), ("Roto", "Se rompe"))
        self.assertIn("No cuadra", recibido["error"])

    def test_probar_expresiones(self):
        c = self.cuenta("expr@ejemplo.es")
        r = c.ok("POST", "/api/expresion", {"valor": "Hola {{ json.nombre.upper() }}, {{ nodo('Otro').json.n + 1 }}",
                                             "json": {"nombre": "Ana"}, "nodos": {"Otro": {"items": [{"n": 41}]}}})
        self.assertEqual(r, {"resultado": "Hola ANA, 42"})
        self.assertIn("error", c.ok("POST", "/api/expresion", {"valor": "{{ ().__class__ }}"}))


class IA(Base):
    def test_chat_clasificar_extraer_y_agente(self):
        c = self.cuenta("ia@ejemplo.es")
        fid = c.ok("POST", "/api/flujos", {"plantilla": "vacio"})["id"]
        d = {"nodos": [
            nodo("a", "manual", prueba='[{"texto": "Es urgente, se ha caído la web"}, {"texto": "Una duda sin prisa"}]'),
            nodo("b", "chat", prompt="{{ json.texto }}"),
            nodo("c", "clasificar", texto="{{ json.texto }}", categorias=[{"nombre": "urgente", "descripcion": "hoy"}]),
            nodo("d", "extraer", texto="{{ json.texto }}", campos=[{"nombre": "nombre", "tipo": "texto"}, {"nombre": "edad", "tipo": "numero"}]),
            nodo("e", "agente", encargo="¿Cuánto es 2 + 3 * 4?", herramientas=["calculadora"])],
            "conexiones": [{"de": "a", "a": "b"}, {"de": "a", "a": "c"}, {"de": "a", "a": "d"}, {"de": "a", "a": "e"}]}
        eventos, e = c.ejecutar(fid, d)
        self.assertEqual(e["estado"], "bien", e["datos"])
        self.assertEqual(muestra(e, "b")[0]["respuesta"], "Eco: Es urgente, se ha caído la web")
        self.assertEqual([x["texto"] for x in muestra(e, "c", 0)], ["Es urgente, se ha caído la web"])
        self.assertEqual([x["texto"] for x in muestra(e, "c", 1)], ["Una duda sin prisa"])
        self.assertEqual(muestra(e, "d")[0]["datos"], {"nombre": "Ana", "edad": 31})
        agente = muestra(e, "e")[0]
        self.assertEqual(agente["respuesta"], "Sale 14.")
        self.assertEqual(agente["pasos"][0]["herramienta"], "calculadora")
        self.assertIn("agente", {ev["tipo"] for ev in eventos})
        # nunca el 14b
        self.assertTrue(all(ll["model"] == "qwen2.5:7b" for ll in OLLAMA.llamadas))

    def test_chat_con_memoria_de_la_conversacion(self):
        c = self.cuenta("charla@ejemplo.es")
        fid = c.ok("POST", "/api/flujos", {"plantilla": "charla"})["id"]
        f = c.ok("GET", f"/api/flujos/{fid}")
        f["definicion"]["nodos"][1]["params"]["herramientas"] = ["calculadora"]
        c.ok("PUT", f"/api/flujos/{fid}", {"definicion": f["definicion"]})
        self.assertIn("Soy serena", c.ok("GET", f"/api/flujos/{fid}/chat/abc")["bienvenida"])

        def decir(texto):
            estado, cuerpo = c.pedir("POST", f"/api/flujos/{fid}/chat", {"mensaje": texto, "sesion": "abc"})
            self.assertEqual(estado, 200)
            return [json.loads(l) for l in cuerpo.decode().splitlines() if l.strip()]
        eventos = decir("¿Cuánto es 2 + 3 * 4?")
        respuesta = next(ev for ev in eventos if ev["tipo"] == "respuesta")
        self.assertEqual(respuesta["texto"], "Sale 14.")
        self.assertEqual(respuesta["pasos"], [{"herramienta": "calculadora", "ok": True}])
        self.assertEqual(eventos[-1]["estado"], "bien")
        decir("¿Y si le sumo 1?")
        # el segundo mensaje llega al modelo con lo hablado antes
        ultima = [ll for ll in OLLAMA.llamadas if ll.get("tools")][-2]
        self.assertEqual([m["content"] for m in ultima["messages"][1:3]], ["¿Cuánto es 2 + 3 * 4?", "Sale 14."])
        conversacion = c.ok("GET", f"/api/flujos/{fid}/chat/abc")["mensajes"]
        self.assertEqual([m["rol"] for m in conversacion], ["persona", "serena", "persona", "serena"])
        c.ok("DELETE", f"/api/flujos/{fid}/chat/abc")
        self.assertEqual(c.ok("GET", f"/api/flujos/{fid}/chat/abc")["mensajes"], [])
        self.assertTrue(next(x for x in c.ok("GET", "/api/flujos")["flujos"] if x["id"] == fid)["chat"])

    def test_agente_sin_ordenador_sigue_contestando(self):
        # la plantilla tal cual (con herramientas de serena) y ningún ordenador emparejado
        c = self.cuenta("sinpc@ejemplo.es")
        fid = c.ok("POST", "/api/flujos", {"plantilla": "charla"})["id"]
        estado, cuerpo = c.pedir("POST", f"/api/flujos/{fid}/chat", {"mensaje": "¿Cuánto es 2 + 3 * 4?", "sesion": "x"})
        self.assertEqual(estado, 200)
        eventos = [json.loads(l) for l in cuerpo.decode().splitlines() if l.strip()]
        self.assertEqual(next(ev for ev in eventos if ev["tipo"] == "respuesta")["texto"], "Sale 14.")
        llamada = [ll for ll in OLLAMA.llamadas if ll.get("tools")][-1]
        self.assertIn("no puedes usar el ordenador", llamada["messages"][0]["content"])
        self.assertEqual(sorted(t["function"]["name"] for t in llamada["tools"]), ["calculadora", "fecha_hora"])


class Serena(Base):
    """serena de verdad (el script de la bandeja, sin bandeja) contra s8s, en un HOME inventado."""

    def test_emparejar_y_trabajar_con_permisos(self):
        c = self.cuenta("serena@ejemplo.es")
        casa = Path(self.tmp) / "casa"
        (casa / "Descargas").mkdir(parents=True)
        (casa / ".ssh").mkdir()
        (casa / ".ssh" / "id").write_text("secreto")
        (casa / "Descargas" / "nota.txt").write_text("hola desde la nota")
        env = {**os.environ, "HOME": str(casa), "SERENA_CONFIG": str(casa / ".config/serena/ajustes.json"),
               "DISPLAY": "", "WAYLAND_DISPLAY": "", "DBUS_SESSION_BUS_ADDRESS": ""}
        codigo = c.ok("POST", "/api/equipos/codigo")["codigo"]
        r = subprocess.run([sys.executable, str(RAIZ / "serena/serena.py"), "emparejar", self.base, codigo, "--nombre", "Portátil", "--sin-arrancar"],
                           env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        # el código solo vale una vez
        estado, _ = Cliente(self.base).api("POST", "/api/serena/emparejar", {"codigo": codigo, "nombre": "Otro"})
        self.assertNotEqual(estado, 200)
        proceso = subprocess.Popen([sys.executable, str(RAIZ / "serena/serena.py"), "--sin-bandeja"], env=env,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
        try:
            for _ in range(50):
                equipos = c.ok("GET", "/api/equipos")
                if equipos and equipos[0].get("conectado"):
                    break
                time.sleep(0.2)
            eid = equipos[0]["id"]
            fid = c.ok("POST", "/api/flujos", {"plantilla": "vacio"})["id"]
            d = {"nodos": [
                nodo("a", "manual"),
                nodo("b", "serena", equipo=eid, accion="archivos.listar", ruta="~/Descargas", campo=""),
                nodo("c", "serena", equipo=eid, accion="archivos.leer", ruta="{{ json.ruta }}", campo=""),
                {**nodo("e", "serena", equipo=eid, accion="archivos.leer", ruta="~/.ssh/id"), "seguir_si_falla": True},
                {**nodo("f", "serena", equipo=eid, accion="archivos.listar", ruta="/etc"), "seguir_si_falla": True},
                {**nodo("g", "serena", equipo=eid, accion="archivos.borrar", ruta="~/Descargas/nota.txt"), "seguir_si_falla": True}],
                "conexiones": [{"de": "a", "a": "b"}, {"de": "b", "a": "c"}, {"de": "a", "a": "e"}, {"de": "a", "a": "f"}, {"de": "a", "a": "g"}]}
            _, e = c.ejecutar(fid, d)
            self.assertEqual(muestra(e, "c")[0]["texto"], "hola desde la nota")
            texto = json.dumps(e["datos"], ensure_ascii=False)
            self.assertNotIn("secreto", texto)
            for nid in ("e", "f", "g"):
                self.assertIn("error", json.dumps(muestra(e, nid), ensure_ascii=False), nid)
            # borrar pide permiso y sin nadie que conteste no se hace
            self.assertTrue((casa / "Descargas" / "nota.txt").exists())
            # y todo queda en su registro local, con cómo se decidió
            registro = [json.loads(l) for l in (casa / ".config/serena/registro.jsonl").read_text().splitlines()]
            decisiones = {(x["accion"], x["decision"]) for x in registro}
            self.assertLessEqual({("archivos.leer", "sola"), ("archivos.leer", "no permitido"), ("archivos.borrar", "rechazado")}, decisiones)
            self.assertTrue(all(x["flujo"] for x in registro))
            texto = subprocess.run([sys.executable, str(RAIZ / "serena/serena.py"), "registro", "10"], env=env,
                                   capture_output=True, text=True, timeout=30).stdout
            self.assertIn("Mandar a la papelera", texto)
            self.assertIn("Rechazado", texto)
        finally:
            proceso.terminate()
            proceso.wait(10)

    def test_emparejar_la_pone_en_marcha_una_sola_vez(self):
        c = self.cuenta("arranque@ejemplo.es")
        casa = Path(self.tmp) / "casa-arranque"
        casa.mkdir()
        env = {**os.environ, "HOME": str(casa), "SERENA_CONFIG": str(casa / ".config/serena/ajustes.json"),
               "DISPLAY": "", "WAYLAND_DISPLAY": "", "DBUS_SESSION_BUS_ADDRESS": ""}
        serena = [sys.executable, str(RAIZ / "serena/serena.py")]
        codigo = c.ok("POST", "/api/equipos/codigo")["codigo"]
        r = subprocess.run(serena + ["emparejar", self.base, codigo], env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("se ha puesto en marcha", r.stdout)
        pid = None
        try:
            for _ in range(50):
                equipos = c.ok("GET", "/api/equipos")
                if equipos and equipos[0].get("conectado"):
                    break
                time.sleep(0.2)
            self.assertTrue(equipos[0]["conectado"])
            pid = int((casa / ".config/serena/serena.pid").read_text())
            # probar contesta con el estado del equipo
            self.assertIn("cpu_pct", c.ok("POST", f"/api/equipos/{equipos[0]['id']}/probar")["info"])
            # una segunda serena no arranca
            r = subprocess.run(serena + ["--sin-bandeja"], env=env, capture_output=True, text=True, timeout=30)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("ya está en marcha", r.stderr)
            self.assertTrue(json.loads(subprocess.run(serena + ["estado"], env=env, capture_output=True, text=True,
                                                      timeout=30).stdout)["en_marcha"])
        finally:
            if pid:
                os.kill(pid, 15)


class Estaticos(Base):
    def test_paginas_e_instalador(self):
        for ruta in ("/", "/flujos", "/flujo/3", "/ordenadores", "/css/s8s.css", "/js/app.js", "/favicon.svg"):
            with self.subTest(ruta=ruta), urllib.request.urlopen(self.base + ruta, timeout=10) as r:
                self.assertEqual(r.status, 200)
        with urllib.request.urlopen(self.base + "/serena/instalar.sh", timeout=10) as r:
            instalador = r.read().decode()
        self.assertIn(f'S8S="{self.base}"', instalador)
        self.assertNotIn("__S8S__", instalador)
        for ruta in ("/../servidor.py", "/api/../servidor.py", "/sbd/__init__.py", "/datos/clave.secreta"):
            with self.subTest(ruta=ruta), self.assertRaises(urllib.error.HTTPError):
                urllib.request.urlopen(self.base + ruta, timeout=10)


if __name__ == "__main__":
    unittest.main()
