"""Prueba de punta a punta en un navegador de verdad (Chromium con Playwright), con el Ollama falso.

    pip install playwright && playwright install chromium
    python3 pruebas/navegador.py [carpeta-capturas]      # por defecto, pruebas/capturas

Arranca s8s en un puerto libre con una base temporal y recorre lo que haría una persona: crear la
cuenta, sacar el flujo «Habla con serena», hablar con él desde el editor y ver el lienzo correr,
el autocompletado y la vista previa de {{ }}, fijar la salida de un nodo y ejecutar solo hasta él,
dejar una nota en el lienzo, guardar una versión y volver a ella, los ajustes del flujo, la página
del chat, Ordenadores, la privacidad y borrar la cuenta con su diálogo. Hace capturas en escritorio
y móvil, en claro y oscuro. Falla (código 1) a la primera comprobación que no se cumpla o si la
consola del navegador tiene errores.

Si ya tienes un Chromium que no es el de esta versión de Playwright: S8S_CHROMIUM=/ruta/al/chrome.
"""

import os
import re
import shutil
import sys
import tempfile
import threading
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from pruebas import ollama_falso  # noqa: E402

OLLAMA = ollama_falso.arrancar()
os.environ["S8S_OLLAMA"] = f"http://127.0.0.1:{OLLAMA.server_address[1]}"
os.environ.setdefault("S8S_ITERACIONES", "1000")
os.environ["S8S_SILENCIO"] = "1"

from playwright.sync_api import expect, sync_playwright  # noqa: E402

import servidor  # noqa: E402

CAPTURAS = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "capturas"
CONTRASENA = "contraseña-larga"


def main():
    CAPTURAS.mkdir(parents=True, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="s8s-navegador-")
    srv, _app, _bd = servidor.crear_servidor(Path(tmp) / "datos", puerto=0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    errores = []
    try:
        with sync_playwright() as pw:
            opciones = {"executable_path": os.environ["S8S_CHROMIUM"]} if os.environ.get("S8S_CHROMIUM") else {}
            nav = pw.chromium.launch(**opciones)
            recorrido(nav, base, errores)
            nav.close()
    finally:
        srv.shutdown()
        srv.server_close()
        OLLAMA.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)
    if errores:
        sys.exit("Errores en la consola del navegador:\n  " + "\n  ".join(errores))
    print(f"Todo bien. Capturas en {CAPTURAS}")


def captura(p, nombre, **kw):
    p.wait_for_timeout(350)  # que terminen las entradas animadas
    p.screenshot(path=str(CAPTURAS / f"{nombre}.png"), **kw)


def escuchar(p, errores):
    p.on("console", lambda m: m.type == "error" and errores.append(f"{p.url}: {m.text}"))
    p.on("pageerror", lambda e: errores.append(f"{p.url}: {e}"))


def paso(texto):
    print(f"· {texto}", flush=True)


def recorrido(nav, base, errores):
    ctx = nav.new_context(viewport={"width": 1440, "height": 900}, locale="es-ES")
    p = ctx.new_page()
    escuchar(p, errores)

    paso("cuenta nueva")
    p.goto(base + "/registro")
    captura(p, "00-registro")
    p.fill('input[name="nombre"]', "Serena Esteve")
    p.fill('input[name="correo"]', "serena@ejemplo.es")
    p.fill('input[name="contrasena"]', CONTRASENA)
    p.click('button[type="submit"]')
    p.wait_for_url("**/flujos")

    paso("el flujo «Habla con serena» desde su plantilla")
    p.get_by_role("button", name="Nuevo flujo").click()
    p.locator("button.plantilla", has_text="Habla con serena").click()
    p.wait_for_url(re.compile(r"/flujo/\d+$"))
    fid = p.url.rsplit("/", 1)[1]
    expect(p.locator(".nodo")).to_have_count(2)
    chat_boton = p.locator(".boton-chat")
    expect(chat_boton).to_be_visible()

    paso("hablar con el flujo desde el editor y verlo correr")
    chat_boton.click()
    panel = p.locator(".chat-panel")
    expect(panel.locator(".msg-saludo")).to_contain_text("Soy serena")
    panel.locator(".chat-entrada").fill("¿Cuánto es 2 + 3 * 4?")
    panel.locator(".chat-entrada").press("Enter")
    respuesta = panel.locator(".msg-serena:not(.escribiendo):not(.msg-saludo)")
    expect(respuesta).to_contain_text("Sale 14", timeout=20000)
    expect(respuesta.locator(".msg-pasos")).to_contain_text("calculadora")
    expect(p.locator(".nodo[data-id='n2']")).to_have_attribute("data-estado", "bien")
    captura(p, "01-editor-chat")
    panel.get_by_role("button", name="Cerrar el chat").click()
    expect(panel).to_have_count(0)

    paso("autocompletado y vista previa de {{ }}")
    p.locator(".nodo[data-id='n2']").click()
    ficha = p.locator(".ficha")
    expect(ficha).to_be_visible()
    campo = ficha.locator(".entrada.expresion").first
    campo.click()
    expect(ficha.locator(".vista-previa").first).to_contain_text("2 + 3 * 4")
    campo.press("End")
    campo.type(" {{ js")
    sugerencias = ficha.locator(".sugerencias")
    expect(sugerencias).to_be_visible()
    expect(sugerencias.locator("li").first).to_contain_text("json")
    captura(p, "02-autocompletado")
    campo.press("Escape")
    campo.fill("{{ json.mensaje }}")
    expect(ficha.locator(".vista-previa").first).not_to_have_class(re.compile(r"\bmal\b"))

    paso("fijar la salida del agente y ejecutar solo hasta él")
    ficha.get_by_role("tab", name=re.compile("Salida")).click()
    ficha.locator(".boton-fijar").click()
    expect(p.locator(".nodo[data-id='n2'] .marca-fijado")).to_be_visible()
    expect(ficha.locator(".aviso-fijado")).to_be_visible()
    llamadas = len(OLLAMA.llamadas)
    ficha.get_by_role("button", name="Ejecutar hasta aquí").click()
    expect(p.locator(".aviso", has_text="Hecho hasta")).to_be_visible(timeout=15000)
    assert len(OLLAMA.llamadas) == llamadas, "un nodo fijado no debe llamar a la IA"
    captura(p, "03-fijado")
    ficha.get_by_role("button", name="Cerrar").first.click()

    paso("una nota en el lienzo")
    p.locator(".lienzo").click(position={"x": 700, "y": 640})
    p.keyboard.press("n")
    area = p.locator(".nota-area")
    expect(area).to_be_focused()
    area.type("Si no sabe algo, que lo diga.")
    area.press("Escape")
    expect(p.locator(".nota-lienzo .nota-texto")).to_have_text("Si no sabe algo, que lo diga.")

    paso("guardar una versión con Ctrl + S y volver a ella")
    p.keyboard.press("Control+s")
    expect(p.locator(".aviso", has_text="Versión guardada")).to_be_visible()
    p.get_by_role("button", name="Ejecuciones y versiones").click()
    historial = p.locator(".historial")
    historial.get_by_role("tab", name="Versiones").click()
    expect(historial.locator(".version").first).to_be_visible()
    captura(p, "04-versiones")
    p.locator(".nota-lienzo").first.click()
    p.keyboard.press("Delete")
    expect(p.locator(".nota-lienzo")).to_have_count(0)
    p.wait_for_timeout(900)  # el guardado automático
    historial.locator(".version").first.click()
    p.get_by_role("button", name="Volver a esta versión").click()
    expect(p.locator(".aviso", has_text="Has vuelto")).to_be_visible()
    expect(p.locator(".nota-lienzo")).to_have_count(1)
    historial.get_by_role("button", name="Cerrar").click()

    paso("ajustes del flujo")
    p.get_by_role("button", name="Ajustes del flujo").click()
    ajustes = p.locator(".ajustes-flujo")
    expect(ajustes).to_contain_text("Si falla cuando arranca solo")
    expect(ajustes.locator("kbd", has_text="Ctrl + S")).to_be_visible()
    captura(p, "05-ajustes")
    ajustes.get_by_role("button", name="Cerrar").click()

    paso("todo sigue ahí al recargar")
    p.wait_for_timeout(900)
    p.reload()
    expect(p.locator(".nota-lienzo")).to_have_count(1)
    expect(p.locator(".nodo[data-id='n2'] .marca-fijado")).to_be_visible()

    paso("la página del chat recuerda la conversación")
    p.goto(f"{base}/chat/{fid}")
    expect(p.locator(".chat-retrato .cara-serena")).to_be_visible()
    expect(p.locator(".chat-mensajes")).to_contain_text("Sale 14")
    captura(p, "06-chat-pagina")

    paso("lista de flujos, Ordenadores y privacidad")
    p.goto(base + "/flujos")
    expect(p.locator(".boton-hablar")).to_be_visible()
    captura(p, "07-flujos")
    p.goto(base + "/ordenadores")
    expect(p.locator(".vacio-serena .cara-serena")).to_be_visible()
    captura(p, "08-ordenadores", full_page=True)

    paso("emparejado pero sin serena en marcha: la tarjeta dice qué hacer y Probar lo explica")
    codigo = p.request.post(base + "/api/equipos/codigo", headers={"X-S8s": "1"}).json()["codigo"]
    r = p.request.post(base + "/api/serena/emparejar", data={"codigo": codigo, "nombre": "Portátil", "sistema": "Ubuntu 24.04"})
    assert r.ok, r.text()
    p.reload()
    expect(p.locator(".conexion")).to_have_text("Sin conexión")
    expect(p.locator(".tarjeta-pista")).to_contain_text("serena no está en marcha")
    antes = len(errores)
    p.get_by_role("button", name="Probar").click()
    expect(p.locator(".aviso", has_text="no está en marcha")).to_be_visible()
    del errores[antes:]  # el 409 de Probar es lo esperado aquí
    captura(p, "08c-ordenador-sin-serena", full_page=True)
    p.goto(base + "/privacidad.html")
    expect(p.locator("h1")).to_have_text("Lo que se guarda, y dónde")
    captura(p, "08b-privacidad", full_page=True)

    paso("móvil y modo oscuro")
    movil = nav.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True,
                            storage_state=ctx.storage_state(), locale="es-ES", color_scheme="dark")
    m = movil.new_page()
    escuchar(m, errores)
    m.goto(f"{base}/chat/{fid}")
    expect(m.locator(".chat-mensajes")).to_contain_text("Sale 14")
    assert m.evaluate("document.documentElement.dataset.tema") == "oscuro", "«como el sistema» debe dejar el tema real"
    assert m.evaluate("document.documentElement.scrollWidth <= innerWidth"), "scroll horizontal en el chat del móvil"
    captura(m, "09-movil-chat")
    m.goto(f"{base}/flujo/{fid}")
    expect(m.locator(".nodo")).to_have_count(2)
    m.locator(".boton-chat").click()
    expect(m.locator(".chat-panel .chat-mensajes")).to_contain_text("Sale 14")
    captura(m, "10-movil-editor-chat")
    m.locator(".chat-panel").get_by_role("button", name="Cerrar el chat").click()
    m.goto(base + "/flujos")
    assert m.evaluate("document.documentElement.scrollWidth <= innerWidth"), "scroll horizontal en la lista del móvil"
    captura(m, "11-movil-flujos", full_page=True)
    movil.close()

    paso("borrar la cuenta con su diálogo")
    p.goto(base + "/cuenta")
    p.get_by_role("button", name="Borrar mi cuenta").click()
    dialogo = p.locator("dialog[open]")
    dialogo.locator('input[type="password"]').fill("no-es-esta")
    antes = len(errores)
    dialogo.get_by_role("button", name="Borrar para siempre").click()
    expect(dialogo.locator(".error-campo")).not_to_be_empty()
    del errores[antes:]  # el 4xx de la contraseña mala es lo esperado
    captura(p, "12-borrar-cuenta")
    dialogo.locator('input[type="password"]').fill(CONTRASENA)
    dialogo.get_by_role("button", name="Borrar para siempre").click()
    p.wait_for_url("**/registro")
    ctx.close()


if __name__ == "__main__":
    main()
