"""Un Ollama de mentira para las pruebas de los nodos de IA: solo /api/chat, sin modelo.

- Con «tools» y sin resultados de herramientas todavía: pide la calculadora con 2 + 3 * 4.
- Con «tools» y con el resultado ya en la conversación: contesta «Sale <resultado>.».
- Con «format» (un esquema JSON): rellena el esquema; en un «enum» elige la primera opción que
  aparezca en el texto del usuario, o la última («ninguna»).
- Sin nada más: devuelve «Eco: <último mensaje>».
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def rellenar(esquema, texto):
    tipo = esquema.get("type")
    if "enum" in esquema:
        return next((o for o in esquema["enum"] if o.lower() in texto.lower()), esquema["enum"][-1])
    if tipo == "object":
        return {k: rellenar(v, texto) for k, v in (esquema.get("properties") or {}).items()}
    if tipo in ("number", "integer"):
        return 31
    if tipo == "boolean":
        return True
    if tipo == "array":
        return []
    return "Ana"


class Manejador(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        cuerpo = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.llamadas.append(cuerpo)
        mensajes = cuerpo.get("messages") or []
        ultimo = mensajes[-1]["content"] if mensajes else ""
        if cuerpo.get("tools"):
            herramienta = [m for m in mensajes if m.get("role") == "tool"]
            if not herramienta:
                mensaje = {"role": "assistant", "content": "", "tool_calls": [
                    {"function": {"name": "calculadora", "arguments": {"expresion": "2 + 3 * 4"}}}]}
            else:
                resultado = json.loads(herramienta[-1]["content"]).get("resultado")
                mensaje = {"role": "assistant", "content": f"Sale {resultado}."}
        elif cuerpo.get("format"):
            usuario = " ".join(m["content"] for m in mensajes if m.get("role") == "user").split("Texto:")[-1]
            mensaje = {"role": "assistant", "content": json.dumps(rellenar(cuerpo["format"], usuario), ensure_ascii=False)}
        else:
            mensaje = {"role": "assistant", "content": f"Eco: {ultimo}"}
        datos = json.dumps({"message": mensaje, "done": True, "prompt_eval_count": 10, "eval_count": 5}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(datos)))
        self.end_headers()
        self.wfile.write(datos)


def arrancar(puerto=0):
    servidor = ThreadingHTTPServer(("127.0.0.1", puerto), Manejador)
    servidor.llamadas = []
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    return servidor
