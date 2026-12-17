# serena

serena es el agente de s8s que vive en tu ordenador. Tus flujos (y el nodo Agente, si le das permiso, también cuando hablas con él desde el chat) le encargan tareas: ordenar una carpeta, leer un archivo, lanzar un comando, avisarte en la pantalla o decirte cómo va la batería.

No abre ningún puerto. Es ella la que llama a s8s y pregunta si hay algo que hacer, así que funciona igual en casa, en clase o detrás de cualquier router.

## Instalarla

En Ubuntu o en otro Linux con escritorio, abre una terminal y pega la orden que sale en s8s → Ordenadores. Es esta, con la dirección de tu s8s:

```bash
curl -fsSL https://TU-S8S/serena/instalar.sh | bash
```

Se instala solo para tu usuario, sin `sudo`, en `~/.local/share/serena`, y deja la orden `serena` en `~/.local/bin`. Si al terminar te dice que faltan paquetes (para el icono de la bandeja, los avisos, el portapapeles o las capturas), instálalos con el `sudo apt install …` que te muestra.

## Emparejarla con tu cuenta

1. En s8s → Ordenadores, pulsa «Pedir código». Vale 10 minutos y solo sirve una vez.
2. En la terminal:

   ```bash
   serena emparejar https://TU-S8S 123456 --nombre "Portátil"
   ```

3. Ya está: al emparejar se pone en marcha sola (sale su icono en la bandeja) y vuelve a arrancar cada vez que inicias sesión. Si algún día la cierras, la arrancas con `serena`. Solo puede haber una a la vez, y lo que va diciendo queda en `~/.config/serena/serena.log`.

En s8s verás el ordenador «conectado» y podrás pulsar «Probar» para que te diga qué sistema tiene y cómo van el disco, la memoria y la batería.

## Avisos de fallos

En los ajustes de cada flujo (el botón de los controles, arriba en el editor) puedes pedir que, si el flujo falla cuando arranca solo, serena te lo avise en la pantalla con el flujo, el nodo y el error.

## Qué hace sola y qué te pregunta

| Sola, sin preguntar | Te lo pregunta con una ventana |
| --- | --- |
| Listar y buscar archivos | Escribir o crear archivos y carpetas |
| Leer archivos de texto | Mover, copiar o comprimir |
| Estado del equipo y procesos | Mandar a la papelera (nunca borra del todo) |
| Leer el portapapeles | Ejecutar comandos |
| Enseñarte un aviso | Abrir programas, archivos o webs |
| | Copiar al portapapeles |
| | Hacer una captura de pantalla |

La ventana te deja elegir entre «Permitir», «Permitir siempre» y «Rechazar». Si en dos minutos no contestas, es un rechazo. Con «Permitir siempre» esa acción pasa a ser de confianza; en el caso de los comandos, solo ese comando exacto.

Hay cosas que serena no hace nunca, aunque se lo pida un flujo:

- Entrar en `.ssh`, `.gnupg`, `.password-store`, los llaveros, los perfiles del navegador, `.aws`, `.kube`, `.docker` o su propia configuración.
- Salir de las carpetas permitidas (por defecto, tu carpeta personal).
- Cambiar algo si no hay nadie para preguntarle: sin escritorio, lo que necesita permiso se rechaza.

## El icono de la bandeja

- Te dice si está conectada y cuál ha sido la última tarea.
- «Pausar» la deja quieta: deja de recoger tareas y los flujos que la necesiten fallan hasta que pulses «Reanudar».
- «Abrir s8s» abre tu cuenta en el navegador.
- «Ajustes y registro…» abre su ventana, con tres pestañas:
  - **Carpetas:** dónde puede trabajar. Añade o quita carpetas sin tocar ningún archivo.
  - **Confianza:** qué acciones hace sin preguntarte y qué comandos exactos has dejado como «Permitir siempre». Puedes retirar cualquiera.
  - **Registro:** las últimas 400 cosas que ha hecho, con la hora, el flujo que se lo pidió y si se lo permitiste, lo hizo sola o lo rechazaste.
- «Salir» la cierra hasta la próxima vez que inicies sesión.

## Órdenes

```bash
serena                      # arrancar (con icono si hay escritorio)
serena --sin-bandeja        # solo en la terminal
serena estado               # sus ajustes, sin el token
serena confiar comando      # una acción pasa a no preguntar
serena desconfiar comando   # vuelve a preguntar
serena olvidar              # desemparejar este ordenador
serena registro 50          # lo último que ha hecho (por defecto, 30)
serena desinstalar          # quitarla de este ordenador
```

El registro está en `~/.config/serena/registro.jsonl`, solo lo puede leer tu usuario y no se sube a ningún sitio. Guarda unas 1.000 acciones, las más recientes.

Los ajustes están en `~/.config/serena/ajustes.json` (solo los puede leer tu usuario). Las carpetas se cambian desde la pestaña Carpetas de su ventana o, a mano, cambiando `"carpetas": ["~"]` por, por ejemplo, `["~/Descargas", "~/Documentos"]`.

## Quitarla

```bash
serena desinstalar
```

Te enseña lo que va a borrar (el programa, la orden `serena`, el arranque automático y sus ajustes con el registro) y te pide que lo confirmes.

Y en s8s → Ordenadores, pulsa «Quitar» en ese ordenador para que su token deje de valer.
