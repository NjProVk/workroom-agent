<div align="center">

<img src="sim_gui/frontend/brand/logo-animated.svg" width="96" alt="Workroom Agent logo">

# Workroom Agent

**Una aplicación de escritorio para agentes de IA que se ejecutan en tu propia GPU.**

Un agente de programación para modelos locales y API en la nube, desde un solo chat hasta esquemas con varios agentes.<br>
Lee tu código, lo edita con tu permiso y ejecuta comandos.<br>
Mantiene caliente la caché de prompts, así que las conversaciones largas siguen siendo rápidas en tu GPU y baratas en la nube.

**Ajustes predefinidos listos para usar:** llama.cpp · Strata · Ollama · LM Studio · vLLM · Jan · OpenRouter · Claude · OpenAI · DeepSeek · Groq ·
Mistral · Together AI · Fireworks · xAI — o cualquier dirección OpenAI-compatible.

[![Tests](https://github.com/NjProVk/workroom-agent/actions/workflows/tests.yml/badge.svg)](https://github.com/NjProVk/workroom-agent/actions/workflows/tests.yml)
[![Release](https://img.shields.io/github/v/release/NjProVk/workroom-agent?include_prereleases&sort=semver)](https://github.com/NjProVk/workroom-agent/releases)
[![License](https://img.shields.io/badge/license-Apache%202.0-0b7f74)](LICENSE)
![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-2b6cb0)
![macOS](https://img.shields.io/badge/macOS-13%2B-2b6cb0)
![Linux](https://img.shields.io/badge/Linux-supported-2b6cb0)
![Download](https://img.shields.io/badge/download-ready%20to%20run-2f855a)
![Models](https://img.shields.io/badge/models-llama.cpp%20%C2%B7%20any%20OpenAI--compatible-0b7f74)
![Languages](https://img.shields.io/badge/interface-15%20languages-6b46c1)

[English](README.md) · [العربية](README.ar.md) · [বাংলা](README.bn.md) · [Deutsch](README.de.md) · **Español** · [Français](README.fr.md) · [हिन्दी](README.hi.md) · [한국어](README.ko.md) · [Polski](README.pl.md) · [Português](README.pt.md) · [Русский](README.ru.md) · [Українська](README.uk.md) · [اردو](README.ur.md) · [Tiếng Việt](README.vi.md) · [中文](README.zh.md)

[Descargar](#download) · [Qué hace](#what-it-does) · [Ver en acción](#see-it-work) · [Todas las funciones](#all-features) · [Preguntas frecuentes](#faq)

</div>

<br>

![Un mensaje: el agente planifica, edita con permiso, ejecuta las pruebas e informa del resultado](docs/media/hero.webp)

<sub>Un mensaje: un plan basado en el código real, una lista de tareas, una edición permitida para la sesión, cada comando visible antes de ejecutarse, las pruebas aprobadas y una pestaña para cada cambio. La grabación está hecha en la aplicación. Solo las respuestas del modelo están preparadas de antemano para que el vídeo sea breve ([scripts/demo](scripts/demo)).</sub>

<a name="what-it-does"></a>
## Qué hace

- **Local.** Los chats, los ajustes y las claves de API se guardan en tu disco. La app solo se conecta al servidor de modelos que elijas (llama.cpp, Ollama, Strata o cualquier API compatible con OpenAI) y a los servicios que actives tú, como las notificaciones. Si pides un modelo propio, la aplicación también descarga un motor de GitHub y un modelo de Hugging Face, y solo después de que pulses el botón que indica su tamaño.
- **Rápido con una sola GPU.** Los agentes suelen hacer que el servidor de modelos vuelva a leer toda la conversación. Workroom Agent mantiene igual el comienzo del prompt de una petición a otra: el paso de planificación lo comparte, la lista de herramientas no cambia y el historial guarda cada mensaje tal como lo leyó el servidor. llama.cpp y Strata reutilizan su caché, y cada respuesta muestra cuántos tokens salieron de ella.
- **99 % desde la caché, medido en OpenRouter.** Comprobado el 16 de diciembre de 2026: de los 617 millones de tokens de entrada enviados en un día, 611 millones salieron de la caché y solo 6,13 millones se leyeron de nuevo. La razón es la misma que con los modelos locales: el historial guarda cada mensaje tal como lo leyó el proveedor y el prompt del sistema no cambia. Además, cada chat envía a OpenRouter su propio `session_id`, que mantiene el chat con el proveedor que tiene su caché. Claude, y Qwen servido por Alibaba, solo usan la caché cuando la petición lo pide; la aplicación lo pide por sí sola.
- **99,4 % desde la caché, también en la API propia de Anthropic.** Medido con Claude Fable 5.2 en una hora de trabajo el 15 de diciembre de 2026: de 32,6 millones de tokens de entrada, 32,4 millones (99,4 %) se leyeron de la caché, 0,2 millones (0,6 %) eran nuevos y se escribieron en ella para la siguiente solicitud, y solo 118 tokens (0,0004 %) se leyeron sin caché. La aplicación pone la marca de caché de Claude al final de cada solicitud, así que la siguiente encuentra allí todo lo anterior.
- **Aprobaciones y deshacer.** Las ediciones y los comandos pueden esperar tu aprobación. Puedes revisar los cambios fragmento a fragmento, deshacer un turno entero (incluido lo que cambiaron sus comandos) o apagar una sola petición y conservar todo lo que pediste después. Las reglas por herramienta dicen qué se permite, qué se pregunta y qué se deniega.
- **En una ventana o en un terminal.** `workroom` abre los mismos chats en tu terminal, también por SSH, y `workroom run` hace una sola tarea para un script. Un chat empezado en un sitio sigue en el otro.
- **Cerrado es cerrado.** Puedes cerrar archivos, carpetas y proyectos enteros a los modelos de IA. Una contraseña o un token tiene un nombre, y el modelo ve el nombre, nunca el valor ([docs/LOCKS.en.md](docs/LOCKS.en.md)).
- **También en tus otros ordenadores, con su pantalla.** Un servidor por SSH, un portátil tras comparar seis cifras, un teléfono: el agente ejecuta comandos en uno de ellos o en todo un grupo a la vez y mueve archivos. Ábrele la pantalla de un ordenador y la verá, y usará allí el ratón y el teclado, mientras en esa pantalla hay un cartel con un botón para detenerlo.
- **Personalizable.** Temas, iconos, extensiones con sus propias pestañas y paneles, y hooks antes y después de las llamadas a herramientas. La interfaz está traducida a 15 idiomas.
- **Notificaciones.** Telegram, ntfy, Matrix, Zulip, Slack, Discord, Gotify, Pushover, correo, Lark, Feishu, Mattermost o un webhook. Puedes responder aprobaciones y preguntas desde ntfy, Matrix, Zulip, Telegram o tu propio servidor. Añadir otro servicio lleva un archivo de Python.
- **Automatización.** Los webhooks inician el agente desde CI, cron o cualquier script. Los esquemas unen varios agentes en un mismo flujo, por ejemplo un desarrollador y un revisor con otro modelo. Un webhook puede ejecutar un esquema completo que convierte el informe de error de un servidor en una corrección que se revisa, se comprueba, se sube y se despliega mientras duermes. Los vigías te avisan cuando cambia una página, una carpeta o un servidor, y lo que mostraste una vez en el navegador se repite sin modelo. `--server` lo ejecuta todo sin ventana.

<a name="see-it-work"></a>
## Ver en acción

### Listo en medio minuto

En el primer inicio eliges el idioma y el aspecto, el modelo y la carpeta de trabajo. Para el modelo, la aplicación propone uno adecuado a tu equipo, lo descarga y lo inicia con un botón. O encuentra llama.cpp, Strata, Ollama, LM Studio, vLLM o Jan si ya funcionan en él. O usa un servicio en la nube (OpenRouter, Claude, OpenAI, DeepSeek, Groq, Mistral y otros) con tu clave, que comprueba antes de guardarla.

![Primer inicio: el idioma, el tamaño, un modelo elegido para este equipo, el servidor encontrado en él y la primera tarea](docs/media/setup.webp)

### Tu servidor de modelos, iniciado por la app

Elige el motor y un ajuste listo: un chat con todo el contexto, varios chats y subagentes, poca memoria de vídeo o solo el procesador. La app encuentra el programa, muestra los modelos que ya tienes en el equipo (los de Strata, los de Ollama, archivos GGUF de LM Studio, Hugging Face y tus carpetas, cada uno con su archivo de visión) y escribe el comando que ejecutará. Inicia el servidor, espera a que responda y lo detiene al cerrar la app.

![Un servidor de modelos: un ajuste listo, un modelo de este equipo, su nombre en Strata, iniciado](docs/media/servers.webp)

### Tu propio modelo y la nube, a una pulsación

Guarda cada conexión con un nombre: el modelo de tu equipo, OpenRouter, Claude. Una pulsación cambia la aplicación a otra. O toma un modelo de otra conexión para un solo chat: el menú dice cuánto de ese chat tendrá que leer primero, y los demás chats siguen con el suyo. Cada conexión recuerda su modelo, el tamaño del contexto y los parámetros de generación, y una clave solo va a su propio servidor.

![Tres conexiones guardadas que se cambian con una pulsación; después, un modelo en la nube para un solo chat mientras los demás siguen igual](docs/media/connections.webp)

### Una consola compartida con el agente

Cada chat tiene su propio shell (PowerShell en Windows, bash en Linux), incluso antes del primer mensaje en un chat nuevo. Ejecuta un comando y el agente lo verá junto con tu siguiente mensaje. El agente ejecuta sus comandos en el mismo shell y tú los ves al momento.

![Ejecutas un comando y el agente continúa en la misma consola](docs/media/console.webp)

### Los mismos chats en tu terminal

Escribe `workroom` en la carpeta de un proyecto, o `workroom "lo que quieres"`. Es la misma aplicación sin su ventana: los mismos chats, modelos, herramientas, permisos y memoria. Un chat empezado en un terminal está también en la ventana, y lo que escribes en uno aparece al momento en la otra. El agente pregunta antes de cambiar nada, y solo responde un dígito: las palabras que estás escribiendo en ese momento no permiten un comando por accidente.

`/` abre los comandos. Unas pocas palabras encuentran uno por lo que hace, o un ajuste: están todos ahí, y el que cambias en el terminal cambia también en la ventana.

Por SSH es igual. Si la línea se corta en mitad de una tarea, el agente sigue, y `workroom continue` te devuelve a él. `workroom serve` muestra la ventana completa de un servidor en tu navegador, y `workroom run "..."` hace una tarea para un script: la respuesta va a stdout y el código de salida dice cómo terminó.

![Una petición escrita tras el comando workroom; el agente lee, edita, pregunta antes de ejecutar las pruebas y responde. Luego el mismo chat en la ventana y un mensaje escrito allí que aparece en el terminal](docs/media/terminal.webp)

### Pregunta por cualquier cosa de la pantalla

Pulsa `Ctrl+Alt+S` en cualquier programa. La pantalla se oscurece un poco: haz clic en una ventana o rodea una parte de la pantalla, pregunta, y la respuesta aparece en una tarjeta pequeña al lado. **Continuar en el chat** la convierte en un chat. La pantalla solo se mira en ese momento, y antes de que una imagen salga por primera vez hacia un servidor, la tarjeta pregunta.

![Un mensaje de error elegido con un clic en la pantalla oscurecida, una pregunta en la tarjeta de al lado, la respuesta allí mismo y la misma conversación abierta como chat](docs/media/screen.webp)

### Trabaja también en tus otros ordenadores, con su pantalla

Añade un servidor por SSH o el portátil de la habitación de al lado: un comando en él y seis cifras que comparar. El agente ejecuta allí comandos, en un ordenador o en todo un grupo a la vez, y mueve archivos en ambos sentidos. Ábrele la pantalla de un dispositivo y la verá, y usará allí el ratón y el teclado como sabe hacerlo en este ordenador: lee lo que dice un programa y pulsa el botón que ningún comando puede pulsar. También funciona por SSH: en ese ordenador basta con tener Python. Funciona del todo en Windows y en Linux con X11. Para Wayland (solo mirar, con `grim` instalado) y para Mac está escrito, pero aún no se ha probado en un ordenador real.

- **Cerrada hasta que la abras**, en cada dispositivo por separado: solo mirar o también controlar. La tarjeta que pregunta muestra en la imagen dónde hará clic el ratón, hasta que permitas más.
- **Quien está delante manda.** Mientras el agente mira, en esa pantalla hay un cartel con un botón que lo detiene todo al momento; mientras alguien usa el ratón o el teclado, el agente espera.
- **Ves lo que él ve.** La imagen está en la respuesta. Va al modelo del chat y se queda en el chat, en tu ordenador, no en el otro.

![Un programa de facturas no se abre en un portátil: el agente mira su pantalla, arranca con un comando la base de datos detenida y pulsa allí Retry](docs/media/devices.webp)

### El agente dibuja lo que no se puede decir con palabras

Pide opciones y el agente las dibuja en su respuesta con los colores de tu tema. Puede dibujar una maqueta, un diagrama o un gráfico pequeño, o mostrar variantes una al lado de otra. Un botón en el dibujo coloca tu elección en el cuadro de texto para que la envíes. El dibujo se ejecuta en un entorno aislado sin acceso a la aplicación ni a Internet. Puedes ver su código con un clic.

![Dos diseños de una tabla dibujados en la respuesta. Al pulsar uno, la elección se inserta en el cuadro de texto](docs/media/visuals.webp)

### Señala lo que quieres cambiar

Abre tu sitio en el navegador del agente, pulsa **Señalar** y haz clic en lo que quieres distinto: un botón, un título, un espacio. Di qué cambiar en cada lugar, en una página o en varias, y envíalo todo en un solo mensaje. El agente sabe qué elemento es cada uno y dónde está escrito su estilo. Bajo la respuesta ves cada lugar antes y después, y un botón lo deja todo como estaba.

![Dos lugares señalados en una página con unas palabras cada uno; el agente edita el código y cada lugar se muestra antes y después](docs/media/point.webp)

### Muéstralo una vez y se repite solo

Pulsa **Grabar** en el navegador del agente y haz algo como siempre: entra, elige el mes, descarga la factura. La aplicación lo anota en pasos con palabras sencillas, deja fuera los clics equivocados y toma la contraseña de los «Secretos» en lugar de grabarla. Desde entonces lo hace sola, sin modelo: con un botón, según la programación o cuando lo diga un vigía. Antes de un paso que paga, envía o elimina, y cuando el sitio ha cambiado, pregunta.

![Una descarga grabada una vez en un sitio, sus pasos en palabras y luego repetida por la aplicación, con la factura en el proyecto](docs/media/actions.webp)

### Investigación que primero te enseña su plan

Activa la investigación y haz una pregunta que necesite fuentes. Antes de buscar, el agente muestra un plan: cómo entendió la pregunta, qué va a averiguar y dónde buscará. Puedes empezar, elegir otra profundidad o escribir qué hay que cambiar. Después lanza varias consultas a la vez, en los servicios integrados o en tu propio SearXNG o una API de pago, lee las páginas como texto, anota los hallazgos con citas que la aplicación comprueba con la página y responde citando lo que leyó.

![Una pregunta, el plan de investigación, varias consultas a la vez, páginas leídas y una respuesta con sus fuentes](docs/media/research.webp)

### Una memoria a la vista

Las notas del agente son una página que puedes leer y cambiar. Cada una dice de dónde viene, cuánto tiempo vale y cuántas veces ha servido. Lo que queda anticuado pasa a «Anteriores», y dos notas que se contradicen aparecen juntas para que elijas. Bajo una respuesta, una línea plegada nombra las notas en las que se apoyó de verdad.

![Una respuesta con una línea que nombra las dos notas en las que se apoya; después, la página «Memoria»: dos notas que se contradicen, una de ellas elegida, y las obsoletas en «Anteriores»](docs/media/memory.webp)

### Cada subagente en su propia pestaña

Delega partes de una tarea en subagentes. Cada uno tiene su propia conversación en una pestaña. Puedes ver cómo lee y razona mientras espera el agente principal, o dejarlo trabajar en segundo plano. El agente principal reúne los resultados. Con los slots de llama.cpp activados, el subagente toma uno libre o se guarda temporalmente la caché del chat en el disco del servidor. Así no hace falta volver a leer el chat después.

Si un subagente se atasca, primero pregunta al agente principal, que responde a partir del chat. Solo te llegan las preguntas que no puede resolver. Un subagente también puede usar un modelo de **Configuración → Otros modelos**, en otro servidor o con otro proveedor, siempre en su propia pestaña.

![Dos subagentes revisan: uno recibe respuesta del agente principal, el otro usa un modelo de otro proveedor](docs/media/agents.webp)

### Los chats se escriben entre sí

Dos proyectos comparten un ordenador y un chat está a punto de estorbar al otro. Dile: «pide al chat del juego que no empiece compilaciones nuevas, estoy actualizando el controlador gráfico». Escribe al agente de ese chat y te muestra la respuesta. La petición queda en ambos chats hasta que pulses **Todo listo**, incluso después de reiniciar el ordenador. Si aun así pides una compilación al chat que espera, primero te la recuerda; cuando el controlador está listo, sigue por sí solo. Para el otro chat es la petición de un agente, nunca tu permiso, y la aplicación te pregunta antes del primer mensaje.

![Un chat pide a otro que no empiece compilaciones mientras se actualiza el controlador gráfico: la respuesta, un recordatorio y la compilación que empieza sola tras «Todo listo»](docs/media/chats.webp)

### Esquemas: dibuja tu equipo de agentes

Dibuja bloques de planificación, programación y revisión. Cada uno tiene su prompt del sistema, herramientas (todas, solo lectura, seleccionadas o ninguna), MCP y subagentes. En la configuración avanzada de cada bloque eliges el modelo y el proveedor, el razonamiento, la temperatura y los demás parámetros, los servidores y herramientas MCP y cuántos subagentes puede usar. Conecta los bloques y describe con tus palabras cuándo debe seguir el trabajo por cada enlace, por ejemplo «las pruebas fallan» o «ha cambiado el diseño». El bloque lee la condición y elige la ruta. También hay plantillas: siempre, si está seguro, si no está seguro o si menciona algo. El bloque principal compara el resultado con los criterios de finalización y devuelve el trabajo para otra ronda hasta que se cumplan. Puede continuar la conversación del bloque o empezarla de nuevo. La tarjeta «Meta» del esquema indica qué cuenta como terminado, qué comprobaciones se ejecutan antes y qué sucede después: avisar, crear un commit, subir cambios o desplegar. Si una comprobación como las pruebas falla, su salida se envía al bloque que elijas.
([docs/SCHEMES.en.md](docs/SCHEMES.en.md))

![Un esquema con una condición escrita con tus palabras, una revisión en su propio modelo y una ejecución que termina después de una corrección](docs/media/schemes.webp)

### Cada agente recibe solo lo que necesita

En un esquema, cada bloque tiene sus propias herramientas, servidores MCP, modelo y permisos. Aquí el agente investigador tiene acceso a Internet mediante el servidor network. De las herramientas del servidor, solo tiene acceso a `http_request`. Con ella lee la documentación actualizada del servicio. El agente programador carece de acceso a Internet y a MCP. Solo dispone de las herramientas de archivos que le asignaste. Si necesita algo de la web, se lo pide al investigador, que busca la información y responde. Del mismo modo, puedes dar permiso para enviar datos fuera solo al bloque que comprueba si es seguro enviarlos.

![El investigador tiene acceso a Internet y el programador carece de él. El programador pregunta, el investigador lee la documentación actualizada y responde](docs/media/access.webp)

<sub>Para el vídeo, la página de documentación se sirve desde este equipo. La solicitud pasa por el servidor network incluido en la aplicación.</sub>

### Webhooks: el agente bajo demanda

Un webhook tiene su dirección y token, una carpeta e instrucciones. Envía un mensaje y archivos con `curl`, desde CI o desde el controlador de errores de un script. El agente se pone a trabajar. Al terminar, la aplicación puede crear un commit y subir cambios, ejecutar un comando y avisarte en el móvil. Las solicitudes de permiso durante la ejecución llegan a tus canales bidireccionales. En un servidor, `main.py --server` funciona sin ventana. ([docs/WEBHOOKS.en.md](docs/WEBHOOKS.en.md))

![Una tarea nocturna falla y llama al webhook. El agente corrige el código y consulta por ntfy antes de editar y subir los cambios](docs/media/automation.webp)

<sub>El teléfono se ha añadido sobre el vídeo. Muestra lo que envió la aplicación a un servidor ntfy local. Sus botones responden a través de ese servidor, como en la aplicación de ntfy.</sub>

### Un servidor que se repara solo: un webhook ejecuta un esquema

Un webhook puede iniciar un esquema en lugar de un solo agente. A las 3 de la madrugada falla el analizador de tu servidor y su controlador de errores envía el registro al webhook. El esquema se encarga del resto en su propia carpeta. El agente encargado de la corrección encuentra la causa en el registro y corrige el código. El bloque principal revisa la corrección y se ejecuta el analizador para comprobarla. Si la comprobación falla, la tarea vuelve al agente encargado de corregirla junto con la salida de la ejecución. Después, el esquema sube la corrección, vuelve a desplegar el analizador en el servidor y te avisa en el móvil de qué falló y qué hizo. Nadie tiene que estar despierto. ([docs/WEBHOOKS.en.md](docs/WEBHOOKS.en.md#a-scheme-instead-of-the-agent))

![El analizador de un servidor falla y envía su registro. Un esquema lo corrige, revisa la corrección, ejecuta el analizador, sube y despliega los cambios y avisa en el móvil](docs/media/oncall.webp)

<sub>El terminal del servidor y el móvil se han superpuesto al vídeo. Muestran la salida real del analizador antes y después de la corrección y lo que envió la aplicación a un servidor ntfy local.</sub>

### Vigila las cosas por ti

Dale a la aplicación una página, un canal de noticias, una carpeta, un servidor o un comando, y di cuándo importa: el precio baja de un límite, aparece algo nuevo, el servidor calla. Un código sencillo mira y compara; solo se pregunta a un modelo donde tú quieras. Cuando ocurre, la aplicación te lo dice, en la ventana o en el teléfono, y el agente puede tener listo el paso siguiente. Cada vigía lleva un diario. ([docs/WATCHERS.en.md](docs/WATCHERS.en.md))

![Un vigía sobre el precio de una página, el precio baja del límite y el borrador del agente está listo](docs/media/watchers.webp)

### Aprende algo nuevo

Escribe qué quieres aprender, por ejemplo «matemáticas para un examen» o «guitarra desde cero», y para qué día. Un modelo traza el plan, otro explica y responde a tus preguntas, un tercero escribe los ejercicios y un cuarto los resuelve sin ver las respuestas; lo que no supera la revisión no te llega nunca. El curso lo lleva la propia aplicación: vuelve a calcular todo lo que se puede calcular, recuerda lo que confundiste y trae de vuelta cada cosa antes de que se te olvide.

¿Ya sabes algo? Hasta diez ejercicios cortos averiguan cuánto, y el plan empieza donde estás. Tú decides la profundidad, de forma breve o a fondo, para todo el curso o para un solo tema. Añade tu propio libro: las lecciones lo seguirán y dirán la página. Todo esto funciona igual de bien con un modelo tuyo que con uno en la nube.

Algunos cursos con los que ya se ha probado, y lo que haces en ellos:

- **Un idioma:** «Inglés para un viaje: el hotel, la cafetería, el camino». Ordenas una conversación en la recepción, construyes frases con piezas y escribes lo que dirías tú; las explicaciones siguen en tu idioma.
- **Un lenguaje de programación:** «Programas pequeños en Python», «JavaScript para una página web». Dices qué imprime un programa, completas lo que falta, ordenas sus líneas y escribes uno propio.
- **Ciberdefensa:** «Desde cero: cómo se entra por la fuerza y cómo protegerse». Encuentras lo que delata un correo de phishing y eliges qué es seguro hacer; después, enlaces, contraseñas, inicio de sesión en dos pasos y qué hacer primero tras un ataque.
- **Una entrevista de trabajo:** «Prepararme para una entrevista de tester». Buscas el paso equivocado de un caso de prueba, escribes un informe de error y distingues los tipos de pruebas.
- **Escuela y aficiones:** química de 8.º curso, las capitales de Europa, buenas fotos con el móvil, la guitarra desde cero.

![Una meta escrita, su plan por semanas, una frase construida con un error que se explica, y una pregunta al Profesor](docs/media/learning.webp)

### El modelo no ve tus claves

Cierra `.env` una vez y ningún modelo en la nube verá lo que contiene, sea cual sea la herramienta o el comando que pruebe; uno tuyo, solo si lo permites. Aun así, el agente puede llevar allí una clave de tu código: una tarjeta muestra la línea que quiere añadir, el resto del archivo sigue cerrado y nada se escribe sin tu sí. ([docs/LOCKS.en.md](docs/LOCKS.en.md))

![Una clave pasa del código a un .env cerrado: la tarjeta con la línea que se añade y el código que la lee desde allí](docs/media/envline.webp)

### ¿Cambiaste de idea? Deshaz todo el turno

Cada turno guarda copias de los archivos que tocó. Revisa los cambios y recupera el estado anterior con dos clics. También se deshacen los turnos posteriores y el agente recibe el aviso de que se han restaurado los archivos.

![Los archivos de un turno, sus diferencias y el turno deshecho](docs/media/undo.webp)

### O cierra el ojo de una sola petición

Bajo cada respuesta que cambió archivos está tu petición, con un ojo. Ciérralo y las líneas de esa petición salen del código, mientras que todo lo que pediste después se queda. Ábrelo y vuelven. No hace falta ni modelo ni Git, y lo que cambiaste por tu cuenta en un editor no se toca.

Una petición antigua también se puede decir con otras palabras: el agente cambia solo lo que hizo esa petición y no se pierde nada de lo posterior. Cuando otras peticiones se apoyan en ella, porque usan una función que añadió, la aplicación dice cuáles y por qué, y tú eliges: el agente retira solo esta, o se van juntas.

![Tres peticiones para una misma página. La segunda se apaga y solo su línea desaparece de la página; vuelve y luego se dice con otras palabras](docs/media/layers.webp)

### Todos los cambios a la vista

Consulta en detalle los archivos editados durante un turno y compáralos con el inicio del chat o con Git. Aprueba las ediciones una a una, por fragmentos o para toda la sesión. Las imágenes aparecen lado a lado, antes y después, y un `.csv` es una tabla con las celdas cambiadas marcadas.

![Cambios de la sesión y diferencias de un archivo](docs/media/changes.png)

### ¿En qué se fue el tiempo?

La cronología del turno lo dice primero con palabras: qué esperó más tiempo el turno y qué paso llevó más. Después enumera los pasos del turno, cada uno con su duración y su lugar en el tiempo; los pasos cortos y los subagentes se abren con un clic. La vista detallada, que se elige en la configuración, da más cifras: una franja para el agente y para cada subagente, zoom hasta un solo paso y la caché del servidor de cada uno.

![Cronología del turno: la espera más larga con palabras, el reparto del tiempo y los pasos del turno, cada uno en su lugar en el tiempo](docs/media/timeline.png)

### Dale tu propio aspecto

Cambia de tema con un clic y observa cómo se actualiza el chat detrás de la configuración. Añade tu propia animación SVG, GIF o WebP para cuando el modelo razona o se ejecuta una herramienta.

![Varios temas probados uno tras otro y una animación de razonamiento personalizada](docs/media/customize.webp)

### En tu idioma

English, العربية, বাংলা, Deutsch, Español, Français, हिन्दी, 한국어, Polski, Português, Русский, Українська, اردو, Tiếng Việt y 中文.

![La interfaz en los quince idiomas, uno tras otro](docs/media/languages.webp)

### Sin caracteres chinos sueltos en tus respuestas

Un modelo pequeño escribe en español, inglés o alemán y de pronto mete una palabra china, una en cirílico o una coma ancha. Activa **Configuración → Generación → Quitar de las respuestas letras ajenas sueltas** y elige «Quitar»: la respuesta se corta justo antes de esa palabra y el modelo sigue desde ahí, así que la palabra no llega ni al chat ni a su historial. Las escrituras que usas se quedan, igual que las citas, las traducciones y el código. Un comando o un nombre de archivo con una letra que solo se parece a la correcta (`соnfig.py` con una «о» cirílica) se retiene una vez.

![Una respuesta en inglés contiene una palabra china; tras un interruptor en la configuración, la misma respuesta llega sin ella](docs/media/letters.webp)

<a name="download"></a>
## Descargar

Una línea en el terminal toma de la **[página de versiones](https://github.com/NjProVk/workroom-agent/releases/latest)** el archivo para tu sistema, lo comprueba y lo instala para tu usuario. Si la escribes de nuevo más adelante, trae la versión más reciente.

Windows, en PowerShell:

```powershell
irm https://github.com/NjProVk/workroom-agent/releases/latest/download/install.ps1 | iex
```

macOS y Linux:

```sh
curl -fsSL https://github.com/NjProVk/workroom-agent/releases/latest/download/install.sh | sh
```

Con Python 3.11 o posterior, mediante [uv](https://docs.astral.sh/uv/) o pipx. Después, `workroom-agent` abre la ventana y `workroom` los mismos chats en el terminal:

```sh
uv tool install workroom
```

En un contenedor. De tu equipo, el agente solo tiene la carpeta que le das ([más detalles](docs/GUIDE.es.md#in-a-container)):

```sh
docker run -it --rm -v "${PWD}:/work" -v workroom:/data ghcr.io/njprovk/workroom-agent
```

O toma un archivo listo para usar. Incluye Python y todo lo que necesita la aplicación:

| Sistema | Archivo | Uso |
|---|---|---|
| Windows 10/11 | `WorkroomAgent-<version>-windows-x64-setup.exe` | Instala para tu usuario sin permisos de administrador. Añade una entrada al menú Inicio y el comando `workroom` a tus terminales, y se actualiza sobre la instalación existente. |
| Windows, sin instalación | `WorkroomAgent-<version>-windows-x64-portable.zip` | Descomprime donde quieras y ejecuta `Workroom Agent.exe`. |
| macOS 13+ (Apple silicon / Intel) | `WorkroomAgent-<version>-macos-arm64.dmg` / `-macos-x64.dmg` | Arrastra *Workroom Agent* a Aplicaciones. |
| Debian 12+, Ubuntu 22.04+ | `WorkroomAgent-<version>-linux-x64.deb` | `sudo apt install ./WorkroomAgent-<version>-linux-x64.deb`. Añade la aplicación al menú y `workroom` a tu terminal. |
| Linux x64 | `WorkroomAgent-<version>-linux-x64.AppImage` | Dale permiso de ejecución con `chmod +x` y ejecútalo. |
| Linux x64, en carpeta | `WorkroomAgent-<version>-linux-x64.tar.xz` | Descomprime y ejecuta `./workroom-agent`. `./install-desktop-entry.sh` añade la aplicación al menú y `workroom` a tu terminal. |
| Cualquier sistema, versión ligera | `WorkroomAgent-<version>-source.zip` | Unos 7 MB. Necesita Python 3.11+. Descomprime y, en la carpeta `app/` del archivo, ejecuta `setup` y después `start`. |

El archivo `SHA256SUMS.txt` contiene las sumas de comprobación. Las distribuciones aún no están firmadas. Windows puede mostrar *Windows protegió su PC* (**Más información → Ejecutar de todas formas**). En macOS, la primera vez haz clic derecho en la aplicación y elige **Abrir**.

Cada archivo lleva además la procedencia de compilación de GitHub: `gh attestation verify <FILE> --repo NjProVk/workroom-agent` confirma que se compiló desde este repositorio con su flujo de publicación.

El comando `workroom` para tu terminal viene con estas líneas, con el instalador de Windows y con el `.deb`; con cualquier otro archivo, pulsa **Configuración → Acerca de → Añadir al terminal**.

**También necesitas** Google Chrome o Microsoft Edge. La aplicación se abre en una ventana de uno de ellos o en su ventana integrada si no están disponibles. Necesitas además un modelo: `llama-server` de [llama.cpp](https://github.com/ggml-org/llama.cpp), Ollama, LM Studio o cualquier API compatible con OpenAI.

**En el primer inicio**, el asistente pregunta por el idioma y el aspecto, detecta un servidor de modelos en tu equipo o conecta a un servicio en la nube con tu clave y pide la carpeta de trabajo. Puedes volver a abrirlo en **Configuración → Conexión**. La aplicación comprueba una vez al día si hay una versión nueva en GitHub Releases. Puedes desactivar la comprobación en **Configuración → Acerca de**. El instalador de Windows actualiza la aplicación y conserva tus chats y tu configuración. **Configuración → Perfiles** exporta la configuración a un archivo sin claves para llevarla a otro equipo.

<details>
<summary><b>Desde el código fuente</b></summary>

El motor forma parte de este repositorio (`agent_sim/`). Un solo clon contiene todo.

En Windows:

```powershell
git clone https://github.com/NjProVk/workroom-agent.git
cd workroom-agent
.\setup.bat      # crea .venv e instala las dependencias de la aplicación y del motor
.\start.bat      # abre Workroom Agent
```

En macOS o Linux:

```sh
git clone https://github.com/NjProVk/workroom-agent.git
cd workroom-agent
./setup.sh       # crea .venv con Python 3.11+ (en Mac, ejecuta primero brew install python@3.12)
./start.sh       # abre Workroom Agent
```

En Mac, **Configuración → Acerca de → Crear acceso directo** coloca *Workroom Agent.app* en Aplicaciones. Launchpad y Spotlight pueden encontrarla allí. En los atajos, ⌘ hace lo mismo que Ctrl. En Windows, el mismo botón añade la aplicación al menú Inicio.

```powershell
.\start-console.bat    # con una consola para ver la salida de la aplicación
.\.venv\Scripts\python.exe main.py --project "D:\work\my-project" --data-dir "D:\agent-data"
.\.venv\Scripts\python.exe main.py --qt-window   # ventana Qt integrada en lugar de Chrome/Edge
```

Los archivos de cada versión se generan con `python packaging/build_bundle.py full` en cada sistema, o con `source` para el archivo ligero. `.github/workflows/release.yml` genera todos los paquetes con una etiqueta de versión.

</details>

<details>
<summary><b>En un terminal, sin la ventana</b></summary>

`setup` añade el comando `workroom` a tus terminales. La primera vez pregunta con qué modelo trabajar; después trabaja en la carpeta donde lo escribes:

```sh
workroom                            # un chat nuevo en esta carpeta
workroom "arregla la prueba que falla"# ... con su primer mensaje
workroom continue                   # el último chat de esta carpeta
workroom chats                      # todos; al que espera se le responde en la propia lista
workroom run "..." --allow "npm *"  # una tarea para un script, con código de salida
workroom check                      # qué falla en el modelo, la clave, la carpeta o la red
workroom serve                      # la ventana completa en tu navegador, desde un servidor por SSH
workroom help
```

Para un servidor o una máquina pequeña, instala solo el terminal: `./setup.sh --console` (`setup.bat --console`) ocupa unos 750 MB en lugar de 1,6 GB, sin la ventana ni las bibliotecas de un escritorio.

El motor tiene además una consola sencilla propia, que no necesita Qt y funciona donde Qt no tiene paquetes: `start-cli.bat` (`./start-cli.sh`), `workroom-cli.cmd` en las distribuciones de Windows y `--cli` tras el lanzador en las de macOS y Linux. Tiene su propia configuración en `~/.agent_sim/config.ini`. Todo ello está en [la guía](docs/GUIDE.es.md#los-mismos-chats-en-un-terminal).

</details>

<a name="all-features"></a>
## Todas las funciones

<details>
<summary><b>Chats y espacios de trabajo</b></summary>

- Espacios de trabajo con un nombre, una o varias carpetas y sus chats en forma de árbol.
- Varios chats a la vez, cada uno con su propio proceso del motor, permisos, memoria y conexiones MCP. La lista dice qué pasa en cada uno: el agente trabaja, tres subagentes están ocupados, el chat espera tu respuesta.
- El propio modelo pone nombre a un chat nuevo, en la primera línea de su primera respuesta; el nombre que pongas tú no se toca nunca.
- Dos chats en paralelo, un índice para los chats largos, marcadores, notas propias y búsqueda con filtros en todos los chats.
- Edita, elimina o vuelve a enviar un mensaje. Abre una rama de chat a partir de cualquier mensaje. Genera otra respuesta conservando las anteriores como variantes.
- «Preguntar sobre esto»: selecciona texto de una respuesta para citarlo en tu siguiente mensaje.
- Elementos visuales en las respuestas, con maquetas, diagramas y gráficos pequeños en los colores de tu tema y botones que insertan una respuesta en el cuadro de texto.
- Contenido multimedia en las respuestas: una imagen, un GIF, un vídeo o un audio que el agente nombra con una ruta o un enlace se muestra en el chat y se abre más grande con un clic. Los GIF pueden quedarse quietos hasta abrirlos; un archivo de la web solo se descarga cuando lo permites.
- Los archivos del proyecto en una pestaña encima del chat: a la izquierda las carpetas, al lado el archivo abierto, y búsqueda por una parte del nombre. Las imágenes, los sonidos, los vídeos, las tablas (`.csv`) y los arrays de NumPy se muestran como lo que son, y una imagen cambiada aparece junto a la anterior.
- El código de un mensaje va en un bloque propio con líneas numeradas: escribe tres acentos graves y un espacio, o pega código. Una lista empezada continúa sola.
- Los chats que te esperan están encima de la lista, cada uno con lo que quiere; `F8` lleva al siguiente.
- Un mensaje espera mientras tu servidor de modelos está apagado o cargando, y sale solo en cuanto responde; el servidor se puede iniciar desde el propio chat.
- Las rutas de archivos en respuestas son enlaces. Abren el archivo en la línea indicada o muestran sus cambios.
- Arrastra o pega imágenes y archivos.
- Preguntas sobre cualquier cosa de la pantalla: `Ctrl+Alt+S` en cualquier programa, después una ventana o una parte, y una tarjeta pequeña responde al lado. «Continuar en el chat» lo convierte en un chat.
- Importa sesiones de la consola del motor y exporta chats en Markdown o HTML.
- Los chats eliminados quedan en la papelera. Se copia la base de datos a diario.

</details>

<details>
<summary><b>El agente en acción</b></summary>

- Modos de permisos (preguntar antes de cambiar, aceptar ediciones, solo planificar o acceso completo) y reglas para permitir, preguntar o denegar.
- Menos preguntas: un tipo de comandos (`npm run build *`) se permite hasta el final del chat, o para siempre en este proyecto, en su propia tarjeta, y se retira con un clic.
- Una breve explicación del agente sobre la finalidad de cada comando, encima del comando en el chat, en la lista de comandos en segundo plano y en la tarjeta de permiso.
- Un paso de planificación antes de cada turno que puede leer el proyecto. Puedes activarlo o desactivarlo para cada mensaje.
- Lista de tareas del agente actualizada en directo sobre el cuadro de texto.
- `/goal <condition>` mantiene al chat trabajando turno tras turno hasta que una comprobación confirma que se cumple la condición.
- Subagentes en segundo plano o uno por uno, cada uno en su pestaña y con su propia conversación. Puedes escribir a un subagente mientras trabaja: hay un campo bajo su conversación y lee el mensaje cuando termina su paso actual.
- Los mensajes que envías mientras trabaja el agente esperan a que termine su paso actual. Con **Enviar ahora** llegan enseguida.
- «Detener razonamiento» si un modelo tarda demasiado en razonar. A continuación actúa con lo que ya ha averiguado.
- Habilidades: `/skill-name task` ejecuta una habilidad instalada con tu mensaje y `/skills` muestra la lista.
- Tus propios comandos de barra (Configuración → Comandos): un nombre y un texto con huecos para lo que escribes después. Un comando envía el texto, lo pone en el campo de mensaje, abre un chat nuevo con él o se lo pasa a un subagente.
- Servidores MCP, incluido el acceso a Internet (páginas web como texto limpio, API y DNS) y un navegador que maneja el agente. Puedes observarlo y tomar el control.
- Los hooks ejecutan tus scripts antes o después de las llamadas a herramientas para comprobarlas, rechazarlas, modificar sus argumentos o ejecutar un linter.
- Deshacer un turno recupera los archivos que escribió el agente y los que cambiaron sus comandos. Un repositorio Git oculto por chat guarda las copias. El `.git` de tu proyecto queda intacto.
- Peticiones que se apagan una a una: un ojo bajo la respuesta saca de los archivos las líneas de una petición y las devuelve, pase lo que pase después. Una petición antigua se puede reformular, y el agente cambia solo sus líneas.
- Memoria: las notas del agente, comunes a todos los chats y propias de cada proyecto; cada una dice de dónde viene, cuánto vale y cuántas veces ha servido. Una línea bajo la respuesta nombra las que usó; las instrucciones del proyecto están en `AGENTS.md`.
- Mostrar una vez: graba lo que haces en un sitio en el panel del navegador y la aplicación lo repite sola, sin modelo, con un botón, según la programación o para un vigía. Las contraseñas no se graban, y antes de pagar, enviar o eliminar, pregunta.
- Vigías: la aplicación vigila una página, un canal, un valor, una carpeta, un servidor o un comando y, cuando ocurre lo que pediste, te avisa o le da una tarea al agente ([docs/WATCHERS.en.md](docs/WATCHERS.en.md)).
- Los chats se escriben entre sí: el agente de uno pide a otro que espere, le pregunta algo o le pasa lo que encontró. Se te pregunta antes del primer mensaje, y una petición de esperar sobrevive a un reinicio del ordenador.
- Aprender: un curso para cualquier meta. Los modelos que elijas trazan un plan, explican y escriben los ejercicios; la aplicación averigua lo que ya sabes, revisa cada ejercicio antes de que lo veas, lleva el ritmo y trae de vuelta lo que se olvida. Cada tema se puede ver de forma breve o a fondo.
- Ayuda de un modelo más potente: cuando los registros de la propia aplicación muestran que el modelo del chat está atascado, una tarjeta ofrece preguntar a otro, con lo que costaría y el texto exacto que saldría.
- Tus otros equipos, servidores y teléfonos (Configuración → Dispositivos): el agente ejecuta allí comandos, mueve archivos, ve una pantalla que le hayas abierto y usa su ratón y su teclado, y cada llamada pregunta con los dispositivos exactos en su tarjeta.
- Investigar: el agente hace varias consultas a la vez, lee las páginas, toma notas con citas que la aplicación comprueba y enlaza las fuentes consultadas. Hay perfiles para preguntas técnicas, científicas, de actualidad y de otros ámbitos, buscadores integrados (DuckDuckGo, Wikipedia, arXiv, OpenAlex, GitHub, Stack Overflow) y servicios propios, como tu instancia de SearXNG o una API de pago. Antes de la primera búsqueda, el agente muestra un plan con lo que entendió y lo que va a averiguar, y espera tu respuesta.
- Las escrituras ajenas se quitan de las respuestas mientras llegan: una palabra china o cirílica que un modelo local mete en otro idioma. Una llamada cuyo nombre de archivo o comando tiene letras de otro alfabeto que parecen iguales se retiene una vez.
- Una cola de tareas que el agente hace una tras otra, con un resumen, y un tablero de los chats según lo que están haciendo.
- La comprobación propia del proyecto (linter, pruebas, compilación) al terminar un turno; lo que falla vuelve al agente.
- Una línea bajo la respuesta: qué se comprobó tras la última edición, qué falló y qué no se hizo, según lo que registró la propia aplicación y sin preguntar a ningún modelo.
- Una biblioteca del proyecto: PDF, Word, Markdown y páginas web que el agente busca y cita.
- Los sitios que necesitan JavaScript se leen con un Chrome oculto, y cada petición de la página se comprueba como las del propio agente.
- Una página para el teléfono en tu red.
- Tareas programadas y notificaciones de escritorio.
- El equipo no se suspende mientras un agente trabaja y, cuando todo termina, puede suspenderse o apagarse solo.

</details>

<details>
<summary><b>Lo que sigue siendo tuyo</b></summary>

- Candados: archivos, carpetas, patrones y proyectos enteros cerrados a los modelos de IA. Su contenido se recorta de cada solicitud justo antes de que salga; a tus propios modelos puedes permitirles leer ([docs/LOCKS.en.md](docs/LOCKS.en.md)).
- Secretos con nombre: una contraseña o un token se anota una vez, y el modelo ve `[[SECRET:name]]` en su lugar. El valor solo se pone cuando funciona una herramienta, después de una pregunta que nombra el secreto y adónde va.
- El agente puede añadir una línea a un `.env` cerrado sin ver el archivo.
- Las claves y contraseñas que aparecen durante el trabajo, con nombre o sin él, quedan ocultas a los modelos fuera de tu equipo.
- Un commit o un push que llevaría una clave pregunta primero, con los archivos y las líneas en su tarjeta.
- Una herramienta MCP que su servidor ha cambiado desde que la viste por primera vez queda retenida hasta que veas qué cambió.
- La regla de dos: un chat que leyó contenido ajeno y tocó datos privados pregunta antes de enviar algo fuera.
- Programas de seguridad: límites para pruebas de seguridad autorizadas, con objetivos, ritmo y un diario de cada solicitud ([docs/SECURITY_PROGRAMS.en.md](docs/SECURITY_PROGRAMS.en.md)).
- OpenRouter: un escudo junto a cada empresa dice qué hace con tus solicitudes, y un interruptor deja solo las que no guardan nada.

</details>

<details>
<summary><b>Notificaciones, webhooks y esquemas</b></summary>

- Canales de notificación: Telegram, ntfy, Gotify, Pushover, Slack, Discord, correo electrónico (SMTP), Lark, Feishu, Mattermost, Matrix, Zulip y un webhook JSON genérico con una plantilla propia del cuerpo. Elige qué recibe cada canal: un turno completado o fallido, una solicitud de permiso, una pregunta, mensajes del agente, tareas de webhooks o esquemas.
- Los canales bidireccionales responden al agente: ntfy (botones), Matrix (palabras o 👍 / 👎), Zulip (palabras), Telegram (botones y respuestas) y tu servidor (mediante el webhook genérico). Los canales unidireccionales solo reciben. Se usa la primera respuesta de cualquier canal.
- Un canal propio es un archivo de Python en la carpeta de canales. El formulario de Configuración se crea a partir de sus campos ([docs/CHANNELS.en.md](docs/CHANNELS.en.md)). «Copiar la guía para una IA» prepara las instrucciones para que una IA escriba el archivo.
- Webhooks con token, carpeta, instrucciones y modo de permisos propios. Después de la ejecución se puede crear un commit de Git o subir cambios, ejecutar un comando y enviar una notificación. Hay una dirección de estado y `--server` para equipos sin pantalla ([docs/WEBHOOKS.en.md](docs/WEBHOOKS.en.md)).
- Los esquemas conectan mediante condiciones bloques con prompts, herramientas, MCP y subagentes propios. Un bloque principal comprueba el resultado y devuelve el trabajo para corregirlo. Puedes fijar un límite de pasos y acciones al final ([docs/SCHEMES.en.md](docs/SCHEMES.en.md)).

</details>

<details>
<summary><b>Modelos locales</b></summary>

- Tu propio modelo con una sola pulsación: la aplicación elige una variante del motor y un modelo para la tarjeta gráfica y la memoria de este equipo, los descarga (una interrupción o una pausa no hace perder nada), comprueba su SHA-256, inicia el modelo y le pide una respuesta y una llamada a herramienta. El motor, la variante, el modelo, las carpetas y una réplica de Hugging Face se pueden cambiar.
- Conexiones guardadas: un modelo en tu equipo y otro en la nube, uno al lado del otro, a una pulsación, y cada chat conserva la suya.
- Servidores de modelos que inicia la app (Configuración → Servidores de modelos): llama.cpp, Strata, Ollama, LM Studio, KoboldCpp, vLLM o un comando propio, con ajustes listos. El programa y los modelos se encuentran en este equipo, el archivo de visión de un modelo va con él y el servidor se vigila hasta que responde.
- La solicitud de planificación repite la solicitud de trabajo, por lo que ambas comparten la caché del servidor.
- El historial guarda cada mensaje tal como lo leyó el servidor, con su plan y sus notas de trabajo, así que la siguiente petición empieza con la anterior. Los servidores que guardan su caché solo donde terminó una petición (Strata, llama.cpp con modelos híbridos) leen solo lo nuevo.
- El modo de permisos y la lista de herramientas que piden permiso viajan con tu mensaje. Las herramientas diferidas se llaman a través de una herramienta fija, por lo que la lista se mantiene estable.
- Slots de llama.cpp: cada chat mantiene el suyo y los subagentes usan los libres. Con `--slot-save-path`, la caché del chat se guarda en el disco del servidor mientras el slot está ocupado y se vuelve a cargar después.
- El medidor de contexto usa los datos del servidor. El contexto se puede compactar automáticamente. Si un modelo deja de responder, la aplicación deja de esperar. Si la conexión interrumpe el turno, lo intenta otra vez y luego recurre a un modelo de respaldo si hace falta.
- Compactación que puedes dirigir: tu indicación fija de lo que conserva un resumen, mensajes fijados que se mantienen palabra por palabra y los mensajes reemplazados guardados completos en la carpeta del chat para que el agente los consulte. El propio resumen se escribe en la petición en caché del chat.
- Estadísticas de todos los chats: tokens, tiempo y uso de la caché por día y modelo, y los turnos más largos.

</details>

<details>
<summary><b>Interfaz</b></summary>

- 15 idiomas, con toda la ventana reflejada para el árabe y el urdu; temas claros, oscuros o propios. Pega el JSON que escriba una IA a partir de la guía de formato integrada.
- Accesibilidad: la escala de la interfaz y el tamaño del texto, fuentes más fáciles de leer, alto contraste, colores para el daltonismo, una disposición para zurdos, teclas para una sola mano y lectores de pantalla ([docs/ACCESSIBILITY.en.md](docs/ACCESSIBILITY.en.md)).
- Tus propios iconos, logotipo y animaciones (SVG, GIF, WebP o PNG mientras el modelo razona o se ejecuta una herramienta).
- Extensiones: bloques pequeños y aislados con una pestaña, un panel o una línea debajo del cuadro de texto ([docs/EXTENSIONS.en.md](docs/EXTENSIONS.en.md)).
- Entrada por voz a través de tu propio servidor de reconocimiento de voz (whisper.cpp o compatible con OpenAI).
- Respuestas leídas en voz alta con las voces del sistema o con un servidor de voz propio; se omiten el código, los enlaces y las tablas.
- Atajos de teclado para todas las acciones, una paleta de comandos y un icono de bandeja.
- Teclas propias: cualquier comando de la paleta, un ajuste, un chat, una carpeta, un enlace, un esquema, una tarea programada o un texto tuyo. Una tecla ocupada dice qué la ocupa y ofrece otras libres cercanas.

Puedes desactivar en Configuración cada función que cambie el comportamiento del agente.

</details>

<a name="faq"></a>
## FAQ

**¿Qué modelos funcionan?** Cualquiera con una API compatible con OpenAI. La aplicación está ajustada para `llama-server` de llama.cpp y sus cachés de prompts, slots y contadores de tokens. Ollama, OpenRouter y otros servidores compatibles también funcionan. Los modelos que llaman bien a las herramientas suelen funcionar mejor, porque el agente las usa para editar archivos y ejecutar comandos.

**¿A dónde va mi código?** Solo al servidor de modelos que configures. Si usas llama.cpp en local, los datos se quedan en tu equipo.

**¿Por qué el motor está separado?** El motor (`agent_sim/` en este repositorio) también puede funcionar por sí solo como agente de consola (`--cli`). La aplicación de escritorio ejecuta un proceso del motor por chat y conserva su configuración.

**¿Dónde están mis datos?** En la carpeta de datos de la aplicación, a la que se accede desde **Configuración → Acerca de**. Allí están los chats en SQLite, la configuración, el cuaderno y los adjuntos. Windows DPAPI o el almacén de claves del sistema en Linux protege la clave de API. `scripts/recover_chats.py` busca chats eliminados de la base de datos en una copia de la carpeta.

**¿Y macOS?** Sí, desde la versión 13, con Apple silicon y con Intel: la aplicación va a Aplicaciones como cualquier otra, y una copia del código fuente se ejecuta con `./setup.sh` y `./start.sh`. Antes de publicarse, cada versión se instala y se abre en los dos tipos de Mac, en las máquinas de GitHub. Nadie ha trabajado allí con ella mucho tiempo todavía, así que puedes contarnos cómo te funciona.

**¿Puedo responder al agente desde el móvil?** Sí. Configura Telegram, ntfy, Matrix o Zulip en «Configuración → Notificaciones» para recibir las solicitudes de permiso y las preguntas del agente y responder desde allí. Un teléfono de tu red también puede abrir una página propia (Configuración → Teléfono): los chats, las aprobaciones, un mensaje al agente y los archivos cambiados; entra con un código que se muestra en el equipo.

**¿Se ha probado con modelos reales?** Sí, dos veces en diciembre de 2026, en Windows, con 23 escenarios cada vez: desde un chat sencillo hasta tareas de código con permisos, subagentes, servidores MCP, esquemas e investigación. La primera, con un Qwen4 35B-A3B local (Q6, servido por Strata en una GPU): no se colgó nada, pero la prueba encontró 13 errores. La segunda, con DeepSeek V4.1 Flash en la nube, a través de OpenRouter, y además con un webhook y el navegador integrado: cuatro más. Todos están corregidos, y después el segundo conjunto entero pasó con el código corregido; los resultados se comprobaron en el disco, no por lo que decía el modelo. Esa última pasada costó 0,09 $. Aún sin probar con un modelo: Linux (allí se ejecutan las pruebas automáticas), macOS, los canales de notificaciones, la página para el móvil y la voz. El autor usa Workroom Agent a diario, con modelos locales y en la nube.

## Limitaciones conocidas

- Guardar la caché de un chat en disco requiere iniciar llama.cpp con `--slot-save-path`. En conversaciones largas, los archivos ocupan de cientos de MB a varios GB.
- Las vistas de archivos y de diferencias son de solo lectura. El agente se encarga de las ediciones.
- Un esquema ejecuta un bloque cada vez. Aún no hay ramas paralelas.
- En Mac cada versión se instala y se abre automáticamente, pero nadie ha trabajado allí con ella mucho tiempo todavía.

## Desarrollo

```powershell
.\.venv\Scripts\python.exe -m pip install pytest playwright psutil numpy
.\.venv\Scripts\python.exe -m playwright install chromium   # solo donde Chrome no esté instalado
.\.venv\Scripts\python.exe -m pytest -q tests
```

Las pruebas usan el motor real (`agent_sim/`) y un servidor local compatible con OpenAI con respuestas predefinidas. No llaman a un modelo real. `scripts/demo/record.py` graba los GIF de arriba del mismo modo y requiere ffmpeg. Pruebas del motor: `.\.venv\Scripts\python.exe -m pytest -q agent_sim/tests/regression --noconftest`. Una ejecución con un modelo real se describe en las [FAQ](#faq).

`scripts/check_private.py` revisa cada commit. `setup` activa el hook. También puedes activarlo con `git config core.hooksPath .githooks`. La comprobación bloquea habilidades, herramientas MCP, `config.ini`, chats y claves de la carpeta del motor, además de los archivos que mencionen tu carpeta personal.

```text
workroom-agent/
├── main.py                 # punto de entrada: ventana o --cli para la consola (sim_gui/launch.py)
├── agent_sim/              # motor: agente, herramientas, MCP, habilidades, subagentes y consola
├── sim_gui/
│   ├── app.py              # inicio y ventana Qt de respaldo
│   ├── web_host.py         # ventana Chrome/Edge, WebSocket local y páginas
│   ├── bridge.py           # solicitudes de página, chats y transmisión
│   ├── channel_hub.py      # canales de notificación: tarjetas y respuestas
│   ├── webhooks.py         # servidor de webhooks y ejecuciones
│   ├── schemes.py          # esquemas: bloques, enlaces y bloque principal
│   ├── terminal_host.py    # consolas de los chats
│   ├── engine/             # proceso del motor: worker, cola del modelo, slots, hooks, revisión…
│   ├── services/           # configuración, almacenamiento, búsqueda, habilidades, estadísticas, voz, consola, canales…
│   ├── frontend/           # HTML, CSS y JavaScript de la interfaz, traducciones
│   └── builtin_extensions/ # cronología del turno
├── scripts/                # traducciones, recuperación de chats, grabación de demos, comprobación de archivos privados
├── docs/                   # guía, formatos de extensiones y temas, arquitectura, archivos multimedia
├── packaging/              # distribuciones para Windows, macOS y Linux
└── tests/
```

HTML, CSS y JavaScript dibujan la interfaz. Python gestiona los procesos, permisos, archivos, configuración, claves y almacenamiento. No necesitas Node.js ni compilar el frontend.

## Traducciones

Los textos de la interfaz están en [sim_gui/frontend/locales](sim_gui/frontend/locales) y su fuente es `en.json`. Para añadir un idioma, copia `en.json` con el código del idioma como nombre (`pt-BR.json`), traduce los valores y ajusta `languageName`. [scripts/locales.py](scripts/locales.py) comprueba que todos los idiomas estén completos:

```powershell
python scripts/locales.py check            # comprueba todas las cadenas y los mismos {placeholders} en cada idioma
python scripts/locales.py missing todo     # cadenas que faltan en inglés, un archivo por idioma
python scripts/locales.py merge todo       # incorpora los archivos traducidos
```

Encontrarás una guía detallada de cada parte de la aplicación en [docs/GUIDE.es.md](docs/GUIDE.es.md).

## Licencia

[Licencia Apache 2.0](LICENSE). Úsalo, modifícalo y compártelo, también en trabajos comerciales; conserva los avisos de copyright y de licencia.
