# s8s · flujos y agentes que se ven correr

s8s es un orquestador visual al estilo de n8n. Dibujas un flujo con nodos sobre un lienzo, los unes con cables y, al ejecutarlo, ves cómo pasan los datos de un nodo a otro: una luz recorre cada cable y en cada nodo aparece cuántos elementos han salido. Viene con **serena**, un agente personal que se instala en tu ordenador y hace las tareas que le encargan los flujos: ordenar una carpeta, leer un archivo, lanzar un comando o avisarte en la pantalla.

- **Ejecución de verdad.** Los flujos se ejecutan en el servidor: llaman a APIs, consultan bases de datos, preguntan al modelo y responden a webhooks. Se ven en directo en el lienzo y cada ejecución queda guardada para revisarla después.
- **Se pone en marcha solo.** Al pulsar Ejecutar, al recibir un webhook, a una hora (también con cron), cada cierto tiempo, con cada respuesta nueva de un formulario de sforms o cuando aparece un archivo en una carpeta de tu ordenador.
- **IA en el propio servidor.** qwen2.5:7b con Ollama: preguntar, sacar datos de un texto, clasificar y un nodo Agente que decide qué herramientas usar (calculadora, fecha, leer una web, la memoria del flujo y, si le dejas, serena en tu ordenador).
- **Tus apps.** Nodos para SBD, sforms, scloud, correo por SMTP y cualquier API por HTTP. Las contraseñas y claves se guardan cifradas como credenciales y nunca vuelven al navegador.
- **Expresiones y código.** Cualquier campo admite `{{ json.campo }}`, y el nodo Código ejecuta Python sencillo en un intérprete propio con límites (sin `import`, sin archivos y sin acceso a lo interno de Python).
- **Hablar con tus flujos.** Un flujo que empieza por el disparador Chat se convierte en una conversación con serena, en un panel del editor (mientras ves el flujo correr) o a pantalla completa desde el móvil. Recuerda lo hablado en cada conversación.
- **Probar sin repetir.** Puedes fijar lo que sacó un nodo para que, al probar, no vuelva a llamar a la IA ni a la API, y ejecutar solo hasta el nodo que estás montando.
- **Si algo falla, te enteras.** Cuando un flujo activo falla, serena te avisa en el ordenador o se lanza tu propio flujo de errores con el flujo, el nodo y el error.
- **Flujos dentro de flujos.** El nodo «Ejecutar otro flujo» llama a otro flujo tuyo y sigue con lo que devuelve, para no repetir las mismas piezas.
- **Editor cómodo.** Autocompletado y vista previa en directo dentro de `{{ }}`, colores en el nodo Código, notas adhesivas en el lienzo, historial de versiones para volver atrás, deshacer y rehacer, copiar y pegar nodos, selección con recuadro, paleta con buscador, atajos de teclado, guardado automático, exportar e importar en JSON, modo claro y oscuro, y también en el móvil.

## Los nodos

| Familia | Nodos |
| --- | --- |
| Disparadores | Al pulsar Ejecutar, Chat, Webhook, A una hora, Cada cierto tiempo, Nueva respuesta en sforms, Archivo nuevo en tu ordenador, Al llamarlo desde otro flujo, Cuando falla un flujo |
| Lógica y datos | Si, Según el caso, Filtrar, Editar campos, Código, Combinar, Separar lista, Juntar en uno, Ordenar y limitar, Esperar, Ejecutar otro flujo, Responder al webhook, Parar con error |
| IA y agentes | Preguntar a la IA, Sacar datos de un texto, Clasificar, Memoria, Agente |
| Tus apps | Petición HTTP, SBD, sforms, scloud, Enviar correo |
| serena | 17 acciones en tu ordenador: archivos, comandos, escritorio, portapapeles, capturas y estado del sistema |

Los datos viajan como una lista de elementos (objetos JSON). Cada nodo recibe la lista, hace lo suyo y la pasa por una o varias salidas. «Si», «Según el caso» y «Clasificar» reparten los elementos entre sus salidas, y un nodo al que no llega nada se queda en gris («sin datos») en lugar de fallar.

Mientras escribes dentro de `{{ }}`, el editor te sugiere los campos que llegan de verdad al nodo (de la última ejecución) y debajo ves en directo lo que sale. En las expresiones están `json` (el elemento actual), `indice`, `entrada` (todos los elementos), `nodo('Nombre')` (lo que sacó otro nodo), `flujo` y `ejecucion`, además de funciones como `numero('1.234,50')`, `fecha()`, `ahora()` o `json_leer()`.

## serena

serena es un programa en Python con un icono en la bandeja del escritorio. No abre puertos: llama ella a s8s, espera tareas y devuelve el resultado. Se empareja con tu cuenta con un código de 6 cifras que caduca a los 10 minutos.

Lo que solo lee (listar, buscar y leer archivos, el estado del equipo, el portapapeles) lo hace sola. Lo que cambia algo (escribir, mover, mandar a la papelera, comandos, abrir programas) y las capturas de pantalla te lo pregunta con una ventana, salvo lo que marques como «Permitir siempre». La que decide es serena, en tu ordenador: aunque alguien entrara en tu cuenta de s8s, no podría saltarse esas preguntas. Nunca toca `.ssh`, `.gnupg`, los llaveros ni los perfiles del navegador, y no sale de las carpetas permitidas.

Desde la bandeja se abre su ventana de ajustes: las carpetas en las que puede trabajar, lo que es de confianza y un registro de todo lo que ha hecho (qué, cuándo, para qué flujo y si se lo permitiste). Ese registro se queda en tu ordenador.

Si el agente de un flujo tiene herramientas de serena pero no hay ningún ordenador emparejado, sigue funcionando con el resto y lo dice si le piden algo del ordenador. Con un solo ordenador emparejado no hace falta elegirlo en cada nodo.

La instalación, el emparejamiento y los permisos están explicados en [serena/LEEME.md](serena/LEEME.md).

## Seguridad

- Cuentas con contraseña (PBKDF2-SHA256), sesiones en una cookie `HttpOnly` y `SameSite`, y una cabecera propia obligatoria en todo lo que cambia algo.
- Las credenciales se cifran con AES-256-GCM, atadas a su cuenta.
- El nodo HTTP y los de apps solo llegan a direcciones públicas: resuelven el nombre, comprueban la IP, se conectan a esa misma IP y repiten la comprobación en cada redirección. Así un flujo no puede asomarse a la red interna del servidor.
- Las expresiones y el nodo Código pasan por un intérprete propio: solo las funciones y los métodos permitidos, nada de `__atributos__`, y límites de pasos, tiempo y tamaño que no se pueden capturar con `try`.
- Los webhooks llevan una ruta imposible de adivinar y, si quieres, una clave en la cabecera `X-Clave`.
- Límites por cuenta: 100 flujos, 50 credenciales, 5 ordenadores y 3 ejecuciones a la vez. Cada flujo guarda sus últimas 150 ejecuciones, 50 versiones y 400 mensajes de chat, y una ejecución para a los 15 minutos o a los 5.000 elementos. Un flujo puede llamar a otro hasta 3 niveles, y nunca a sí mismo.
- Qué se guarda y dónde, explicado para quien lo usa: [web/privacidad.html](web/privacidad.html).

## Cómo está hecho

- **Servidor:** Python con la biblioteca estándar (`http.server`) y `cryptography` para AES-GCM. Las ejecuciones se envían en directo como NDJSON.
- **Base de datos:** SBD, un motor con lenguaje propio en español, embebido en la carpeta de datos (`sbd/`). Las migraciones están en `api/migraciones` y se aplican solas al arrancar.
- **Web:** HTML, CSS y JavaScript sin frameworks. El lienzo es SVG + HTML, con zoom, arrastre y gestos táctiles.
- **serena:** un solo archivo de Python, con GTK y AppIndicator para la bandeja (o zenity y kdialog si no hay GTK).

```
servidor.py           HTTP, rutas, webhooks y lo que llama serena
api/app.py            cuentas, flujos, ejecuciones, credenciales y ordenadores
api/motor.py          el motor: orden de los nodos, elementos, ramas y eventos en directo
api/expresiones.py    el intérprete de {{ }} y del nodo Código
api/nodos/            los nodos, por familias
api/planificador.py   horarios, intervalos y sondeos
api/puente.py         las tareas que esperan a serena
api/red.py            peticiones HTTP solo a direcciones públicas
web/                  la interfaz (el lienzo en web/js/lienzo.js)
serena/               el agente del ordenador y su instalador
pruebas/              pruebas de la API, del motor, del intérprete y de serena, con un Ollama falso,
                      y un recorrido en un navegador de verdad (navegador.py)
despliegue/           servicio de systemd, Apache y script de publicación
```

## Ponerlo en marcha

```bash
ollama pull qwen2.5:7b
python3 servidor.py                 # http://127.0.0.1:8112, datos en ./datos
```

Pruebas (sin Ollama, con uno falso; serena trabaja en una carpeta temporal):

```bash
python3 -m unittest discover -s pruebas -t .
```

Y el recorrido en el navegador (crea una cuenta, habla con un flujo, fija datos, deja una nota, vuelve a una versión… y hace capturas en escritorio y móvil, en claro y oscuro):

```bash
pip install playwright && playwright install chromium
python3 pruebas/navegador.py            # capturas en pruebas/capturas
```

Publicarlo detrás de Apache con HTTPS: `sudo bash despliegue/desplegar.sh`. Crea el usuario del servicio y copia el código. Los datos quedan aparte y el script no los toca.
