"""Flujos de ejemplo para empezar (y para que el lienzo vacío no lo esté tanto)."""


def _n(id_, tipo, nombre, x, y, **params):
    return {"id": id_, "tipo": tipo, "nombre": nombre, "x": x, "y": y, "params": params}


def _c(de, a, salida=0, entrada=0):
    return {"de": de, "salida": salida, "a": a, "entrada": entrada}


PLANTILLAS = [
    {
        "id": "vacio", "nombre": "Flujo en blanco", "descripcion": "Solo el disparador manual.",
        "definicion": {"nodos": [_n("n1", "manual", "Al pulsar Ejecutar", 132, 200)], "conexiones": []},
    },
    {
        "id": "descargas", "nombre": "Ordenar mis Descargas",
        "descripcion": "El agente mira tu carpeta de Descargas con serena y la ordena por tipo, preguntándote antes de mover nada.",
        "definicion": {"nodos": [
            _n("n1", "manual", "Al pulsar Ejecutar", 80, 220),
            _n("n2", "agente", "Agente ordenador", 449, 220,
               encargo="Mira qué hay en ~/Descargas y ordénalo: crea subcarpetas Documentos, Imágenes, Comprimidos y Otros, "
                       "y mueve cada archivo a la suya. Al final dime cuántos has movido a cada una.",
               instrucciones="Eres serena, una asistente ordenada y prudente. No borras nada.",
               herramientas=["serena_archivos"], pasos=12),
            _n("n3", "serena", "Aviso de fin", 845, 220, accion="escritorio.aviso", titulo="Descargas ordenadas",
               texto="{{ json.respuesta }}", campo=""),
        ], "conexiones": [_c("n1", "n2"), _c("n2", "n3")]},
    },
    {
        "id": "charla", "nombre": "Habla con serena",
        "descripcion": "Un chat con el agente: le escribes desde el móvil y te contesta mirando tu ordenador, la hora o lo que haga falta.",
        "definicion": {"nodos": [
            _n("n1", "chat_mensaje", "Chat", 80, 220, bienvenida="¡Hola! Soy serena. Pregúntame por tu ordenador, tus archivos o lo que necesites.",
               recordar=10, prueba="¿Cuánta batería le queda al portátil?"),
            _n("n2", "agente", "serena", 449, 220, encargo="{{ json.mensaje }}",
               instrucciones="Eres serena, la asistente personal de quien te escribe. Hablas cercano y breve, "
                             "y usas el ordenador solo cuando hace falta.",
               herramientas=["calculadora", "fecha", "serena_sistema", "serena_archivos", "serena_escritorio"], pasos=6),
        ], "conexiones": [_c("n1", "n2")]},
    },
    {
        "id": "parte", "nombre": "Parte diario del portátil",
        "descripcion": "Cada día laborable a las 9:00 mira la batería, el disco y la memoria, y te lo resume en un aviso.",
        "definicion": {"nodos": [
            _n("n1", "horario", "Laborables 9:00", 80, 220, frecuencia="dias", hora="09:00", dias=["1", "2", "3", "4", "5"]),
            _n("n2", "serena", "Estado del equipo", 423, 220, accion="sistema.info", campo="equipo"),
            _n("n3", "chat", "Resumir", 766, 220,
               prompt="Resume en dos frases, para un aviso, el estado de este ordenador y avisa si algo está mal "
                      "(disco > 90 %, batería < 20 %):\n{{ json.equipo }}",
               sistema="Respondes en español de España, breve y sin listas."),
            _n("n4", "serena", "Aviso", 1109, 220, accion="escritorio.aviso", titulo="Parte del portátil", texto="{{ json.respuesta }}"),
        ], "conexiones": [_c("n1", "n2"), _c("n2", "n3"), _c("n3", "n4")]},
    },
    {
        "id": "formulario", "nombre": "Respuestas de sforms con IA",
        "descripcion": "Cada respuesta nueva de un formulario se clasifica con IA; las urgentes te llegan por correo.",
        "definicion": {"nodos": [
            _n("n1", "sforms_respuesta", "Nueva respuesta", 80, 220),
            _n("n2", "editar", "Texto de la respuesta", 396, 220,
               campos=[{"nombre": "texto", "valor": "{{ json_texto(json) }}"}], mantener=True),
            _n("n3", "clasificar", "¿Es urgente?", 713, 220, texto="{{ json.texto }}",
               categorias=[{"nombre": "Urgente", "descripcion": "una queja, un problema o algo que pide respuesta hoy"},
                           {"nombre": "Normal", "descripcion": "el resto"}]),
            _n("n4", "correo", "Avisarme", 1083, 140, para="", asunto="Respuesta urgente en sforms", texto="{{ json.texto }}"),
            _n("n5", "memoria", "Contar normales", 1083, 320, accion="guardar", clave="ultima_normal", valor="{{ json.id }}"),
        ], "conexiones": [_c("n1", "n2"), _c("n2", "n3"), _c("n3", "n4", 0), _c("n3", "n5", 1)]},
    },
    {
        "id": "api", "nombre": "Mini API con webhook",
        "descripcion": "Recibe un JSON por webhook, calcula con código y responde al momento.",
        "definicion": {"nodos": [
            _n("n1", "webhook", "Webhook", 80, 220, metodo="POST", ruta="iva", responder="al_terminar",
               prueba='{"importe": 120, "tipo": 21}'),
            _n("n2", "codigo", "Calcular IVA", 423, 220, modo="cada", codigo=(
                "base = numero(json.cuerpo.get('importe'), 0)\n"
                "tipo = numero(json.cuerpo.get('tipo'), 21)\n"
                "return {'base': base, 'iva': round(base * tipo / 100, 2), 'total': round(base * (1 + tipo / 100), 2)}\n")),
            _n("n3", "responder", "Responder", 766, 220, estado=200, cuerpo="{{ json }}"),
        ], "conexiones": [_c("n1", "n2"), _c("n2", "n3")]},
    },
]

PLANTILLAS.append({
    "id": "errores", "nombre": "Avisos de fallos",
    "descripcion": "Cuando falla uno de tus flujos activos, te llega un aviso al ordenador con el nodo y el error.",
    "definicion": {"nodos": [
        _n("n1", "fallo", "Cuando falla un flujo", 80, 220),
        _n("n2", "serena", "Aviso", 449, 220, accion="escritorio.aviso", titulo="«{{ json.flujo.nombre }}» ha fallado",
           texto="{{ json.nodo }}: {{ json.error }}", campo=""),
    ], "conexiones": [_c("n1", "n2")]},
})


def plantilla(pid):
    return next((p for p in PLANTILLAS if p["id"] == pid), PLANTILLAS[0])
