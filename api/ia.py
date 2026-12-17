"""Cliente de Ollama para los nodos de IA: qwen2.5:7b en el mismo servidor.

Una sola llamada al modelo a la vez (el servidor no tiene GPU y dos a la vez se pisan la memoria):
las demás esperan su turno. Nunca el 14b: deja el servidor sin memoria.
"""

import json
import os
import sys
import threading
import urllib.error
import urllib.request

OLLAMA = os.environ.get("S8S_OLLAMA", "http://127.0.0.1:11434")
MODELO = os.environ.get("S8S_MODELO", "qwen2.5:7b")
# Las mismas opciones que soffice, Recall y RagCore: así Ollama no recarga el modelo al cambiar de app.
CONTEXTO = 6144
VIVO = "15m"
HILOS = int(os.environ.get("S8S_HILOS", "8"))
_turno = threading.Semaphore(1)


class ErrorModelo(Exception):
    pass


def _opciones(**o):
    if HILOS:
        o["num_thread"] = HILOS
    return {"num_ctx": CONTEXTO, **o}


def chat(mensajes, herramientas=None, formato=None, temperatura=0.3, max_tokens=900, cancelado=None):
    """Una respuesta entera: {"content": …, "tool_calls": [...]}."""
    cuerpo = {"model": MODELO, "messages": mensajes, "stream": False, "keep_alive": VIVO,
              "options": _opciones(temperature=temperatura, num_predict=max_tokens)}
    if herramientas:
        cuerpo["tools"] = herramientas
    if formato:
        cuerpo["format"] = formato
    pet = urllib.request.Request(OLLAMA + "/api/chat", json.dumps(cuerpo).encode(), {"Content-Type": "application/json"})
    with _turno:
        if cancelado and cancelado():
            raise ErrorModelo("ejecución parada")
        try:
            with urllib.request.urlopen(pet, timeout=600) as r:
                d = json.load(r)
        except urllib.error.HTTPError as e:
            raise ErrorModelo(f"Ollama ha respondido {e.code}: {e.read()[:200].decode(errors='replace')}") from None
        except (urllib.error.URLError, OSError, ValueError) as e:
            raise ErrorModelo(f"Ollama no responde ({e})") from None
    if d.get("error"):
        raise ErrorModelo(d["error"])
    ns = 1e9
    if not os.environ.get("S8S_SILENCIO"):
            print(f"ollama: lee {d.get('prompt_eval_count', 0)} tokens, escribe {d.get('eval_count', 0)}, "
              f"{d.get('total_duration', 0) / ns:.1f} s", file=sys.stderr, flush=True)
    return d.get("message") or {}


def json_estricto(mensajes, esquema, **kw):
    """Pide un JSON que siga el esquema (Ollama lo obliga) y lo devuelve ya leído."""
    m = chat(mensajes, formato=esquema, **kw)
    try:
        return json.loads(m.get("content") or "{}")
    except ValueError:
        raise ErrorModelo("el modelo no ha devuelto un JSON válido") from None
