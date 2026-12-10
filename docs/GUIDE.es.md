# Workroom Agent — guía detallada

La descripción breve, la instalación y el primer inicio están en el [README](../README.md). Esta guía explica la aplicación por secciones.

Una aplicación de escritorio local en Python para el motor `agent_sim`. Tiene temas claro y oscuro, una barra lateral para espacios de trabajo y chats, y un área de trabajo con pestañas. Usas tu propio motor, tus modelos y tu API.

La interfaz utiliza el proyecto de consola directamente. No duplica la lógica del agente y conserva `config.ini`, `mcp_servers.json`, `.runtime_project` y el código fuente del proyecto.

![Pantalla principal de Workroom Agent](screenshots/home.png)

## Inicio

Inicia una versión publicada como cualquier otra aplicación. En Windows, ábrela desde el menú Inicio o con `Workroom Agent.exe`. En macOS, ábrela desde la carpeta Aplicaciones. En Linux, ejecuta el AppImage o `./workroom-agent`. Consulta el [README](../README.md#download) para saber qué archivo descargar para cada sistema.

Si has clonado el repositorio, ejecuta **`setup.bat`** una sola vez (`./setup.sh` en macOS y Linux) y luego **`start.bat`** (`./start.sh`). El motor está en la carpeta `agent_sim` de este repositorio, así que no hace falta descargar nada más. En Windows, la aplicación se abre en una sola ventana sin consola mediante `pythonw.exe`. La ventana de `start.bat` aparece un instante y se cierra. La opción **Configuración → Acerca de → Crear acceso directo** crea accesos directos en el escritorio y en el menú Inicio que abren la ventana de la aplicación directamente. Cuando la aplicación se ejecuta sin consola, toda la salida se escribe en `agent-sim.log`, en la carpeta de datos. Si el inicio falla, el motivo aparece en un cuadro de mensaje y en `agent-sim-start-error.log`, junto a `main.py`. Para ver la salida a medida que se genera, inicia la aplicación con **`start-console.bat`**.

También puedes iniciarla desde PowerShell en la carpeta del repositorio.

```powershell
.\.venv\Scripts\python.exe main.py
```

Puedes elegir otro motor u otro proyecto al iniciar la aplicación.

```powershell
.\.venv\Scripts\python.exe main.py --engine-path "D:\projects\agent_sim" --project "D:\work\my-project"
```

`--data-dir "D:\agent-sim-data"` permite elegir una carpeta de datos distinta, por ejemplo para un perfil de pruebas independiente.

## Primera sesión

1. En **Configuración → Conexión**, comprueba el endpoint y el «ID del modelo». En el primer inicio se leen de `agent_sim/config.ini` y `AGENT_SIM_*`.
2. Crea un espacio de trabajo con el botón de carpeta de la barra lateral, o elige una carpeta debajo del cuadro de texto.
3. Elige el modelo y el modo de permisos, describe la tarea y pulsa Intro.
4. Las solicitudes de permiso y las preguntas del agente aparecen justo encima del cuadro de texto.
5. El botón del panel derecho abre los cambios de la sesión y de Git, los archivos, las estadísticas, los subagentes y el navegador MCP integrado.

## Espacios de trabajo

Un espacio de trabajo tiene nombre, una o más carpetas y sus propios chats. En la barra lateral se muestran en un árbol. La flecha pliega el espacio, `+` abre un chat nuevo y el clic derecho o `⋯` abre las opciones de editar y eliminar.

La primera carpeta es la principal. Los chats nuevos empiezan allí. Elige otra debajo del cuadro de texto. El agente puede acceder a todas las carpetas del espacio. Se añaden como directorios de trabajo del motor y se incluyen en el contexto. Al eliminar un espacio, sus chats y carpetas quedan en el disco. Los chats sin espacio aparecen en «Sesiones recientes». Puedes mover un chat desde su menú.

Los chats nuevos de un proyecto git pueden trabajar en su propia rama (**Configuración → Agente → Dónde trabajan los chats nuevos en un proyecto git**). Puedes usar una rama por chat o una rama compartida para los chats de un espacio de trabajo. La rama está en una carpeta separada (un git worktree en la carpeta de datos de la aplicación), así que los chats simultáneos no se mezclan y la copia de trabajo del proyecto queda tal como la dejaste. Esa carpeta no contiene los archivos que git ignora, como las dependencias y `.env`. La cabecera del chat muestra la rama. Desde el menú del chat puedes fusionarla con el proyecto o eliminarla junto con su carpeta. Si hay un conflicto al fusionar, el proyecto queda como estaba. Los esquemas y los webhooks tienen el mismo interruptor para cada ejecución.

## Importar sesiones de la consola

**Importar sesión** muestra las sesiones de la versión de consola con un buscador, sin tener que encontrar los archivos por separado. **Elegir archivo…** acepta `conversation.json`, `history.jsonl`, un volcado `/dump` o una exportación de Desktop.

La importación lee el registro por pasos `history.jsonl` porque `conversation.json` contiene solo memoria compactada, con un mensaje del usuario y una respuesta combinada por turno. Se recuperan el razonamiento, el texto entre pasos, las llamadas a herramientas con sus argumentos y resultados completos, los errores, los tokens y el tiempo de trabajo. Los bloques se agrupan como en un chat nuevo. Para un volcado `/dump`, la aplicación busca automáticamente el registro en el archivo del motor.

Los turnos recuperados de una sesión anterior salen de la instantánea y del registro `working_memory`. La CLI recorta allí los resultados a 8000 caracteres y combina el razonamiento del turno. Las inserciones técnicas como `[RESTORED HISTORICAL SESSIONS…]` se ocultan en los mensajes del usuario, aunque el modelo las sigue recibiendo.

Puedes continuar el chat tras importarlo. Para actualizar las sesiones importadas con una versión anterior, impórtalas de nuevo.

## Trabajar en el chat

- **Editar y eliminar.** Pasa el puntero sobre un mensaje para mostrar sus botones. Las mismas acciones están en el menú contextual. Tras editar, el contexto del siguiente turno se reconstruye a partir del historial visible.
- **Reenviar.** En el editor de tu propio mensaje, este botón elimina todo lo que viene después y reinicia el turno.
- **Continuar la generación.** El botón aparece junto a una respuesta interrumpida, por ejemplo por la pérdida de conexión. La respuesta continúa en el mismo mensaje y conserva lo ya recibido.
- **Código.** Los bloques de código tienen un botón para copiar. Puedes ver el resultado renderizado de los bloques `svg` y `html`.
- **Imágenes.** Pega con Ctrl+V o arrastra a la ventana hasta seis imágenes PNG, JPEG, GIF o WebP. Las grandes se reducen a 2048 px. El archivo se guarda en la carpeta de la sesión, el agente lo ve con `view_image` y aparece una miniatura en el chat. Si «Visión» estaba desactivada, se activa sola.
- **Arrastrar y soltar archivos.** Arrastra o pega con Ctrl+V hasta ocho archivos de 20 MB cada uno. Pueden venir de cualquier carpeta, incluso en un chat que usa una carpeta temporal. La página lee el archivo y la aplicación copia el archivo a la carpeta del chat (`runtime/<id>/core/attachments`). El original queda en su sitio. Un archivo de texto de hasta 200 000 caracteres se incluye entero en el mensaje. Si es mayor o binario, el mensaje contiene la ruta a la copia para que el agente la abra con sus herramientas. El botón «+» sigue adjuntando archivos del proyecto.
- **Nuevo chat a partir de aquí.** Usa el botón de bifurcación de un mensaje o la opción del menú contextual. Desde una respuesta, el chat nuevo incluye el historial hasta esa respuesta. Desde tu mensaje, incluye el historial anterior y deja tu texto en el cuadro para editarlo y enviarlo. Una rama desde la última respuesta recibe la memoria del motor tal como está. Desde un punto anterior la memoria se reconstruye con el historial visible. Se copian todos los resultados de herramientas. El chat original se conserva y el nuevo se llama «… · rama».
- **Hora de los mensajes.** Junto a tu mensaje aparece la hora de envío. Junto a la respuesta aparecen la hora de inicio y la duración («14:32 · 2 min 13 s»). Los mensajes de días anteriores muestran también la fecha. La hora está en las exportaciones Markdown/HTML y en la búsqueda. Puedes ocultarla en **Configuración → Apariencia**. Los mensajes anteriores a esta versión carecen de hora.
- **Nueva respuesta en otro chat.** Si un turno acaba en un chat que no está abierto, aparece un punto junto a él en la lista. Al abrirlo, desaparece. Se desactiva en **Configuración → Apariencia**.
- **Tokens junto a la respuesta.** Junto a la hora se ve cuántos tokens leyó el turno en la última solicitud y cuántos escribió, por ejemplo «45,2K → 830 tokens», según el servidor. «≈» indica una estimación si el servidor no envió las cifras. También aparecen en el archivo exportado y se desactivan en el mismo sitio.
- **Caché junto a la respuesta** (**Configuración → Apariencia → Caché del servidor**, activado). Junto a los tokens, «caché 41K · releídos 3,4K» muestra cuánto tomó el servidor de la caché en la primera solicitud del turno y cuánto releyó durante todo el turno. La información emergente desglosa cada solicitud. Si el servidor descartó más del umbral de lo que guardaba tras la solicitud anterior (8000 tokens por defecto), el icono se resalta e indica la causa probable. Puede ser un cambio de modelo, herramientas, prompt de sistema o slot, una compactación o edición del historial, otro chat o subagente que haya ocupado la caché, o un reinicio. El contenido nuevo, como tu mensaje o los resultados de herramientas, no cuenta como pérdida. Las cifras vienen del servidor (`timings.cache_n`/`prompt_n` en llama.cpp, `prompt_tokens_details.cached_tokens` en los compatibles con OpenAI). Si no las envía, no se muestra el icono.
- **Evitar relecturas del prompt** (**Configuración → Agente → Caché del servidor**). Un servidor con caché (llama.cpp con un slot) no relee el chat mientras el inicio de la solicitud sea igual. Cuatro interruptores mantienen ese inicio estable y permiten volver al comportamiento anterior:
  - **Planificar con el mismo prompt y las mismas herramientas** (activado). La solicitud de planificación repite el prompt de sistema, las herramientas y el historial de la solicitud de trabajo. La indicación de planificar se añade al final, tras tu mensaje. Antes, con un prompt y herramientas aparte, el servidor leía toda la conversación dos veces en cada turno. Ahora solo lee el final. Las reglas del motor impiden la escritura al planificar, antes de los hooks y las tarjetas de permisos. Puedes leer archivos si «Leer durante la planificación» está activado. Las demás acciones se bloquean.
  - **Lista fija de herramientas** (activado, se aplica si «Esquemas completos de las herramientas» está desactivado). El agente llama a las herramientas encontradas con `tool_search` mediante `use_tool(name, arguments)`. La lista de herramientas de la solicitud y los nombres de las herramientas diferidas en el prompt de sistema quedan fijos. El chat muestra la llamada a la propia herramienta. Las reglas y los hooks usan su nombre.
  - **Modo de permisos en el prompt de sistema** (desactivado). Cuando cambia el modo «Planificación» o la lista de herramientas que piden permiso, el agente recibe esos datos con tu mensaje (`<permission_state>`). También recibe con el mensaje el aviso de que la planificación está desactivada para este turno. Antes eso figuraba en el prompt de sistema, así que cada cambio de modo o de «Planificación» provocaba la relectura completa.
  - **Títulos de notas en el prompt de sistema** (desactivado). Consulta «Bloc de notas».
- **Caché del chat en el disco del servidor** (**Configuración → Conexión**, desactivado). Solo con llama.cpp iniciado con `--slot-save-path FOLDER`. Antes de dejar el slot a otro chat o subagente, la aplicación guarda la caché del chat actual en el disco del servidor (`POST /slots/<id>?action=save`, un archivo `agentsim-<chat>.bin` por chat). Se carga antes de la siguiente solicitud de ese chat (`action=restore`), sin que el servidor relea la conversación. Las cachés de los subagentes no se guardan. El mínimo es de 8000 tokens y se puede cambiar. El servidor relee antes un chat corto. La aplicación registra qué chat ocupa cada slot en `slot-cache.json` de la carpeta de datos, común a todos los chats. Todo pasa por la cola de solicitudes al modelo. Se conoce el slot si «Slots de llama.cpp» está activado o si el servidor solo tiene uno. La aplicación avisa si un servidor no lo admite y no vuelve a pedirlo. Los archivos quedan en el servidor y ocupan cientos de MB o varios GB por conversación larga. Borrar el chat no borra su archivo. La cronología muestra la barra «Caché del chat desde el disco del servidor» y la información emergente del icono indica cuántos tokens se cargaron.
- **Servidores de modelos que inicia la aplicación** (**Configuración → Servidores de modelos**). Un perfil inicia un servidor en este equipo: la aplicación ejecuta su comando, muestra si el servidor responde, guarda lo que imprime y lo detiene al cerrarse, salvo que el perfil indique dejarlo en marcha; un perfil también puede iniciarse con la aplicación. Para llama.cpp, Strata, Ollama, LM Studio, KoboldCpp y vLLM eliges un ajuste listo (un chat con todo el contexto, varios chats y subagentes, poca memoria de vídeo, solo procesador), el programa, el modelo y el contexto, y la aplicación escribe el comando y lo muestra tal como se ejecutará; «Escribir el comando yo mismo» te lo deja a ti, para otro motor u otra versión. El programa y los modelos se buscan en este equipo: donde lo indica el perfil, en el PATH y donde los instaladores los dejan; luego eliges el modelo de una lista: los modelos de Strata por su familia y versión, los de Ollama, los archivos GGUF de LM Studio, Hugging Face, la caché de llama.cpp y las carpetas que ya usan los perfiles, y los modelos de Hugging Face para vLLM. La mayoría de los modelos que ven imágenes guardan esa parte en un archivo `mmproj` aparte: la aplicación lo busca junto al modelo y avisa cuando falta. «Usar para los chats» pone la dirección del perfil en **Configuración → Conexión**. Los perfiles se quedan en este equipo y nunca viajan en un archivo de configuración.
- **Responder de nuevo.** El botón de la última respuesta genera otra con la misma solicitud. La anterior se guarda como variante (**Configuración → Apariencia**, «Conservar respuestas anteriores», activado). Usa ‹ 2/3 › para cambiar de variante. El chat continúa desde la que se muestra y la memoria del motor se reconstruye para ella. Las ediciones en archivos de las variantes anteriores no se revierten.
- **Elementos visuales en las respuestas** (**Configuración → Agente**, activado). El agente puede dibujar una maqueta, un diagrama o un gráfico pequeño, o mostrar opciones una al lado de otra, directamente en su respuesta con los colores de tu tema. Los botones de un elemento visual insertan una respuesta en el cuadro de texto después de lo que has escrito. Tú la envías. El elemento visual se ejecuta en un entorno aislado y no puede acceder a la aplicación ni a Internet. El botón con el icono de un ojo cambia a la vista de código. Cada solicitud lleva unos 130 tokens para esta función. Las reglas de dibujo solo se envían cuando el agente dibuja.
- **Contenido multimedia en las respuestas** (**Configuración → Apariencia**, activado). Cuando el agente nombra en su respuesta una imagen, un GIF, un vídeo o un audio (`![qué muestra](ruta)`), el chat lo muestra en ese lugar. La ruta es absoluta o relativa al proyecto. Al pasar el puntero sobre una imagen aparece una lupa; un clic la abre en el centro de la ventana, y un clic allí, sobre la imagen o junto a ella, o Esc la cierra. Un botón sobre una imagen mayor que la ventana la muestra a tamaño completo. Con «Reproducir los GIF en el chat» desactivado, un GIF se queda en su primer fotograma hasta que lo abres. La página no carga en absoluto un archivo de la web: lo descarga la aplicación, por defecto solo tras tu clic, porque una dirección escrita por un modelo puede llevar datos que le hicieron filtrar con engaños. «Contenido multimedia de la web» lo cambia a siempre o nunca. Un archivo se reconoce por su contenido, no por su nombre, así que solo se muestra contenido multimedia real.
- **Lista de tareas del agente.** La lista plegable sobre el cuadro de texto muestra lo último registrado con `todo_write`, con un anillo de progreso, la tarea actual y marcas de completado. Se ve mientras quedan tareas. Puedes desactivarla en el mismo sitio.
- **Índice de chats largos.** La barra derecha aparece desde seis mensajes. Muestra tus solicitudes, errores, marcadores y objetivos, con un marco para la parte visible. Haz clic para saltar al mensaje. Se desactiva en el mismo sitio.
- **Dos chats en paralelo** (en el mismo sitio, anchura de 520 px). Haz clic derecho en el chat de la lista y elige «Abrir al lado». El chat activo aparece a la derecha, con un cuadro de texto y un botón de parada. «Convertir en chat principal» intercambia los chats. Un clic derecho en la pestaña de un subagente permite abrirla junto al chat.
- **«Preguntar sobre esto».** Selecciona una parte del mensaje. Aparece un botón encima que la pone como cita en el cuadro de texto (`> …`). Se desactiva en **Configuración → Apariencia → En el chat**.
- **Las rutas de archivos son enlaces.** Una ruta en `código` (`src/app.py`, `src/app.py:42`, `.env`) o un enlace relativo en una respuesta abre el archivo en el panel lateral en la línea correspondiente. Si el chat modificó el archivo, sus cambios se abren en «Cambios». `console.log` y `process.env` no se convierten en enlaces. Se desactiva en el mismo sitio.
- **Atajos del chat.** `Alt+↑` / `Alt+↓` pasan al mensaje anterior o siguiente, y `Ctrl+Tab` / `Ctrl+Shift+Tab` recorren las pestañas sobre el chat. Cámbialos en **Configuración → Atajos de teclado** o desactívalos en **Apariencia → En el chat**.
- **Orden de las pestañas sobre el chat.** Arrastra una pestaña a otra posición en su grupo (borde, fijadas u otras). El orden se recuerda. Se desactiva en el mismo sitio.
- **Entrada por voz** (**Configuración → Entrada por voz**, desactivado). Pulsa el micrófono junto al cuadro de texto y habla. El tiempo de grabación aparece encima. Vuelve a pulsar para insertar el texto reconocido o pulsa `Esc` para cancelar. La grabación (WAV, 16 kHz, mono) solo se envía al servidor de reconocimiento configurado: whisper.cpp (`whisper-server -m ggml-small.bin --port 8178`, dirección `http://127.0.0.1:8178/inference`) o uno compatible con OpenAI (`…/v1/audio/transcriptions`, como faster-whisper-server, speaches o LocalAI). No se usa el reconocimiento del navegador porque Edge envía el audio a la nube de Microsoft. Puedes enviar el texto reconocido al instante.
- **Lectura de respuestas en voz alta** (**Configuración → Entrada por voz**, desactivado). Un botón bajo una respuesta la lee y, al pulsarlo otra vez, se detiene; se omiten el código, los enlaces y las tablas. Las voces del sistema hablan en este equipo sin servidor, y no se usan las voces en línea del navegador. O indica un servidor de voz con una dirección de estilo OpenAI (`…/v1/audio/speech`, como Kokoro-FastAPI, openedai-speech o LocalAI): el texto va solo allí, por partes. Cada respuesta nueva puede leerse al instante.
- **Marcadores.** Marca un mensaje con su botón de marcador o desde el menú contextual. Aparece una barra a la izquierda. El botón de la cabecera abre los marcadores de este chat. «Marcadores», al pie de la barra lateral, abre los de todos los chats. Haz clic para abrir el chat en ese mensaje.
- **Paleta de comandos** (`Ctrl+Shift+P`). Busca cualquier acción (chat nuevo, búsqueda, planificación, modo de permisos, cambio de modelo, exportar, archivar, compactar el contexto, papelera, bloc de notas, etc.) o ajuste. Elige con las flechas y ejecuta con Intro. El ajuste se resalta en su pestaña.
- **Atajos de teclado** (`F1`). Todos los atajos en una página. Cambia los de la paleta y la referencia en **Configuración → Atajos de teclado**. F1–F12 también funcionan sin Ctrl.
- **Flecha hacia arriba.** En un cuadro de texto vacío recupera los mensajes anteriores del chat, de más reciente a más antiguo. ↓ vuelve en el sentido contrario, como en un terminal. El texto que has escrito no se sustituye. Se desactiva en **Configuración → General**.
- **Detener razonamiento.** Mientras el modelo razona, aparece un botón debajo del cuadro de texto. Cada subagente tiene su propio botón en su pestaña y solo afecta a ese subagente. El botón principal solo afecta al agente principal. El flujo de respuesta se detiene, el turno continúa y el razonamiento recibido se queda en el chat. Elige cómo continuar en **Configuración → Agente → Interrupción del razonamiento**:
  - **Automático** (predeterminado). Usa «Terminar el razonamiento» si este llega dentro de la respuesta en `<think>` (llama.cpp), o «Enviar un mensaje al modelo» en los demás casos.
  - **Terminar el razonamiento.** La misma respuesta vuelve al modelo con el bloque de razonamiento cerrado y una frase final en su voz («El usuario ha detenido mi razonamiento…»). El modelo continúa la respuesta o llama a una herramienta. El servidor ya tiene todo en la caché y no relee nada. Debe poder continuar su último mensaje. llama.cpp puede hacerlo salvo que se haya iniciado con `--no-prefill-assistant`.
  - **Enviar un mensaje al modelo.** Se añade un mensaje al final con el razonamiento producido y la petición de actuar enseguida. Puedes cambiar el texto en la configuración. `{reasoning}` indica dónde va el razonamiento. La conversación previa permanece en la caché.
  - **Desactivar razonamiento.** Añade el mensaje y desactiva el razonamiento, como antes. Si el servidor pone el nivel de razonamiento al principio del prompt (Strata, gpt-oss), obliga a releer todo el contexto. Las tres primeras opciones conservan los ajustes de la solicitud.
- **Subsesiones.** El agente puede iniciar una sesión aparte con `start_session`, como pedir ayuda a un compañero. Redacta la tarea en detalle. La carpeta predeterminada es la del chat o una de las del espacio. El inicio pide permiso como cualquier acción. La sesión nueva se marca con ↳ en la lista y «Abrir sesión» la abre desde la llamada. `session_status` muestra al agente el estado y la última respuesta.
- **Subagentes en segundo plano** (**Configuración → Subagentes**, «Permitir subagentes en segundo plano», activado). Si lo desactivas, `delegate_task` y `continue_subagent` no tienen el parámetro `background`. El agente principal espera siempre el resultado, aunque la definición pida ejecutar en segundo plano. En un modelo local con un slot, ambas secuencias ya se ejecutan por turnos. Las llamadas a otros modelos (`call_model`) siguen llegando a sus servidores.
- **Consola del chat** (**Configuración → Consola**, activado). El botón de la barra superior (o ``Ctrl+` ``) abre «Consola». El shell activo de este chat (PowerShell en Windows, en otros sistemas pwsh o bash) conserva la carpeta, las variables y el entorno activo entre comandos. `Enter` ejecuta, `Shift+Enter` añade una línea, `↑`/`↓` recuperan comandos anteriores, `Ctrl+C` detiene (el shell se reinicia en la misma carpeta) y `Ctrl+L` limpia. Si hay un comando en ejecución, la línea va a su entrada, por ejemplo para responder a una pregunta del programa. El agente:
  - ve con tu siguiente mensaje los comandos que ejecutaste desde el mensaje anterior y su salida (`<terminal_activity>`, hasta 6000 caracteres, los más recientes primero). Se puede desactivar.
  - ejecuta comandos con `terminal_run`. Cada uno requiere permiso como `run_command`. Sus comandos se marcan como «agente» y la pestaña aparece sin robar el foco. Tras un máximo de 600 segundos, la consola se reinicia.
  - lee toda la consola con `terminal_read`.
  La consola está disponible en un chat nuevo antes del primer mensaje y se abre en la carpeta elegida. El primer mensaje la vincula al chat nuevo y envía al agente lo que ejecutaste. Las herramientas de consola del agente se desactivan por separado («El agente puede trabajar en la consola»). Detener un turno también detiene su comando. Borrar el chat cierra la consola.
- **Clic derecho.** Los campos de texto permiten cortar, copiar, pegar y seleccionar todo. El texto seleccionado se puede copiar.
- **Subagentes.** Cada uno recibe una pestaña junto a **Code**. Ciérrala con la cruz y recupérala en la fila sobre el chat. Mientras usa una herramienta, la cabecera muestra «Detener la herramienta actual: nombre». Solo se interrumpe esa llamada. Si escribes un motivo, el subagente lo recibe como resultado y continúa sin la herramienta. «Cancelar» detiene al subagente entero. «Responder ahora» pide al subagente su respuesta de inmediato: la herramienta en ejecución se detiene, las siguientes llamadas a herramientas se rechazan y escribe su informe con lo que tiene. Su tarea no se cancela.
- **Sesiones.** El menú contextual permite cambiar nombre y descripción, fijar, archivar, exportar, mover al espacio, eliminar y «Usar».
- **Varios chats a la vez.** Ctrl y clic seleccionan un chat. Shift y clic seleccionan el intervalo hasta el último seleccionado. Si hay selección, un clic normal también selecciona. La barra que aparece permite archivar o desarchivar, fijar, mover a un espacio o a la papelera (con confirmación), seleccionar todos los chats visibles o quitar la selección. Esc también quita la selección. Los chats en ejecución no pasan a la papelera y se muestra un aviso.
- **Papelera.** La sesión eliminada llega a la papelera con su carpeta del motor y el borrador. Ábrela con el botón sobre la lista de sesiones y restaura con un clic. Se elimina definitivamente tras 30 días (**Configuración → General**). La base de chats se copia cada día a `backups` de la carpeta de datos. Se guardan siete copias. La ventana indica para cada copia qué chats no están en la lista ni en la papelera y permite restaurarlos. Se reconstruye la memoria del motor con sus mensajes.
- **Exportación.** Exporta Markdown para leer o enviar, una página HTML que se abre sin conexión en cualquier navegador (Markdown se renderiza con copias integradas de marked y DOMPurify), o JSON para reimportar. El documento distingue el usuario, el agente, los mensajes durante el trabajo y los automáticos. Las llamadas incluyen argumentos y resultados (los largos se recortan a 20 000 caracteres). Los subagentes van en una sección aparte.
- **Buscar en todos los chats.** `Ctrl+K` busca en nombres y contenido: tus mensajes, respuestas del agente, llamadas con argumentos y resultados, y conversaciones de subagentes. Todas las palabras deben aparecer en el mismo sitio, sin distinguir mayúsculas. Haz clic para abrir la sesión y resaltar el mensaje encontrado.
- **Filtros de búsqueda.** Bajo el buscador (`Ctrl+K`), «Marcadores» muestra solo mensajes marcados y «Errores de herramientas» solo llamadas fallidas. También puedes filtrar por periodo (hoy, 7 días, 30 días) y carpeta de proyecto. Funcionan sin texto, por ejemplo para ver los errores de la última semana.
- **Límite del turno** (**Configuración → Agente**, desactivado). Tras el tiempo fijado (30 minutos) o el número de llamadas del agente principal (100), se pregunta antes de la siguiente llamada. Elige «Continuar», «Detener el turno» o «Responder ahora sin herramientas» en la tarjeta o mediante botones de Telegram. También se envía una notificación. «Continuar» concede otro periodo o número de llamadas igual. Escribir un texto también continúa el turno y se lo pasa al agente. Ahí se configura cuánto esperar y qué hacer sin respuesta.
- **Detección de bucles** (en el mismo sitio, activado). En la tercera llamada seguida a la misma herramienta con los mismos argumentos, el agente recibe una sugerencia de cambiar de enfoque. En la quinta, el turno se pausa y te pregunta. Si no respondes en cinco minutos, se le indica que probablemente está en un bucle. Deja de llamar a herramientas y cuenta qué intentó y dónde se atascó. En un subagente se bloquea directamente la llamada repetida. Puedes cambiar las cifras y la espera.
- **Objetivo: `/goal condition`**. El agente empieza en el acto y sigue turno tras turno. Una comprobación después de cada turno decide si se ha alcanzado el objetivo. Si falta algo, se indica al agente y este sigue solo. El mensaje lleva «Hacia el objetivo». Si el objetivo se logra o es imposible, se retira, el chat muestra el motivo y llega una notificación.
  - `/goal` muestra la condición, el tiempo, los turnos, las comprobaciones y la última decisión. `/goal clear` (también `stop`, `off`, `reset`, `none` o `cancel`) retira el objetivo. Un nuevo `/goal` sustituye al anterior. Hay uno por chat y se conserva tras reiniciar.
  - Sobre el cuadro de texto, el panel del objetivo muestra condición, estado y última comprobación. Haz clic para ver detalles, pulsa × para retirarlo o «Continuar» para quitar la pausa.
  - El objetivo se pausa hasta tu próximo mensaje si un turno se detiene o falla, el agente pasa varios turnos seguidos sin herramientas (3), se llega al límite (30, 0 para ilimitado) o la comprobación se queda sin respuesta tres veces. Mientras corren comandos en segundo plano o subagentes, la comprobación espera un turno tras el cual ya no quede nada en ejecución.
  - **Quién comprueba** (**Configuración → Agente → Objetivo**). Por defecto, el modelo del chat recibe la última solicitud con las mismas herramientas y ajustes, más su respuesta y la pregunta de si se logró el objetivo. Devuelve JSON con el estado (logrado, no logrado o imposible) y el motivo. Si el servidor tiene el chat en la caché, solo lee la pregunta, que no queda en la memoria. Puedes elegir un modelo de «Otros modelos» para otra perspectiva. Recibe la conversación como texto.
  - La comprobación solo ve el chat y no ejecuta comandos, así que usa una condición comprobable en la salida, por ejemplo «`npm test` pasa y no se han cambiado las demás pruebas».
- **Tareas programadas** (**Configuración → Programación**). Un prompt arranca solo en una fecha y hora, cada día, ciertos días o cada N minutos (a partir de 5). Puede abrir un chat nuevo por ejecución en la carpeta elegida o en una temporal, o usar un chat seleccionado. Si está ocupado, espera a que acabe el turno. El mensaje muestra «Programado: nombre» y no cambia el chat en pantalla. Cada tarea tiene un interruptor, «Ejecutar ahora» y las fechas de la última y próxima ejecución. Funciona con la aplicación abierta. Las ejecuciones perdidas no se recuperan. El interruptor general está ahí mismo.
- **Resultados grandes de herramientas.** Un resultado demasiado grande para el modelo se guarda entero en un archivo de la carpeta del chat, y el agente recibe su comienzo y la ruta del archivo, de modo que lee el resto por partes. Con la compactación automática desactivada, un resultado llega entero hasta unos 20 000 tokens (una cuarta parte de la ventana si el contexto es menor), de uno mayor se muestra esa cantidad desde el comienzo, un lote de llamadas ocupa como máximo la mitad del contexto, y los resultados que no caben en el espacio restante se muestran más cortos. Con la compactación activada, un resultado de más de 50 000 caracteres deja una vista previa corta. En el chat ves el resultado completo en cualquier caso.
- **Qué conserva la compactación.** Fija un mensaje desde sus botones o su menú («Conservar al compactar») y cada resumen lo llevará palabra por palabra; un chat admite hasta 30 mensajes fijados, que juntos ocupan como máximo una octava parte del contexto. En **Configuración → Agente**, «Qué conserva la compactación» es tu indicación permanente de qué conserva entero un resumen y qué acorta; `/compact` seguido de texto lo indica para una sola compactación. El resumen tiene una sección de pistas (lo observado y aún no investigado) y enumera los archivos donde se guardan los resultados grandes. Los mensajes que un resumen sustituye se guardan enteros en la carpeta del chat (activado de forma predeterminada), y al agente se le dice dónde buscarlos.
- **Disponibilidad de un comando en segundo plano.** `run_command` recibe `wait_for`, una expresión regular sin distinción de mayúsculas para lo que imprime el servidor al estar listo (por ejemplo `Listening on|ready in`), y `wait_timeout` (60 segundos por defecto y hasta 600). El comando empieza en segundo plano y la llamada espera la línea. Devuelve `ready: true` con la línea y el final de la salida, o `ready: false` con el motivo si el comando terminó antes o se agotó el tiempo. Si el comando falla justo después de hallar la coincidencia, por ejemplo porque el shell repite el comando en su error, también devuelve `ready: false`. Así el agente no tiene que adivinar la espera ni consultar repetidamente la salida.
- **Comandos en segundo plano.** Si los hay, debajo del cuadro de texto aparece «en segundo plano: N». Abre la lista con estado, hora, código de salida, salida y «Detener». El agente se entera de la detención enseguida o con el siguiente mensaje. La aplicación pide confirmación para cerrarse con comandos activos, pues se detienen junto con el motor. Cuando el agente explica en pocas palabras para qué sirve un comando («Servidor de desarrollo para el sitio»), esas palabras se muestran como encabezado del comando en el chat, en la lista «Comandos en segundo plano» y en la tarjeta de permiso, y siempre se muestra también el comando.
- **Pregunta sin respuesta.** Si no respondes a `ask_user` en el tiempo elegido (**Configuración → Agente**, 10 minutos por defecto, al menos uno, o «Esperar la respuesta»), se retira la pregunta y el agente continúa solo. Al final explica qué supuso. Se muestra una cuenta atrás en la tarjeta. No afecta a las solicitudes de permiso.
- **Notificaciones de Telegram** (**Configuración → Notificaciones**, desactivado por defecto). Necesitas el token de tu bot de @BotFather y el ID del chat. El agente recibe `send_notification` (texto, Markdown o HTML de Telegram, con texto plano si el formato falla) y la instrucción de avisar antes de una acción que pide permiso, antes de una pregunta y después de una tarea larga. El aviso enumera las herramientas que piden permiso en ese momento. Si el agente no avisa, la aplicación lo hace al mostrar una pregunta o solicitud de permiso. La aplicación envía el mensaje y cifra el token como la clave de API. El token no llega al agente, a la página ni a los chats. «Enviar una prueba» comprueba la configuración.
- **Preguntas con opciones.** `ask_user` admite `options`, de dos a seis respuestas cortas. Aparecen como botones en la tarjeta y se eligen con las teclas 1–9 si el cursor está fuera del cuadro de texto. Se puede escribir una respuesta propia. En Telegram hay botones bajo el mensaje. Se indica al agente que proponga opciones cuando haya varias respuestas posibles.
- **Respuestas desde Telegram** (mismos ajustes, «Responder a las preguntas del agente desde Telegram», activado). La pregunta (`ask_user`) llega como mensaje con espacio para responder o con botones. La respuesta va al agente, en el chat figura «Respuesta recibida desde Telegram» y en el teléfono «✅ Respuesta enviada al agente». Si solo hay una pregunta pendiente, vale un mensaje normal. `/skip` o `-` la omiten, `/status` muestra las pendientes y `/help` (o `/start`) da ayuda. Los comandos no cuentan como respuestas. Solo se aceptan mensajes del chat configurado mientras la pregunta está abierta. Los antiguos y las respuestas a preguntas cerradas no llegan al agente. Usa el ID numérico del chat privado con el bot. Se consulta al bot solo mientras hay una pregunta pendiente.
- **Permisos desde Telegram** (mismos ajustes, «Aprobar acciones desde Telegram», activado). La solicitud llega con «✅ Aprobar», «❌ Denegar» y el detalle de la acción (comando, ruta o herramienta). Un botón solo funciona para su tarjeta abierta y si lo pulsas en el chat privado del bot. Responder en la aplicación quita los botones del teléfono. Un botón antiguo indica que la pregunta ya está cerrada. El texto no concede permiso. Si la aplicación está en primer plano, se espera 30 segundos y solo se envía si todavía no has respondido.
- **Notificaciones de Windows** (**Configuración → Notificaciones**, activado). Si la ventana está minimizada o en segundo plano, «Listo: chat» muestra el comienzo de la respuesta y el tiempo del turno. «Tu agente tiene una pregunta» o «Se necesita permiso» no desaparecen solos. Haz clic para abrir el chat. Hay interruptores por tipo, «Con sonido» (desactivado) y «Mostrar una prueba». Vienen de la propia app, con su nombre y su logo, no del navegador que dibuja la ventana.
- **Mensaje mientras trabaja el agente.** Por defecto espera a que termine el paso actual sin interrumpir el razonamiento. Se entrega tras la siguiente llamada a una herramienta o de inmediato durante la planificación. Si el agente ya está escribiendo su respuesta final, el mensaje inicia el siguiente turno y no se pierde. La interrupción inmediata de antes se recupera en **Configuración → Agente**.
- **Recuperar mensaje.** Si un mensaje enviado durante el trabajo espera el final del paso actual, lleva la etiqueta «esperando a que termine el paso del agente» y el botón «Recuperar mensaje». El botón lo quita del chat y lo devuelve al cuadro de texto antes de que llegue al agente. Si ya lo recibió, el mensaje queda y la aplicación indica que es demasiado tarde. Los dos botones, «Recuperar» y «Enviar ahora», están en el propio mensaje, y un mensaje recuperado vuelve con sus imágenes y archivos.
- **Borradores en la lista de chats.** Un lápiz marca el chat con texto sin enviar, excepto si está abierto. Desactívalo en **Configuración → Apariencia**.
- **Archivos del turno y reversión.** Las respuestas de turnos que han modificado archivos con herramientas de escritura o edición, incluso mediante subagentes, tienen «Archivos de este turno». La tarjeta de cambios enlaza los archivos del último turno. La ventana lista los archivos y las diferencias respecto al estado previo. Pulsa «Revertir este turno» dos veces para recuperar las copias tomadas antes de escribir y eliminar los archivos creados. Los turnos posteriores con ediciones también se revierten y la ventana indica cuántos. Primero se comprueba el plan completo. Si después del agente modificó el archivo un comando, un editor o tú, la reversión no empieza ni sobrescribe nada. Este mecanismo no copia ni revierte los cambios de comandos de consola. Se informa al agente de la restauración.
- **Revertir los cambios de comandos** (**Configuración → Agente → Cambios en archivos**, «Copiar archivos antes de los comandos de consola», activado). Antes de `run_command`, se guarda el estado de los archivos del proyecto en un repositorio Git oculto del chat, en su carpeta del motor (`runtime/<id>/core/shadow.git`). El `.git` del proyecto queda intacto y el proyecto no necesita su propio repositorio. Tras el comando se guarda el contenido previo de los archivos cambiados. Así, «Revertir este turno» revierte también los cambios de un formateador, generador, `git checkout` u otro comando, elimina lo que creó y restaura lo que borró. Se requiere Git. Los comandos en segundo plano no se siguen. No se hacen copias de carpetas con más de 20 000 archivos, sin contar `node_modules`, `.venv`, `build` y similares.
- **Revisar ediciones por fragmentos** (en el mismo sitio, desactivado). Antes de `write_file`, `edit_file` o `multi_edit` en un archivo de proyecto, una tarjeta muestra las diferencias por fragmentos. Puedes marcar o desmarcar cada uno y añadir un comentario para el agente. Solo se escriben los aceptados. El agente sabe cuáles se rechazaron. «Aceptar todo» aplica toda la edición y «Rechazar todo» la deniega. Solo se aplica al agente principal. Por defecto también se muestra en acceso completo.
- **Se perdió la conexión con el servidor del modelo** (**Configuración → Conexión**, activado). Si el turno se corta por la red o el servidor (sin conexión, reinicio de conexión, espera agotada o error 5xx), se retoma automáticamente en 10 segundos, hasta tres intentos. Puedes cambiar el número y la pausa. Cada intento se marca en la respuesta interrumpida. La notificación de finalización no llega mientras tanto.
- **Modelo de respaldo** (en el mismo sitio, «Ninguno» por defecto). Si se agotan los intentos, el chat sigue con un perfil de «Otros modelos», con su dirección, modelo, proveedor y clave. La clave no llega a la página. La aplicación comprueba cada minuto el servidor principal. Cuando responde, el siguiente turno lo usa y se indica en el chat.
- **Desglose del contexto** (el panel Estadísticas) es la extensión integrada `context-breakdown` en `sim_gui/builtin_extensions`. Se ejecuta en el mismo entorno aislado que las extensiones propias y solo ve el contexto, el estado y las estadísticas del chat. Se desactiva en **Configuración → Extensiones** («Integradas»). Una barra y varias filas muestran los mensajes y cuántos son resultados de herramientas, esquemas de herramientas integradas y MCP, prompt de sistema, catálogo de habilidades, archivos de memoria (instrucciones y notas del proyecto y bloc de notas), reserva para la compactación automática y espacio libre. Puedes ampliar las listas de herramientas y archivos de memoria. Las herramientas diferidas que esperan `tool_search` se muestran aparte, pues no ocupan contexto. Tras cada turno, el motor lo estima y lo ajusta con las respuestas del servidor. «Contar con precisión» usa el tokenizador del servidor (`/tokenize` en llama.cpp y Strata). También hay «Compactar ahora».
- **Extensiones** (**Configuración → Extensiones**). Las integradas («Desglose del contexto» y «Cronología del turno») están activas desde el inicio. Se desactivan desmarcando la casilla y no se pueden eliminar. Para un bloque propio, crea `extensions/<id>` dentro de la carpeta de datos con `extension.json` y `block.js`. El manifiesto indica una o varias ubicaciones: `activity` en el panel Estadísticas, `panel` en la pestaña Extensiones del panel lateral (se puede fijar), `tab` en una pestaña junto a **Code**, `composer` en una línea debajo del campo de mensaje. El bloque puede pedir abrir su pestaña (`AgentSim.openTab()`), pero solo se dibuja en su propio marco con título. Se ejecuta en una ventana aislada (`extension.html`) sin red ni acceso a la aplicación, su token o los archivos. Solo recibe lo indicado en el manifiesto (`session`, `stats`, `context`, `tools`, `changes`, `messages`, `server`, `timeline`). En la configuración ves los datos permitidos, con la conversación destacada. Activa la casilla para usar una extensión nueva. Los botones de un bloque pueden pedir que la aplicación vuelva a contar el contexto del chat abierto, lo cuente con precisión o lo compacte. Solo se permiten las acciones declaradas (`actions`), que aparecen bajo «Puede: …». Hay tres ejemplos (`context-bars`, `tool-usage` y `context-line`, una línea debajo del campo de mensaje que al pulsarla abre su propia pestaña) y «Copiar documentación para una IA». El formato está en [docs/EXTENSIONS.en.md](EXTENSIONS.en.md) para que otra IA pueda escribir un bloque.
- **No reducir el contexto entre mensajes** (**Configuración → Agente**, activado). En `agent`, un turno terminado queda entero en el historial: las llamadas a herramientas, sus resultados y la respuesta, sin razonamiento. Esto persiste al reiniciar el motor. El agente ve lo que hizo de verdad y lo que devolvieron las herramientas, y el servidor del modelo encuentra la conversación en su caché; el contexto crece más deprisa, así que en chats largos ayuda compactarlo. Con la casilla desactivada solo queda el texto final y el contexto del siguiente mensaje es menor, pero tras varios turnos del tipo «pedido, hecho» un modelo puede empezar a informar de trabajo que nunca hizo. Una respuesta que llegó sin una sola llamada a herramientas lleva la marca **sin herramientas**.
- **Ventana de configuración.** Cambia su tamaño desde la esquina inferior derecha. Maximízala con el botón de la barra de título o haciendo doble clic en ella. El tamaño se recuerda. Las pestañas se agrupan en Aplicación, Modelo, Agente y Herramientas.
- **Buscar en la configuración.** El cuadro encima de las pestañas (`Ctrl+F` en la ventana de configuración) busca en nombres, descripciones y pestañas. Al elegir un resultado se abre su pestaña y se resalta el ajuste. Un ajuste distinto del predeterminado aparece como «modificado» con el botón «restablecer». La información emergente muestra el valor predeterminado de la aplicación o de `config.ini` del motor.
- **Pestañas sobre el chat.** Las pestañas del navegador y cambios quedan en su lado al desplazar, a la izquierda después de **Code** o a la derecha en el borde. Elige el lado en **Configuración → Apariencia → Pestañas sobre el chat** o con un clic derecho en la pestaña. Para una pestaña de subagente o extensión, elige «Fijar a la izquierda» o «Fijar a la derecha». Así no se desplaza con las demás y pierde la cruz de cierre. «Desfijar» la devuelve a su sitio. Los subagentes se fijan por nombre en todos los chats. En la misma configuración están la lista y los botones para desfijar.
- **Cambios en una pestaña.** El botón con un marco en «Cambios» o en las diferencias abiertas de un archivo abre una pestaña encima del chat. A la izquierda aparecen los archivos de la sesión o de Git con su número de líneas. A la derecha, las diferencias del archivo elegido a todo el ancho. La lista sigue los cambios nuevos y la vista de diferencias se actualiza cuando cambia el archivo. Con «Abrir cambios en una pestaña» (**Configuración → Apariencia**), «Ver cambios» también abre esa pestaña. Se mantiene al cambiar de chat y muestra los cambios del nuevo.
- **Una caché KV por chat** (**Configuración → Conexión**, «Slots de llama.cpp», desactivado). Cada chat conserva su slot del servidor (`id_slot` en la solicitud). Los subagentes ocupan los libres y después los de chats que llevan tiempo cerrados. Si todos están ocupados, cede su slot el chat que lleva más tiempo sin abrirse. Usa `llama-server -np 4` para habilitar varios. El contexto se reparte (`ctx-size / np` en cada uno) a menos que el servidor se haya iniciado con `--kv-unified`. La aplicación pregunta al servidor cuántos slots tiene (`/props` → `total_slots` o `/slots`), sin inferirlo del nombre del proveedor. Los servidores que no los informan, como Strata, reciben las solicitudes como antes. El número aparece en «Desglose del contexto».
- **Tamaño de la ventana.** La aplicación se abre donde y como estaba al cerrarse. Si estaba maximizada, se abre maximizada. La posición guardada se comprueba con los monitores conectados. El mínimo es 640×420, y la ventana cabe entera en la pantalla. Si se desconecta su monitor, pasa al centro del principal.

## Estadísticas y paneles

**Estadísticas de todos los chats** (**Configuración → Estadísticas**. Desactiva la página en **Apariencia → En el chat**). Para 7, 30 o 90 días: turnos, tokens leídos y escritos, tiempo, proporción de prompts leídos de la caché y cantidad de caché perdida. La gráfica por día muestra tokens leídos y escritos, tiempo, turnos o caché, con información emergente en las barras. La tabla por modelo muestra turnos, tokens, tiempo, tok/s para todo el turno y caché. La página muestra los turnos más largos y los chats con más tokens. Haz clic para abrir el chat en esa respuesta. Se cuentan los datos del agente principal ya guardados con cada respuesta. Las anteriores al recuento de tokens solo aportan tiempo. Desde esta versión se guarda el modelo con la respuesta. Las anteriores usan el modelo del chat.

**Cronología del turno** es una extensión integrada con su pestaña encima del chat. Se desactiva en **Configuración → Extensiones**. Tiene carriles para «Modelo» (espera, lectura del prompt, razonamiento y generación), «Herramientas», «Tú» (espera de permiso o respuesta) y cada subagente. Las barras siguen el eje temporal y las llamadas en paralelo van en filas separadas. Arriba aparecen los últimos turnos con una barra pequeña, el total y la proporción por actividad, el tiempo de «otros» para motor y aplicación y la proporción de prompts servida desde caché. La información emergente indica inicio y duración. En la lectura añade cuánto se leyó de la caché y la causa de la pérdida. Ajusta la escala con «−», «Ajustar al ancho», «+» o Ctrl y la rueda. El turno en curso se actualiza solo.

Debajo del cuadro de texto se ven un anillo de uso del contexto, los tokens y la velocidad. Pulsa para abrir las estadísticas: contexto, tiempo de trabajo, velocidad, tokens de entrada y salida, llamadas y cambios en archivos. El tiempo de trabajo incluye la espera de herramientas y permisos. La velocidad solo usa el tiempo de generación, sin espera ni lectura del prompt.

Con Strata aparece «Servidor del modelo» con sus datos de `/metrics`. Muestra la fase (lectura del prompt con barra y porcentaje, razonamiento o escritura), velocidad de generación y lectura, proporción de borradores aceptados y aciertos de caché, carga de GPU, memoria de vídeo, CPU, RAM y gráfica de velocidad. La fase también se ve en la línea de estado bajo el cuadro de texto. Durante el trabajo se actualiza cada 1,5 segundos. Los servidores sin `/metrics` se consultan con poca frecuencia y no tienen panel propio.

El proveedor «Auto» consulta `/health`. Si devuelve `"service": "strata"`, el motor trabaja como con Strata y envía `reasoning_effort` (low/medium/high o `none` sin razonamiento). En otro caso, una dirección con `/v1` se trata como llama.cpp, como antes. El proveedor y el nivel de razonamiento figuran en el panel de actividad.

**Parámetros de generación** está en **Configuración → Generación**. Arriba hay ajustes predefinidos («Valores predeterminados del servidor», «Preciso», «Equilibrado», «Creativo», que solo cambian temperatura, top-p, top-k y min-p) y un resumen de lo que va en cada solicitud. Debajo están «Aleatoriedad», «Repetición» y «Longitud y reproducibilidad». Cada parámetro tiene un control deslizante con su valor exacto y «valor personalizado». Si se desactiva, no se envía el parámetro y la fila muestra en gris el valor del servidor (de `/props` en llama.cpp y Strata). En «Avanzado» puedes añadir campos JSON, que se validan al escribir. No puedes cambiar `messages`, `model`, `tools` ni `stream`. Los valores se añaden al cuerpo de cada solicitud (turno principal, planificación, subagentes y continuación tras «Detener razonamiento») y sustituyen a los que pone el motor. La penalización por repetición se envía como `repetition_penalty` y como `repeat_penalty` (nombre de llama.cpp). Se aplican a partir del siguiente mensaje sin reiniciar.

«Una solicitud al modelo a la vez» (**Configuración → Conexión**, activado por defecto) pone en cola las generaciones de los chats, subagentes y fases mediante un archivo de bloqueo común en la carpeta de datos. Mientras se espera, debajo del cuadro de texto aparece «Esperando a que el modelo quede libre». Las listas de modelos y comprobaciones de estado no hacen cola.

El contexto se obtiene al iniciar la sesión. Para llama.cpp y Strata se lee `/props` o `/slots` (el tamaño asignado, sin usar `n_ctx_train` de la lista), para otros `/v1/models` y para Ollama `/api/show`.

El chat sigue el final hasta que te desplazas hacia arriba. Vuelve a seguirlo al bajar. Abrir llamadas, cargar imágenes y ampliar el cuadro de texto no interrumpen el seguimiento.

Los bloques `svg` y `html` se pueden renderizar. El botón junto a «Copiar» sustituye el código por su resultado con animaciones y scripts. Se muestra en un marco aislado (`sandbox="allow-scripts"` sin origen compartido). El marco no puede acceder a la ventana, su token ni los servicios HTTP locales y solo puede cargar recursos HTTPS.

El menú **Opciones**, debajo del cuadro de texto, incluye los interruptores «Planificación» e «Investigar» (en el modo `agent`) y el ajuste «Prompt de sistema» del chat, y el número del botón indica cuánto de ello está activado: la investigación y un prompt de sistema elegido. «Planificación» activa o desactiva una fase de planificación separada a partir del siguiente mensaje, sin reiniciar el motor. El plan aparece como paso `planning` entre las llamadas. El número de **Configuración → Agente** queda como respaldo. Ahí puedes desactivar la detección automática.

Al terminar, todo lo anterior al texto final (texto intermedio, razonamiento y llamadas) se pliega en «Trabajo · tiempo · N llamadas». Haz clic para desplegar. Cierra la tarjeta de archivos modificados con la cruz y recupérala con el botón de la cabecera.

La chincheta coloca la pestaña actual del panel junto al chat. Puedes fijar varias. La flecha de cada cabecera las pone a izquierda o derecha.

## Herramientas, MCP y permisos

**Configuración → Herramientas** muestra todas las herramientas con descripciones, búsqueda e interruptores. La aplicación consulta la lista al motor en segundo plano y la guarda en caché, sin crear un chat. El motor responde aunque el servidor del modelo esté apagado.

**Configuración → Servidores MCP:**

- La aplicación incluye tres servidores. **network** da al agente acceso a Internet mediante `http_request` (páginas como texto limpio, JSON, redirecciones, proxies y sesiones con cookies), `dns_lookup` y `check_internet`. Queda activado tras la configuración del primer inicio, salvo que lo desmarques durante ese proceso. **browser** maneja tu Chrome o Edge. Puedes ver cómo lo maneja en el panel derecho. **desktop-pilot** ve y maneja el escritorio en Windows y Linux. Estos dos servidores siguen desactivados hasta que los selecciones.
- **Direcciones locales.** Las herramientas de red solo abren un servicio de este equipo o de tu red local (un router, un NAS, un servidor de modelos local) con tu permiso. La primera vez que el agente quiere una dirección así, una tarjeta muestra la dirección y la solicitud: elige «Permitir una vez», «Permitir durante la sesión» o «Permitir siempre esta dirección». Las direcciones permitidas siempre y las que añadas tú (`nas.local`, `192.168.1.20:8080` o una red entera como `192.168.1.0/24`) aparecen en **Configuración → Permisos → Direcciones locales**, donde también puedes quitarlas. En Acceso completo el agente no pregunta. Las direcciones de metadatos de la nube siguen bloqueadas en cualquier modo.
- Añade un servidor con el formulario o pegando JSON con la clave `mcpServers`. Puedes editar, eliminar o restaurar servidores.
- Consulta el estado, el error y las herramientas de cada servidor. El reinicio se aplica a la sesión actual. Si no hay sesión, se comprueba en segundo plano.
- Marca «Sin confirmación» para una herramienta o permite todo el servidor. Si permites el servidor entero, puedes desmarcar una herramienta para que siga preguntando.
- Define reglas para llamadas concretas con coincidencia exacta de argumentos.

Crea una regla desde la tarjeta con **Permitir siempre esta herramienta** o **Permitir siempre esta llamada**. Entra en vigor enseguida en las sesiones activas. Los ajustes se guardan en Desktop y el archivo del motor queda intacto.

**Denegar siempre** en la tarjeta bloquea la herramienta, los comandos con el mismo prefijo (`run_command(git push*)`) o la ruta. La regla se añade a `deny` (**Configuración → Permisos**), se aplica en las sesiones activas y deniega la llamada actual.

**Hooks** (**Configuración → Hooks**, desactivado) son comandos propios que se ejecutan antes o después de una llamada cuyo nombre coincide con una expresión regular, por ejemplo `write_file|edit_file`, `run_command` o `mcp__.*`. El comando se ejecuta en la carpeta del proyecto y recibe la llamada como JSON por la entrada estándar (`event`, `tool`, `args` y, después, `result`). Antes de la llamada, el código 0 continúa y el JSON `{"decision": "allow" | "deny" | "ask", "reason", "updated_input"}` puede decidir o cambiar argumentos. El código 2 deniega con el motivo de stderr. Después de la llamada, el código 2 envía stderr al agente para que corrija el problema, por ejemplo si falló un linter. Con código 0, `{"message": "..."}` también se envía. Con otro código o al agotarse el tiempo, la aplicación avisa y continúa. «allow» no invalida una regla de denegación. La documentación completa está en esa pestaña.

**Perfiles de configuración** (**Configuración → Perfiles**). Guarda los ajustes de conexión y agente con un nombre, como «Local, un slot» o «Nube, rápido». Aplícalos desde la configuración o el selector bajo el cuadro de texto. Un asterisco indica cambios desde la aplicación del perfil. El perfil incluye servidor, modelo, parámetros de generación, modos, subagentes, MCP, límites y una copia cifrada de la clave de API que no llega a la página. Aplicarlo equivale a un cambio de configuración. Los chats lo usan desde el mensaje siguiente.

**Herramientas MCP en segundo plano** (**Configuración → Servidores MCP**, desactivado). Cada herramienta MCP recibe `run_in_background`, como un comando de consola en segundo plano, y el agente recibe una nota breve. La llamada se comprueba y confirma como siempre. Las reglas, «Sin confirmación» y la tarjeta solo ven los argumentos de la herramienta. La llamada se ejecuta sola, el agente recibe enseguida un número de tarea y continúa. Al terminar, recibe el resultado como con un comando en segundo plano. Debajo del cuadro de texto aparece entre las tareas («MCP servidor/herramienta …») con «Detener». `task_output`, `task_wait` y `task_stop` también funcionan con ella. La llamada se anula si no termina en una hora. Las imágenes no se conservan en el resultado en segundo plano. Para verlas, haz una llamada normal. `ask_user` no se ejecuta en segundo plano. El interruptor se aplica al siguiente mensaje y reinicia el motor.

**Configuración → Permisos** define el modo y las reglas propias `allow`, `ask` y `deny` en el formato `run_command(git status*)`. Las denegaciones tienen prioridad. Una regla sobre un archivo vale también para un comando que nombra ese archivo o su carpeta: la aplicación pregunta por ese comando aunque los comandos estén permitidos, y lo rechaza si la regla prohíbe la lectura.

Herramientas del agente:

| Herramienta | Acción |
| --- | --- |
| `agent_pause` | Espera hasta 300 segundos por llamada y 900 por turno. El chat muestra la cuenta atrás y «Continuar ahora». «Detener» interrumpe la espera. |
| `mcp_restart`, `mcp_status` | Reinician servidores MCP seleccionados y consultan su estado sin reiniciar el agente. |
| `session_mcp` | Conecta un servidor MCP propio para la sesión mediante un script Python de las carpetas del proyecto o una dirección HTTP de `localhost`, bucle local o red privada. Los comandos add, restart, disable y remove solo actúan en servidores que creó esa sesión. |
| `notebook_search`, `notebook_read`, `notebook_save`, `notebook_edit`, `notebook_delete` | Bloc de notas compartido con búsqueda por palabras, lectura completa por páginas, edición de un fragmento, añadido de texto y cambio de nombre. |
| `research_brief`, `web_search`, `read_pages`, `research_note`, `research_notes` | Solo en «Investigar»: hacer varias consultas a la vez, leer las páginas como texto limpio y guardar hallazgos con citas fuera del contexto. Véase «Investigar». |
| `send_notification` | Envía un mensaje al móvil mediante tu bot de Telegram, antes de una acción que pide permiso, antes de una pregunta o tras una tarea larga. Solo disponible con notificaciones activadas. |

## Investigar

**Investigar** es un modo para preguntas que requieren fuentes. El agente hace varias consultas a la vez, lee las páginas que encuentra, toma notas con citas y responde con enlaces a lo que ha leído. Puedes activarlo o desactivarlo en el menú **Opciones** situado debajo del cuadro de texto (en el modo `agent`) o en **Configuración → Investigar**, donde también se encuentran los perfiles y los servicios de búsqueda. El cambio se aplica a partir del siguiente mensaje.

- **Perfiles.** Cada perfil define el propósito de la investigación. La aplicación incluye seis: General, Técnico, Científico, Comparación, Noticias y OSINT. En el perfil describes el objetivo con tus propias palabras y eliges la profundidad (Rápida, Normal o Profunda), que determina el número de fuentes y de rondas de búsqueda. También defines la forma de la respuesta (Respuesta breve, Informe detallado, Tabla comparativa o Tu plantilla), las fuentes integradas, los sitios prioritarios y excluidos, el idioma de búsqueda, si los archivos del proyecto tienen prioridad sobre la web y si se guarda una copia de la respuesta en la carpeta `research` del proyecto. Puedes modificar un perfil integrado y restablecerlo con un botón, o añadir uno propio. Con la investigación activada, el menú «Opciones» muestra el perfil actual y permite cambiarlo sin abrir la configuración.
- **Plan de investigación.** Antes de la primera búsqueda en un chat, el agente muestra una tarjeta: cómo entendió tu pregunta, qué va a averiguar, sus primeras consultas, de qué parte y dónde buscará. Pulsa **Empezar**, elige otra profundidad para esta investigación o escribe qué hay que cambiar. La búsqueda no funciona hasta que respondas. Las preguntas siguientes del mismo chat van sin tarjeta, salvo que el agente vea un tema nuevo. El mismo plan llega a Telegram y a tus canales, donde una respuesta inicia la investigación o la cambia. Si hay un tiempo de espera para las preguntas del agente y se agota, el agente sigue según su plan. Las ejecuciones sin usuario (programación, webhook, esquema) no tienen plan. El interruptor «Mostrar el plan antes de investigar» del perfil lo desactiva.
- **Servicios de búsqueda.** Determinan dónde busca el agente. DuckDuckGo, Wikipedia, arXiv, OpenAlex, GitHub y Stack Overflow están integrados y no necesitan clave. Un servicio que se utiliza «en cada consulta» responde de forma predeterminada. Si se utiliza «cuando el agente lo menciona», solo responde en ese caso. En cada perfil se marcan los servicios integrados que se quieren usar.
- **Servicios propios.** Basta con una dirección que incluya `{query}` en el lugar de los términos de búsqueda: puede ser tu instancia de SearXNG (`http://127.0.0.1:8080/search?q={query}&format=json`), una API de pago o el buscador de un sitio. Hay formularios que rellenan los campos de SearXNG, Brave Search, Tavily, Google, Kagi y Exa. También puedes usar `{count}`, `{freshness}`, `{lang}` y `{key}`. Si un marcador queda vacío, su parámetro se omite en la solicitud. La respuesta puede ser JSON, una fuente Atom o RSS, o una página de resultados. En JSON, la aplicación localiza la lista automáticamente. También puedes indicar los campos en «Detalles de la solicitud y la respuesta». «Probar» ejecuta una consulta y muestra lo que devuelve el servicio. Tus servicios para cada consulta responden primero y los integrados quedan como respaldo.
- **Claves.** La clave de cada servicio se guarda protegida igual que la clave de API. Solo se envía al servidor del propio servicio, incluso si este redirige la solicitud a otro destino. Ni la página ni el agente pueden verla.
- **Herramientas.** En este modo el agente dispone de `web_search` (hasta seis consultas por llamada al servicio predeterminado o a los que indique, con un período y un idioma si hace falta), `read_pages` (hasta ocho páginas a la vez como texto limpio, o solo los pasajes relacionados con una pregunta), `research_note` y `research_notes`. Son herramientas de solo lectura y no piden aprobación. Se pueden leer archivos PDF si el paquete `pypdf` está instalado en el entorno Python de la aplicación. Tus servidores MCP siguen disponibles.
- **Solo direcciones que el agente haya visto.** `read_pages` abre una dirección únicamente si apareció en los resultados de búsqueda, en una página leída, en el resultado de otra herramienta o en tu mensaje. Se rechazan las direcciones inventadas por el modelo. Una página no puede dirigir al agente a tu red local. Solo se abren direcciones de esa red si tú las proporcionas. Los sitios excluidos no se muestran ni se abren.
- **Notas con citas.** `research_note` guarda un hallazgo, su dirección y las palabras exactas de la página. La aplicación contrasta la cita con el texto de la página y avisa al agente si no la encuentra. Las notas se guardan fuera del contexto, en la carpeta del chat (`research-notes.json`), por lo que se conservan al compactarlo. Tras la compactación, el agente recibe un recordatorio para volver a leerlas.
- **Fuentes.** Un chat que ha investigado tiene la pestaña **Fuentes** en el panel lateral. Muestra todas las páginas que leyó el agente, con marcas: leída, usada en la respuesta, cuántas notas la citan y cuántas de sus citas se encontraron en la página (✓) o no (✗). También se marca una página que una nota nombra y que nunca se leyó. Debajo están las notas con sus citas y las consultas realizadas. Un clic en una fuente abre la página en el navegador; «Copiar como Markdown» y «Guardar en un archivo» dan toda la lista como un documento con enlaces.
- **Enlaces que nadie ha visto.** Si la respuesta contiene un enlace que no apareció durante la investigación, un aviso en el chat te lo muestra para que lo compruebes.
- **Destino de las solicitudes.** Las consultas se envían a los servicios que has elegido y las páginas se cargan desde este equipo. Si no marcas ningún servicio, el agente investiga con los archivos del proyecto y tus servidores MCP.

## Experimental

En **Configuración → Experimental** están las funciones en prueba. Cada una está desactivada hasta que la actives y puede cambiar o desaparecer.

- **Escrituras ajenas en las respuestas.** Los modelos locales a veces cuelan una palabra china, una en cirílico o una coma de ancho completo en una respuesta escrita en otro idioma. La aplicación reconoce esas palabras por lo que escribes en el chat: la escritura en la que escribes es la tuya, así que quien lee chino conserva sus caracteres. No se tocan una cita de la conversación, una traducción tras dos puntos, el código ni una línea aparte. «Solo avisar» enumera lo encontrado debajo de la respuesta. «Quitar» corta la respuesta justo antes de esa palabra y deja que el modelo siga desde ahí: la palabra no llega ni al chat ni al historial, y la puntuación de ancho completo se sustituye por la normal en el sitio. Una palabra que el modelo vuelve a escribir en el mismo lugar se queda, y el aviso bajo la respuesta lo dice.
- **Letras parecidas en las llamadas.** Con «Quitar», una llamada cuyo nombre de archivo o comando tiene letras de otro alfabeto que parecen iguales a las vecinas (`соnfig.py` con una «о» cirílica) se retiene una vez, con el nombre tal como probablemente se quiso escribir. La misma llamada repetida se ejecuta, igual que una llamada para un archivo que de verdad se llama así.
- **Cómo continúa una respuesta cortada.** «Con la propia respuesta» requiere un servidor que continúe una respuesta empezada, como llama.cpp: no se vuelve a leer nada. «Con una nota al modelo» funciona en cualquier servidor. Las estadísticas cuentan esas palabras por modelo.
- **Resumen de la compactación a través de la caché del chat** (desactivado). Cuando se compacta el contexto, el modelo escribe un resumen de su parte más antigua. Normalmente recibe esa parte como una conversación aparte, que el servidor del modelo lee desde el principio. Con esto activado, se le pregunta al final de la última solicitud del propio chat: un servidor que tiene la conversación en su caché lee solo la pregunta, y la caché del chat se conserva. Si no queda espacio en el contexto, o el modelo llama a una herramienta en vez de escribir, el resumen se escribe de la forma habitual. El paso de compactación en el chat indica qué forma se usó y cuántos tokens se leyeron de nuevo. Funciona con la compactación automática activada (Configuración → Agente) y con /compact.
- **Ocultar secretos al modelo** (desactivado). Las claves, tokens y contraseñas de lo que se envía al modelo se sustituyen por marcadores como `[[SECRET_3f9a12cd]]` y se restituyen en lo que responde: los comandos y archivos reciben los valores reales y el modelo nunca los ve. Se ocultan los formatos de clave conocidos, los valores de ajustes con nombres como `PASSWORD` o `api_key`, tu propia lista de textos y patrones y las claves que guarda la aplicación. De forma predeterminada solo se aplica a modelos fuera de este equipo y de su red local; puedes pedirlo también para los locales. Una nota bajo la respuesta indica cuántos valores se ocultaron.
- **Cola de tareas** (desactivado). «Tareas», en la barra lateral, contiene una lista de tareas que el agente hace una tras otra, cada una en su propio chat: un texto (puede empezar con un comando propio), una carpeta de proyecto, un modelo y un modo de permisos. Iníciala ahora o a una hora fijada y vete: una tarea que falla queda anotada y empieza la siguiente, y una tarea cuyo agente pide una aprobación se deja para ti mientras la cola sigue; ambas reglas pueden cambiarse a «detenerse y esperar». El resumen muestra cómo acabó cada tarea (hecha, te espera, fallida), con «Responder» y «Reintentar». La cola funciona mientras la aplicación está abierta y se conserva entre reinicios; una tarea que estaba en marcha al cerrar la aplicación queda marcada como detenida.
- **Tablero de tareas** (desactivado). La otra pestaña de «Tareas» muestra los chats en columnas según lo que hacen ahora: en cola, trabajando (con la herramienta en curso y la lista de tareas del agente como barra de progreso), esperándote, terminados (con los archivos cambiados y el resultado de la comprobación del proyecto). Una aprobación se responde en la propia tarjeta si esta muestra entero lo que se va a ejecutar; un comando largo o una llamada MCP con sus argumentos se aprueba en el chat. Cualquier tarjeta abre su chat.
- **Comprobación antes de responder** (desactivado). Un proyecto tiene comandos que dicen si el trabajo está bien, como `ruff check .` y `pytest -q`; defínelos desde el menú del chat («Comprobación del proyecto…») o aquí. Cuando el agente termina un turno en ese proyecto (por defecto, solo si cambió archivos), la aplicación los ejecuta en orden antes de dar el turno por terminado. Si uno falla, su salida va al agente, que lo corrige y se comprueba de nuevo, tantas veces como permitas; la respuesta lleva entonces el resultado, y las notificaciones, la cola y los webhooks lo esperan. Una línea que es una dirección `http(s)` es tu propia comprobación: la aplicación le envía el proyecto y los archivos cambiados en JSON y toma `{"ok": false, "output": "…"}` como un fallo. Los comandos son tuyos y se ejecutan con tus permisos; un modelo nunca los escribe, y no viajan en un archivo de configuración.
- **Biblioteca del proyecto** (desactivado). «Biblioteca», en la barra lateral, contiene los documentos de los que responde el agente: PDF, Word (`.docx`), texto, Markdown y páginas web (que se vuelven a descargar cada día o cada semana si lo indicas). Añade archivos o una carpeta, suelta archivos en la ventana o pega una dirección; cada documento se divide en pasajes que conservan su página y su título. El agente recibe `library_search`, `library_read` y `library_list`; cita lo que usa como `[1]`, y los pasajes citados se muestran bajo la respuesta con el documento y la página. La búsqueda es por palabras (sin modelo), por significado (vectores de una dirección de embeddings de tipo OpenAI que indiques, como llama.cpp con `--embedding` u Ollama) o ambas; la ventana tiene un campo para probarla. La biblioteca se guarda con los datos de la aplicación, una por carpeta de proyecto; un PDF escaneado sin texto no se lee.
- **Página para el teléfono** (desactivado). La aplicación sirve una pequeña página en tu red local (puerto 8765 si no lo cambias): los chats y qué hace cada uno, una aprobación que responder, un mensaje al agente, detener un turno, los archivos cambiados y revertir los archivos de un turno. Abre en el teléfono la dirección que se muestra aquí, o su código QR, y escribe el código de vinculación: seis dígitos, válido cinco minutos y para un solo teléfono. Un teléfono vinculado sigue admitido hasta que le retires el acceso aquí; «Los teléfonos solo pueden mirar» rechaza cualquier cambio desde un teléfono. La página usa HTTP sin cifrar y está pensada para tu propia red, no para internet: no redirijas su puerto.

## Bloc de notas e instrucciones

El **Bloc de notas** es la memoria personal a largo plazo del agente para todas las sesiones. Incluye información sobre ti y tus proyectos, hechos comprobados sobre herramientas, errores y conclusiones. Solo las reglas del bloc entran en el prompt de sistema. Los títulos llegan con el primer mensaje y cuando cambia la lista. Antes se incluían en el prompt de sistema, por lo que cada nota nueva obligaba a releer todo el contexto. Puedes recuperar ese comportamiento en **Configuración → Agente** («Títulos de notas en el prompt de sistema»). El agente solicita el texto de las notas cuando lo necesita. Si activas «Adjuntar notas a los mensajes», se añaden automáticamente las notas con palabras parecidas. Las ves en el panel lateral, donde puedes editarlas o eliminarlas. Por defecto, el agente mantiene el bloc sin pedir permiso. Puedes activar la solicitud en **Configuración → Agente**.

**Habilidades** (**Configuración → Habilidades**). Cada habilidad es una carpeta con `SKILL.md` y los campos de cabecera `name`, `description` y opcionalmente `disable-model-invocation`. Instálala con «Desde una carpeta…», «Desde un ZIP…» o un enlace de GitHub al repositorio (`https://github.com/owner/repo`), a una carpeta (`…/tree/main/skills/name`) o al propio `SKILL.md`. Solo se descargan las carpetas de habilidades. Con Git instalado, la aplicación clona con `--depth 1 --filter=blob:none --sparse` y usa `sparse-checkout` para las carpetas necesarias. Obtiene la lista del árbol sin descargar archivos. Sin Git, consulta el árbol mediante la API de GitHub y descarga solo los archivos de habilidades. Si hay varias, instala todas las aptas y enumera las demás como omitidas. No se sobrescribe un nombre existente sin elegir «Reemplazar». Los archivos se copian sin ejecutar contenido de la habilidad. Se comprueba que las entradas del archivo comprimido no salgan de la carpeta y se limitan su tamaño y su cantidad.

En «Dónde instalar» elige la **carpeta de pruebas** (`skills-test` en la carpeta de datos, predeterminada), la principal `~/.agent_sim/skills`, la del motor `agent_sim/skills` o **una carpeta propia** mediante «Elegir carpeta». La carpeta de pruebas o la propia se conecta como directorio adicional. Puedes probar una habilidad en el chat y luego instalarla en la principal. La lista muestra el origen. Cuando una habilidad del mismo nombre y mayor prioridad (principal > pruebas > motor) la eclipsa, aparece «oculto». Puedes ver `SKILL.md`, abrir la carpeta y eliminar la habilidad con dos pulsaciones. Las del motor no se pueden eliminar desde la interfaz. El motor lee las habilidades al arrancar, así que los cambios se aplican con el siguiente mensaje.

**Dos memorias del agente.** El bloc guarda información válida en todos los proyectos: quién eres, tus preferencias y entorno, cómo funcionan las herramientas, dónde buscar y qué se aprendió y por qué. No guarda resultados de llamadas, registros, versiones y errores puntuales, porque envejecen y una incidencia aislada puede no repetirse. Lo propio de un proyecto se anota en `AGENTS.md` (o en el archivo existente `Agent.md` o `CLAUDE.md`): su estructura, cómo compilar y comprobar, el contexto actual, técnicas útiles y problemas. Si existe, el agente recibe la instrucción de leerlo antes de trabajar. Si falta, lo crea cuando tenga algo que guardar. Desactívalo con «El agente guarda notas del proyecto» en **Configuración → Agente**. En el prompt solo figura si existe el archivo, así que editarlo no reinicia la caché.

**Un bloc de notas por proyecto** (activa «Bloc de notas del proyecto» en **Configuración → Agente**). Además del bloc compartido, el agente lleva otro para el proyecto en el que trabaja. Allí anota lo que ha averiguado sobre el código y la tarea, las decisiones y sus motivos, dónde están las cosas, lo que ha terminado y lo que queda por hacer. Las notas se conservan al compactar el contexto y en chats posteriores del mismo proyecto. Un chat en un árbol de trabajo utiliza el bloc de su proyecto. `AGENTS.md` sigue siendo la guía breve que se guarda en el proyecto. El bloc se almacena en la carpeta de datos de la aplicación y no añade archivos al proyecto. Cuando ambos blocs están activados, sus herramientas aceptan `scope` (`project` o `global`), la búsqueda abarca los dos y los títulos de ambos acompañan a tu mensaje. La ventana del bloc permite alternar entre «Todos los proyectos» y «Este proyecto».

Las **Instrucciones del proyecto** son las reglas en `AGENTS.md` (también `Agent.md` o `CLAUDE.md`): cómo compilar, qué estilo usar y qué debe quedar intacto. Puedes leer o crear el archivo en su ventana, escribirlo a mano o pedirle al agente que lo escriba. Activa su inclusión en el contexto en esa ventana o en **Configuración → Agente**. Su texto entra en el prompt del sistema tal como estaba al empezar el chat. Si el archivo cambia después, el agente recibe los cambios con tu siguiente mensaje, y el servidor conserva su caché de la conversación.

## Idiomas, atajos y frecuencia de imagen

La interfaz está traducida a 15 idiomas: inglés, ruso, ucraniano, polaco, alemán, francés, español, portugués, chino, coreano, vietnamita, hindi, bengalí, árabe y urdu. Las traducciones están en [sim_gui/frontend/locales](../sim_gui/frontend/locales) y la fuente es `en.json`. Para añadir un idioma, copia `en.json`, ponle el código del idioma, por ejemplo `pt-BR.json`, traduce los valores y escribe el nombre en `languageName`. Tras iniciar, aparecerá en la configuración. Las claves ausentes se toman del diccionario inglés. Los plurales son objetos cuyas claves indican las formas del idioma (`one`, `few`, `many`, `other`, más `zero` y `two` en árabe). `errors` traduce los mensajes de Python.

Herramienta de traducción [scripts/locales.py](../scripts/locales.py):

- `python scripts/locales.py check` comprueba que cada idioma tiene las cadenas de `en.json`, las mismas sustituciones `{...}` y las formas de plural necesarias. Una prueba hace la misma comprobación.
- `python scripts/locales.py missing <folder>` crea un archivo por idioma con las cadenas que faltan en inglés para traducirlas por separado.
- `python scripts/locales.py merge <folder>` reincorpora los archivos traducidos y ordena las claves como en `en.json`.

Las tarjetas de permiso y los demás textos del motor (preguntas, avisos y mensajes de consola) aparecen en el idioma de la interfaz. La tarjeta muestra los datos de la llamada, con la herramienta, sus argumentos y las diferencias del archivo. Las indicaciones del motor sobre las teclas se muestran como ayudas en los botones. El texto de derecha a izquierda (árabe y urdu) se lee bien en los mensajes y el cuadro de texto con cualquier idioma. La interfaz aún no se invierte para esos dos idiomas.

Cambia los atajos en **Configuración → Atajos de teclado**. Por defecto:

- `Enter` envía un mensaje o una aclaración de la tarea.
- `Shift+Enter` añade una línea.
- `Ctrl+N` crea una sesión en el espacio actual.
- `Ctrl+K` busca en las sesiones y su contenido.
- `Ctrl+B` oculta o muestra la barra lateral.
- `Ctrl+,` abre la configuración.
- `Ctrl+Shift+E` abre el panel del proyecto.
- `Ctrl+P` detiene el turno actual.
- `Escape` cierra un menú o diálogo o quita la selección de chats.
- `Ctrl+Shift+P` abre la paleta de comandos.
- `F1` abre la referencia de atajos.
- `Ctrl+F` en la ventana de configuración busca ajustes.
- `Alt+↑` / `Alt+↓` llevan al mensaje anterior o siguiente.
- `Ctrl+Tab` / `Ctrl+Shift+Tab` llevan a la pestaña siguiente o anterior sobre el chat.
- ``Ctrl+` `` alterna entre el chat y su consola, incluso en un chat nuevo.
- `↑` / `↓` en un cuadro vacío recuperan mensajes anteriores.
- `1`–`9` eligen una respuesta a la pregunta del agente si el cursor está fuera del cuadro.
- `Ctrl+click` y `Shift+click` permiten seleccionar varios chats.

La frecuencia de actualización del flujo (5–60 fotogramas/s) está en **Configuración → Apariencia**.

Escribe `/` para ver el comando `/goal` de la aplicación (ver «Objetivo») y los del motor original: `/compact`, `/stats`, `/cost`, `/plan`, `/rewind`, `/vision`, `/mcp`, `/permissions`, `/recall-session` y `/subagents`. Detén el turno activo antes de ejecutar comandos. El texto normal se envía como aclaración de la tarea.

**Tus propios comandos** (**Configuración → Comandos**). Un comando es un nombre y un texto con huecos para lo que escribas después: `{{args}}` es todo, `{{1}}` y `{{2}}` son palabras sueltas (las comillas mantienen varias juntas), `{{2|main}}` da un valor predeterminado, y `{{project}}`, `{{file}}`, `{{date}}` son la carpeta del chat, el archivo abierto y la fecha de hoy. Un comando envía su texto al chat, lo pone en el cuadro de entrada para terminarlo, inicia con él un chat nuevo o hace que el agente lo pase a un subagente. El chat muestra la línea tal como la escribiste. Tu comando prevalece sobre una habilidad del mismo nombre y puede enviarse mientras el agente trabaja.

## Ventana y renderizado

La interfaz se abre en una ventana de aplicación de Chrome sin pestañas ni barra de direcciones. Sin Chrome usa Edge, incluido en Windows. Puedes elegir con `--browser chrome` o `--browser edge`. Se prueba Chrome primero porque Edge añade elementos sobre las páginas: botón de Copilot al escribir, menú al seleccionar y sugerencias de traducción. En el perfil separado de la aplicación están desactivados, pero tras una actualización pueden regresar. Tu navegador habitual y sus ajustes quedan intactos. Python sigue siendo el backend para los procesos, archivos, ajustes y claves. La página se conecta por un WebSocket local en `127.0.0.1`. Un token de un solo uso y la comprobación de origen protegen el acceso. Cerrar la ventana cierra la aplicación, salvo que esté activado «Seguir funcionando al cerrar la ventana» (**Configuración → Icono del área de notificación**). Si hay agentes activos, pide confirmación.

Este diseño evita tener que elegir entre velocidad y renderizado seguro en Qt WebEngine:

| Ventana de 2546×1318 (pantalla 4K, 150 %) | Del clic a la pantalla: configuración | Panel | Desplazamiento | Memoria de vídeo |
| --- | --- | --- | --- | --- |
| Qt, renderizado por software | 709 ms | 230 ms | a tirones | 0 MB |
| Qt, GPU (D3D11 o Vulkan) | 70 ms | 58 ms | fluido | **fuga de 12,7–25 MB por fotograma** |
| Edge | menos de 16 ms | menos de 16 ms | 144 fotogramas/s, p95 de 7,3 ms | 290 MB, estable |

La fuga se reproduce en un `QWebEngineView` vacío con Qt 6.10.3 y 6.12.0 y con QML `WebEngineView`, así que ocurre en Qt WebEngine. En 24 segundos de animación ocupó 15 GB. En Edge, 30 segundos de transmisión y desplazamiento continuos aumentaron la memoria de vídeo en 5 MB.

**Configuración → Apariencia → Aceleración por hardware** desactiva la GPU si el modelo local necesita la memoria. La interfaz será más lenta.

La alternativa es una ventana Qt integrada con renderizado por software. Se activa si faltan Edge y Chrome o con `--qt-window`. `tests/qt_vram_runner.py --backend auto` comprueba si la fuga se ha corregido en una versión nueva de Qt. `AGENT_SIM_GPU=1` activa la GPU en esa ventana solo para esta comprobación.

Otros cambios de rendimiento: los indicadores se animan por pasos, el flujo solo envía cambios, Markdown reconstruye solo el final sin terminar, SQLite escribe fuera del hilo de Qt y las filas de grupos de herramientas plegados se crean al abrirlos por primera vez.

## Icono del área de notificación e iconos propios

**Configuración → Icono del área de notificación.** Por defecto aparece el icono de Workroom Agent junto al reloj. Haz clic para mostrar la ventana. El menú incluye «Mostrar Workroom Agent», un chat nuevo, configuración, el estado de los agentes (trabajando o esperando respuestas o comandos), tus elementos y «Salir de Workroom Agent». Si hay agentes activos, salir pide confirmación.

- **Seguir funcionando al cerrar la ventana** (desactivado). Los agentes y tareas programadas continúan al cerrar la ventana. Puedes reabrirla con el icono. Las respuestas y preguntas llegan como notificaciones.
- **Tus elementos de menú** tienen un nombre y una acción: abrir un chat con texto en el cuadro, ejecutar una tarea programada, abrir un enlace (http/https) o una carpeta, abrir una pestaña de configuración o un chat. Una orden para una ventana cerrada se ejecuta al abrirla.
- **Un segundo inicio** muestra la ventana activa sin abrir otra copia.

**Configuración → Iconos.** Puedes sustituir cualquier icono de la interfaz por un SVG propio, en la barra lateral, bajo el cuadro de texto, en menús, mensajes o configuración. El **Logotipo de la aplicación** se usa en la ventana, barra de tareas, área de notificación y pestaña, y sustituye la chispa dentro de la aplicación. Solo se importan formas (hasta 64 KB). Se descartan scripts, estilos, enlaces externos y manejadores de eventos. Se conservan los colores. Un icono sin color usa el del texto. «Restaurar icono estándar» y «Restaurar todos los iconos estándar» deshacen la sustitución.

## Configuración y datos

La interfaz guarda su configuración aparte de la CLI. En Windows, abre los datos con **Configuración → Acerca de → Abrir carpeta de datos**. Se usa la ruta de Qt `AppLocalDataLocation`, normalmente `%LOCALAPPDATA%\AgentSim\Agent Sim`.

```text
<data folder>/
├── settings.json           # configuración y clave protegida de la interfaz
├── agent-sim.log           # salida sin consola (registro anterior: agent-sim.old.log)
├── agent-sim.ico           # icono del acceso directo creado en «Acerca de»
├── sessions.sqlite3        # historial, bloques de respuesta, borradores y metadatos
├── interface-profile-*/    # perfil de ventana separado: tamaño y posición
├── notebook.sqlite3        # bloc de notas compartido del agente
├── projects/               # bloc de notas del agente para cada proyecto (<id>/notebook.sqlite3)
├── tool_catalog.json       # caché de la lista de herramientas
└── runtime/
    └── <session-id>/
        ├── project.txt     # ruta de ejecución separada del proyecto
        ├── memory.json     # instantánea de memoria del motor original
        ├── owned-mcp.json  # servidores MCP creados por el agente en esta sesión
        ├── research-notes.json # hallazgos de la investigación con sus citas
        ├── outputs/        # resultados completos e imágenes
        └── core/           # registro de herramientas, planes y copias
```

En Windows, una clave de API nueva se cifra para el usuario actual mediante Windows DPAPI. No se devuelve a JavaScript ni se incluye en la exportación. Puedes dejar el campo vacío para conservar la clave anterior o para que el motor use su `config.ini` o variables de entorno. El historial y los resultados de herramientas se guardan en local como texto plano.

Los ajustes del agente se aplican al siguiente turno. Cuando cambia la conexión, el modelo o cualquier ajuste del agente, el proceso se reinicia y carga la memoria guardada. El Python indicado en la configuración tiene prioridad. Si no hay uno, se usa `.venv` de la interfaz y después el Python de la aplicación.

## Estructura del proyecto

```text
agent_sim_gui/
├── main.py                 # punto de entrada de la aplicación
├── start.bat               # inicio en Windows sin consola (pythonw)
├── start-console.bat       # inicio con consola para ver la salida
├── setup.bat               # instalación en entorno independiente
├── requirements*.txt
├── pyproject.toml
├── sim_gui/
│   ├── app.py              # inicio, ventana Qt de respaldo e icono
│   ├── web_host.py         # ventana Chrome/Edge, WebSocket local y páginas
│   ├── bridge.py           # operaciones RPC permitidas, sesiones, cambios en el flujo e importación
│   ├── terminal_host.py    # consolas de chat en la aplicación: página y herramientas del agente
│   ├── tray.py             # icono del área de notificación, menú y notificaciones con ventana cerrada
│   ├── engine/
│   │   ├── process.py      # QProcess, JSONL, parada y diagnóstico
│   │   ├── worker.py       # adaptador para el motor agent_sim existente
│   │   ├── desktop_tools.py # pausa, bloc, MCP de sesión y reglas MCP
│   │   ├── research_tools.py # herramientas de investigación: búsqueda, páginas como texto y notas
│   │   ├── script_guard.py # escrituras ajenas en una respuesta y letras parecidas en las llamadas
│   │   ├── mcp_background.py # llamadas MCP como tareas en segundo plano del motor
│   │   ├── turn_timeline.py # cronología: modelo, herramientas, espera y subagentes
│   │   ├── hunk_review.py  # revisión de cambios por fragmentos antes de escribir
│   │   ├── user_hooks.py   # comandos de hooks antes y después de llamadas a herramientas
│   │   ├── command_snapshots.py # copias antes de comandos de consola (Git oculto del chat)
│   │   ├── slot_keeper.py  # caché del chat en disco de llama.cpp mientras el slot está ocupado
│   │   ├── subagents.py    # seguimiento del ejecutor original de subagentes
│   │   └── browser_server.py # inicio del navegador MCP original con intermediario local
│   ├── services/
│   │   ├── settings.py     # configuración de la interfaz y lectura de ajustes CLI
│   │   ├── secrets.py      # Windows DPAPI
│   │   ├── store.py        # SQLite, papelera, copias diarias y conversión de eventos a historial
│   │   ├── search.py       # búsqueda en todos los chats y filtros
│   │   ├── terminal.py     # consola del chat: shell, cola de comandos, entrada y parada
│   │   ├── stats.py        # estadísticas de todos los chats: días, modelos y turnos largos
│   │   ├── voice.py        # grabación de voz para servidor de reconocimiento local
│   │   ├── turns.py        # archivos del turno y reversión
│   │   ├── goals.py        # /goal: comando, comprobación del objetivo y continuación
│   │   ├── icons.py        # limpieza de iconos SVG y logotipo propios
│   │   ├── shortcut.py     # acceso directo de Windows sin consola
│   │   ├── export.py       # exportación de chat a Markdown y HTML
│   │   ├── notifications.py # envío de notificaciones de Telegram
│   │   ├── extensions.py   # extensiones: manifiestos, ejemplos y documentación
│   │   ├── cli_import.py   # chats completos desde archivos de la consola
│   │   ├── transfers.py    # exportación e importación de Desktop, volcados sin registro
│   │   ├── instructions.py # archivo de instrucciones del proyecto
│   │   ├── notebook.py     # bloc de notas compartido
│   │   ├── research.py     # servicios de búsqueda, páginas como texto y perfiles de investigación
│   │   ├── scripts.py      # qué escrituras son las del lector y dónde otra es un desliz
│   │   ├── media.py        # contenido multimedia en las respuestas: tipo de archivo por su contenido, tickets, archivos de la web
│   │   ├── mcp.py          # configuración MCP y reglas de permisos
│   │   ├── workspace.py    # lectura de archivos, Git y lista de modelos
│   │   ├── changes.py      # instantáneas y diferencias respecto al inicio de la sesión
│   │   ├── outputs.py      # resultados completos, páginas de contexto e imágenes
│   │   └── browser.py      # acceso Python al intermediario MCP local
│   └── frontend/
│       ├── index.html      # estructura de la interfaz
│       ├── styles.css      # aspecto, temas y tamaños
│       ├── app.js          # interfaz, acciones, paneles y aplicación de cambios
│       ├── sidebar.js      # árbol de espacios y chats
│       ├── controls.js     # diálogos y páginas de configuración
│       ├── research.js     # Configuración → Investigar y lista de perfiles del menú «Opciones»
│       ├── experimental.js # Configuración → Experimental
│       ├── media.js        # contenido multimedia en las respuestas y el visor
│       ├── transcript.js   # nodos de mensaje estables y Markdown en flujo
│       ├── select.js       # listas desplegables dentro de la página
│       ├── browser.js      # vista y control integrados del navegador MCP
│       ├── icons.js        # iconos SVG integrados y sustitución por iconos propios
│       ├── personal.js     # páginas «Icono del área de notificación» e «Iconos»
│       ├── workbench.js    # lista de tareas, índice de chat y perfiles
│       ├── split.js        # segundo chat o subagente al lado
│       ├── terminal.js     # pestaña «Consola»
│       ├── chataids.js     # «Preguntar sobre esto», rutas enlazadas, atajos y orden de pestañas
│       ├── stats.js        # página «Estadísticas»
│       ├── voice.js        # entrada por voz: grabación WAV a 16 kHz
│       ├── locales/        # traducciones
│       └── vendor/         # Marked y DOMPurify locales y sus licencias
├── scripts/
│   ├── locales.py          # verificar traducciones, exportar cadenas ausentes y fusionar
│   └── recover_chats.py    # buscar y restaurar chats eliminados desde una copia de la base
├── docs/
│   ├── architecture.md
│   └── backlog.md
└── tests/                  # servicios, motor real e interfaz de Qt y navegador
```

HTML, CSS y JavaScript dibujan la interfaz. Python implementa el inicio, los procesos, permisos, archivos, configuración, claves y almacenamiento. Para iniciar no hacen falta Node.js, npm ni compilar el frontend. Rust tampoco se necesita, porque el retraso venía del renderizado.

## Funciones

- Respuestas en flujo del `AgentModel` real. Las secuencias de llamadas y razonamiento se pliegan en bloques, separados por texto normal. Las herramientas tienen iconos temáticos, resultados completos bajo demanda e imágenes.
- Modos de `agent_sim/models`: `agent`, `chat`, `debug`, `orchestrator` y otras carpetas detectadas con `run.py`.
- Sesiones simultáneas con procesos, permisos, memoria, archivos de ejecución y conexiones MCP independientes.
- Reanudar chats guardados tras cerrar la aplicación y descargar automáticamente los procesos inactivos que sobren.
- Adjuntos de texto del proyecto: hasta 8 archivos de 500 KB y 700 000 caracteres por mensaje con adjuntos.
- Elegir un modelo de `/v1/models` o introducir un ID propio.
- El motor original aplica `default`, `acceptEdits`, `plan` y `bypassPermissions`. Puedes cambiar de modo durante el trabajo. En «Acceso completo» (`bypassPermissions`) tampoco se pide permiso para rutas fuera del aislamiento. El motor comprueba esos accesos por separado y Desktop responde a las solicitudes. Si cambias de modo con una tarjeta abierta, se cierra y concede el permiso. Las reglas explícitas de preguntar siguen preguntando.
- Detener el turno o una herramienta y aclarar la tarea mientras se ejecuta.
- Resumen de cambios de sesión con archivos, líneas, caracteres y diferencias detalladas. El punto de partida es la instantánea anterior al primer turno. Git / HEAD está disponible aparte.
- Subagentes: activación, herramientas, MCP, peticiones de permiso, límites y paralelismo.
- Navegador integrado con las mismas páginas, pestañas y cookies que controla el agente. Activa MCP, elige **browser** y pulsa «Iniciar navegador» en «Navegador».
- Catálogo de habilidades y ajustes de RAG, thinking, memoria, contexto, vision y paralelismo de herramientas.

## Comprobación

```powershell
.\.venv\Scripts\python.exe -m pip install pytest playwright psutil numpy
.\.venv\Scripts\python.exe -m pytest -q tests
.\.venv\Scripts\python.exe main.py --data-dir .test-artifacts\smoke-data --smoke-test .test-artifacts\smoke
```

Las pruebas de interfaz requieren Google Chrome o, si falta (como en CI), Chromium de Playwright. Instálalo con `python -m playwright install chromium`. Las páginas de prueba quitan la política de seguridad para que funcionen las esperas de Playwright. Otra prueba comprueba que la página real sí tiene esa política. Las pruebas de integración usan el `agent_sim` real vecino y un servidor de pruebas local determinista compatible con OpenAI. No llaman a la API activa ni gastan tokens.

Comprobaciones específicas de la ventana Qt real:

| Comando | Qué comprueba |
| --- | --- |
| `tests/qt_stress_runner.py --output <folder>` | La estabilidad de nodos en 200 actualizaciones, el selector y el menú contextual. |
| `tests/qt_repaint_runner.py --output <folder>` | El repintado de interruptores sin una segunda entrada. |
| `tests/qt_artifact_runner.py --output <folder>` | Artefactos de clics rápidos: destellos blancos en pantalla y píxeles antiguos tras el repintado completo. |
| `tests/qt_perf_runner.py --output <folder>` | Fotogramas por segundo, latencia del hilo Qt, cambio de chat y memoria. |
| `tests/qt_latency_runner.py --output <folder> --size max` | Latencia desde un clic o desplazamiento real hasta los píxeles nuevos en Qt. |
| `tests/qt_vram_runner.py --backend auto` | La fuga de memoria de vídeo por fotograma en Qt. |
| `tests/browser_latency_runner.py --output <folder>` | Latencia del clic, fluidez del desplazamiento y memoria en Edge. |
| `tests/browser_vram_runner.py --output <folder>` | Estabilidad de la memoria de vídeo de Edge durante un flujo largo. |

## Límites de la versión actual

Las vistas de archivos y diferencias permiten leer. El agente se encarga de la edición. La ejecución en la nube y la creación de PR no están implementadas. La interfaz aún no se invierte para árabe y urdu, aunque los mensajes se leen correctamente.

La compatibilidad de un modelo, base RAG o servidor MCP depende de la configuración del motor y la disponibilidad del servicio.

Si una herramienta de terceros no responde a la cancelación, la aplicación finaliza el proceso de sesión y sus procesos secundarios tras seis segundos en Windows. El historial de la interfaz se conserva y la memoria del agente se recupera desde el último turno completo.

La plataforma principal comprobada es Windows con Python 3.13. En Linux, la clave de API se guarda mediante keyring (KWallet, GNOME Keyring). No se ha probado macOS.
