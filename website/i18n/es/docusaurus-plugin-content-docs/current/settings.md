---
title: Ajustes
sidebar_position: 9
description: Todos los ajustes de la aplicación de escritorio, con su clave de configuración y su valor predeterminado.
---

# Ajustes

Los ajustes se guardan en `config.yaml`, en la carpeta de datos. La aplicación los escribe cuando pulsas
**Guardar**; el motor recarga el archivo antes de cada renderizado y en su siguiente comprobación.

Algunos cambios se aplican de inmediato, otros en la siguiente grabación y otros solo tras reiniciar. La
tabla inferior indica cuál es el caso de cada uno.

La página de ajustes tiene estas secciones, en este orden: **Apariencia**, **General**, **Grabación**,
**Vídeo final**, **Notificaciones y ventana**, **Red y alertas**, **Limpieza automática** y
**Rutas**. Usa el menú de secciones para saltar entre ellas.

## Apariencia

Estas opciones se guardan en este dispositivo (almacenamiento local de la webview) y se aplican de inmediato:

| Ajuste | Opciones | Predeterminado |
| --- | --- | --- |
| Tema | **OLED** (negro puro), **Oscuro** (grafito) o **Claro** | Oscuro |
| Posición de las pestañas | **Barra lateral vertical** a la izquierda o **Pestañas horizontales** arriba | Barra lateral vertical |
| Esquina de las notificaciones | Arriba a la izquierda, arriba a la derecha, abajo a la izquierda o abajo a la derecha | Abajo a la derecha |

Los botones de tema de la barra superior cambian entre OLED, Oscuro y Claro sin abrir Ajustes.

## General

| Ajuste | Clave de configuración | Predeterminado | Se aplica |
| --- | --- | --- | --- |
| Idioma | `sr_lang` en el almacenamiento local | Idioma del sistema | De inmediato |
| Canal de actualizaciones | `update_channel` | `stable` | En la siguiente comprobación de actualizaciones |
| Al abrir la aplicación, vigilar | `recording_on_launch` | `off` | En el siguiente inicio de la aplicación |
| Comprobar canales cada | `check_interval_seconds` | `30` s | En la siguiente comprobación |
| Actualizar espectadores cada | `viewers_refresh_seconds` | `30` s | En la siguiente comprobación |
| Máximo de grabaciones simultáneas | `max_concurrent_recordings` | `0` (sin límite) | De inmediato |
| Calidad de grabación | `recording_quality` | `best` | En la siguiente grabación |
| Reiniciar una grabación sin segmentos nuevos tras | `stall_seconds` | `90` s | De inmediato |
| Pausar la grabación si queda menos espacio libre que | `min_free_gb` | `20` GB | Antes de la siguiente grabación |
| Prioridad baja del motor | `low_priority` | `true` | Al reiniciar el motor |
| Añadir modelos nuevos al modo enfoque | `focus_new_models` | `false` | De inmediato |
| Decodificar en la GPU al recodificar | `hwaccel` | `auto` | En el siguiente renderizado o compresión |
| Grabar solo dentro de un horario | `record_schedule_enabled` | `false` | De inmediato |
| Ventana de horario | `record_schedule_from` / `record_schedule_to` | `00:00` – `08:00` | De inmediato |
| Acción al terminar un vídeo | `post_action_command` | Vacío (desactivado) | En el siguiente vídeo terminado |
| Token del bot de Telegram | `telegram_bot_token` | Vacío (desactivado) | Al reiniciar el motor |
| Chat de Telegram permitido | `telegram_chat_id` | Vacío (cualquier chat) | Al reiniciar el motor |

### Idioma

La aplicación sigue el idioma del sistema: español si el sistema está en español, inglés en caso contrario.
La elección se guarda en el almacenamiento local de la webview, no en `config.yaml`, por lo que es
por instalación.

### Canal de actualizaciones

- **Estable** — solo versiones finales.
- **Beta** — versiones preliminares etiquetadas con un guion, como `0.10.0-beta.1`.

Consulta [Actualizaciones](/docs/updates).

### Al abrir la aplicación

- **Empieza detenida** — la vigilancia está desactivada hasta que pulsas el botón.
- **Empieza activa** — la vigilancia arranca con la aplicación.
- **Como estaba al cerrarla** — recuerda el último estado.

### Intervalo de comprobación

Los intervalos más cortos detectan los directos antes, pero aumentan las peticiones a las plataformas.
Chaturbate puede responder con HTTP 429 si compruebas con demasiada frecuencia, sobre todo con muchos
modelos. 30 segundos es un buen valor predeterminado; 60 segundos es más seguro para listas grandes.

El intervalo es un mínimo: un modelo que sigue sin conexión se comprueba cada vez menos (hasta una vez
cada 5 minutos), una plataforma que responde 429 descansa un poco y un modelo cuya sesión terminó sin
segmentos espera un par de minutos. Así se evita que una lista larga machaque las API.

### Refresco de espectadores

`viewers_refresh_seconds` limita cada cuánto se actualiza el número de espectadores que se ve en En
directo, de forma independiente de `check_interval_seconds`. `0` actualiza en cada ciclo de
comprobación. Mientras hay una grabación activa, sus espectadores se refrescan con este intervalo (o
con el de comprobación si es `0`). Refrescar los espectadores más a menudo aumenta las peticiones a
las plataformas y el riesgo de HTTP 429.

### Máximo de grabaciones simultáneas

`0` significa sin límite. Cuando se alcanza el límite, un modelo de mayor prioridad puede desplazar a la
grabación de menor prioridad más reciente. La grabación desplazada se conserva y se renderiza. Consulta
[Grabación](/docs/recording#recording-limits).

### Calidad de grabación

- **Mejor resolución disponible** (predeterminada): la `RESOLUTION` más alta de la lista maestra HLS.
- **Mayor bitrate anunciado**: la variante con el `BANDWIDTH` más alto.
- **Como máximo 1080p / 720p / 480p**: la resolución más alta que no supere el límite (si todas lo
  superan, se usa la menor).

Si la variante elegida no envía segmentos (403, CDN caído…), se prueba la siguiente en la misma sesión
y el registro lo indica. Cuando el segmento de inicio del directo es fMP4, el motor también compara la
resolución real con la anunciada y avisa si la plataforma sirve una inferior.

### Vigilante de bloqueos

Si no llegan segmentos nuevos durante este número de segundos, la grabación se cierra y se vuelve a abrir
de inmediato. `0` lo desactiva. Consulta [Grabación](/docs/recording#stall-watchdog).

### Protección de espacio libre

No se inician grabaciones nuevas cuando el disco temporal tiene menos espacio libre que este valor. `0`
desactiva la comprobación.

### Horario de grabación

Con `record_schedule_enabled` activado, las grabaciones solo empiezan dentro de la ventana (por ejemplo,
`record_schedule_from: "23:00"` y `record_schedule_to: "08:00"` graba de noche). La ventana puede cruzar
la medianoche. Fuera de ella no empiezan grabaciones nuevas; las que ya están en curso continúan hasta que
termina el directo. La sección **Horario** tiene una línea de tiempo de 24 horas, muestra si se permite
grabar ahora y cuándo será el siguiente cambio; también aparece un aviso en En directo.

### Acción al terminar un vídeo

`post_action_command` ejecuta tu propio comando cuando un vídeo final está listo, por ejemplo para moverlo
a otra carpeta o subirlo. Marcadores: `{path}` (archivo), `{dir}` (carpeta), `{name}` (nombre sin
extensión), `{model}` y `{platform}`. Se ejecuta en segundo plano y su salida se añade a
`post_action.log` en la carpeta `logs` dentro de la carpeta temporal.

## Vídeo final

| Ajuste | Clave de configuración | Predeterminado | Se aplica |
| --- | --- | --- | --- |
| Cómo se crea el vídeo final | `render_mode` | `copy` | En el siguiente renderizado |
| Renderizados simultáneos | `max_concurrent_renders` | `2` | De inmediato |
| Códec (GPU) | `video_codec` | `h264` | En el siguiente renderizado |
| Una carpeta por modelo | `folder_per_model` | `true` | En el siguiente renderizado |
| Unir clips separados por menos de | `merge_gap_minutes` | `10` min | En el siguiente renderizado |
| Descartar vídeos finales de menos de | `min_recording_seconds` | `0` s (desactivado) | En el siguiente renderizado |
| Texto de la marca de agua | `watermark_text` | Vacío (ninguna) | En el siguiente renderizado |
| Nombre del vídeo final | `filename_template` | Nombre clásico | En el siguiente renderizado |

### Modo de renderizado

- **Unir sin recodificar** (`copy`) — rápido, sin pérdida y sin necesidad de GPU.
- **Recodificar con la GPU** (`nvenc`) — archivos más pequeños; usa NVENC, AMF, Quick Sync, VA-API o
  VideoToolbox cuando están disponibles y recurre a la CPU en caso contrario.

Consulta [Renderizado](/docs/rendering).

### Códec

`h264`, `hevc` o `av1`. Solo se usa al recodificar. Los fragmentos con un códec distinto no se unen.

### Separación para unir

Los clips del mismo modelo separados por menos de este número de minutos se unen en un solo vídeo. `0`
desactiva la unión.

### Descartar vídeos cortos

Los vídeos finales más cortos que este valor se eliminan después de unirlos. `0` desactiva la comprobación.

### Marca de agua

Define `watermark_text` para quemar un texto pequeño en la esquina inferior derecha del vídeo final, por
ejemplo `StreamRecorder`. Vacío significa sin marca de agua. Un vídeo con marca de agua tiene que
recodificarse al unirse, así que el renderizado ya no es la unión instantánea y sin pérdida: el motor
prueba primero los codificadores GPU disponibles y luego la CPU (por ejemplo `libx264`), y si no hay
ninguno disponible une los fragmentos sin la marca de agua en lugar de perder la grabación. La fuente se
toma del sistema; la imagen de Docker instala `fonts-dejavu-core` para ello.

### Nombre de archivo {#file-name}

`filename_template` decide el nombre del vídeo final. El valor predeterminado reproduce el nombre clásico:

```text
{model_username}-{platform}-{DateTime}   ->   example_model-Chaturbate-2026-12-07T21_14_08+01_00.mp4
```

Marcadores disponibles:

| Marcador | Ejemplo | Significado |
| --- | --- | --- |
| `{model_username}` | `model1294` | Nombre de usuario del modelo. |
| `{Platform}` | `STRIPCHAT` | Plataforma en mayúsculas. |
| `{platform}` | `Stripchat` | Plataforma tal como se escribe. |
| `{DateTime}` | `2026-12-16T16_11_03+01_00` | Fecha, hora y etiqueta de zona horaria. |
| `{Date}` | `2026-12-16` | Solo la fecha. |
| `{Time}` | `16_11_03` | Solo la hora. |

Todo lo que no sea un marcador se conserva literalmente, incluidos `_`, `[`, `]`, `-` y los espacios.
Solo los caracteres que Windows no permite en un nombre de archivo (`<>:"/\\|?*` y caracteres de
control) se sustituyen por `_`, y `.mp4` se añade automáticamente (no se duplica si lo escribes tú).
Una plantilla vacía significa el nombre clásico.

Por ejemplo, `{Platform}_[{model_username}]_[{DateTime}]` produce
`STRIPCHAT_[model1294]_[2026-12-16T16_11_03+01_00].mp4`.

La página de ajustes muestra la lista de marcadores y una vista previa en vivo. El modelo, la plataforma
y la hora de inicio también se guardan en un índice oculto junto a las grabaciones, de modo que un nombre
personalizado nunca oculta un vídeo a la Biblioteca, la búsqueda, la limpieza, la compresión, el recorte
ni la acción que se ejecuta al terminar un vídeo.

## Notificaciones y ventana

| Ajuste | Clave de configuración | Predeterminado | Se aplica |
| --- | --- | --- | --- |
| Avisar cuando un modelo con campana se ponga en directo | `notify_on_live` | `true` | De inmediato |
| Avisar cuando un vídeo final esté listo | `notify_on_render` | `false` | De inmediato |
| La X minimiza a la bandeja | `close_to_tray` | `true` | De inmediato |
| Abrir al iniciar sesión | Inicio automático del sistema | Desactivado | De inmediato |

**Probar notificación** envía una notificación de muestra para que compruebes si el sistema operativo la
permite.

Los avisos flotantes de la aplicación se pueden pulsar: cuando el aviso se refiere a algo, al pulsarlo se
abre la página del modelo, la sección Renderizado o los ajustes. Apariencia → Esquina de las
notificaciones elige dónde aparecen.

En Windows, las notificaciones requieren que la aplicación tenga permiso en Configuración de Windows. En
macOS, comprueba Configuración del Sistema → Notificaciones → StreamRecorder. En Linux, el entorno de
escritorio debe proporcionar un demonio de notificaciones.

## Red y alertas

| Ajuste | Clave de configuración | Predeterminado | Se aplica |
| --- | --- | --- | --- |
| Proxy | `proxy_url` | Vacío (directo) | Tras reiniciar el motor |
| Servidores DNS para descargas | `dns_servers` | Vacío (sistema) | Tras reiniciar el motor |
| Webhook | `webhook_url` | Vacío (desactivado) | De inmediato |
| Cuerpo JSON del webhook | `webhook_template` | Formato Discord | De inmediato |

### Proxy

`proxy_url` envía todas las conexiones salientes a través de un proxy HTTP o HTTPS
(`http://user:pass@host:port`): peticiones a plataformas, visor en directo, descargas de perfiles
públicos y multimedia y grabación con ffmpeg. Es útil cuando tu IP está bloqueada o quieres enrutar el
tráfico a otro país.

### Servidores DNS

`dns_servers` (por ejemplo `"1.1.1.1 9.9.9.9"`) hace que las descargas con huella de navegador (Chaturbate)
resuelvan los nombres con esos servidores DNS en lugar de los del sistema. Úsalo cuando el DNS de tu red
sea lento o falle: el síntoma es `Error HTTP 0` y `Resolving timed out` en el registro. Vacío usa el DNS
del sistema. Se aplica tras reiniciar el motor.

### Webhook

Con `webhook_url` configurado, cada aviso que muestra la aplicación también se envía por POST a esa URL:
modelo en directo, vídeo final listo, poco espacio en disco y el aviso de prueba. El cuerpo es
`webhook_template` con estos marcadores:

| Marcador | Valor |
| --- | --- |
| `{title}` | Título del aviso, por ejemplo `En directo`. |
| `{message}` | Texto del aviso. |
| `{target}` | A qué se refiere: `model:Chaturbate::user`, `view:render`… |
| `{model}` / `{platform}` | Modelo y plataforma, cuando el aviso trata sobre uno. |
| `{time}` | Fecha y hora locales. |

El valor predeterminado es el formato de Discord (`{"content": "{title}: {message}"}`). Para ntfy usa
`{"title": "{title}", "message": "{message}"}`; para Telegram,
`{"chat_id": 123, "text": "{title}: {message}"}` con
`webhook_url: "https://api.telegram.org/bot<TOKEN>/sendMessage"`. Consulta
[Configuración](/docs/configuration#webhooks) para ver ejemplos.

### Control por Telegram

Con `telegram_bot_token` configurado (crea un bot con [@BotFather](https://t.me/BotFather)), el motor
consulta el bot mediante long polling y responde a comandos desde tu teléfono:

| Comando | Qué hace |
| --- | --- |
| `/estado` | Vigilancia activada o desactivada, grabaciones activas, nota del horario. |
| `/grabar` | Inicia la vigilancia y la grabación. |
| `/parar` | Detiene la vigilancia (las capturas en curso se cierran y se ponen en cola). |
| `/cola` | Vídeos en espera en la cola de renderizado. |
| `/modelos` | Cuántos canales se están vigilando. |
| `/ayuda` | La lista de comandos. |

Define `telegram_chat_id` como el chat que puede controlar la aplicación. Déjalo vacío al principio, envía
`/start` al bot y este responderá con el id del chat cuando el mensaje venga de un chat desconocido;
después pega ese id en Ajustes. El token y el id del chat se leen al iniciar el motor, así que reinicia el
motor después de cambiarlos.

## Limpieza automática

| Ajuste | Clave de configuración | Predeterminado | Se aplica |
| --- | --- | --- | --- |
| Eliminar vídeos de más de | `cleanup_max_age_days` | `0` (nunca) | Cada 10 min |
| Máximo por modelo | `cleanup_max_gb_per_model` | `0` (sin límite) | Cada 10 min |

La limpieza solo elimina vídeos finales de la carpeta de grabaciones que pertenezcan a la aplicación:
nombres de sesión clásicos y vídeos con nombre personalizado listados en el índice oculto. Los favoritos
nunca se eliminan. La página de ajustes muestra una vista previa de lo que se eliminaría.

Consulta [Biblioteca y estadísticas](/docs/library#automatic-cleanup).

## Rutas

| Ajuste | Clave de configuración | Predeterminado |
| --- | --- | --- |
| Carpeta de grabaciones | `paths.output_dir` | Carpeta Vídeos del sistema |
| Carpeta temporal | `paths.temp_dir` | Carpeta de caché del sistema |
| Ruta de ffmpeg | `paths.ffmpeg_path` | Incluido (Windows) o `ffmpeg` en `PATH` |

Las rutas nuevas se aplican a las siguientes grabaciones y renderizados. Los archivos existentes no se
mueven.

La línea **Carpeta de datos** muestra dónde están `config.yaml` y `models.db`. No se puede editar desde
la aplicación; usa `STREAMRECORDER_DATA` o el modo portátil para cambiarla. Consulta
[Instalación](/docs/install#data-folders).

## Guardar y descartar

La aplicación controla los cambios sin guardar. **Guardar** escribe `config.yaml`; **Descartar** recarga
los últimos valores guardados. Los cambios sin guardar se pierden si sales de la vista de Ajustes o
cierras la aplicación, así que pulsa **Guardar** primero.

Los ajustes cambiados a mano en `config.yaml` mientras la aplicación está abierta se recogen cuando se
recarga el archivo. Si la aplicación muestra valores antiguos, vuelve a abrir la vista de Ajustes o
reinicia la aplicación.

## Claves avanzadas

Estas claves están disponibles en `config.yaml` pero no se muestran en la aplicación:

| Clave | Predeterminado | Significado |
| --- | --- | --- |
| `grace_period_seconds` | `40` | Segundos sin segmentos nuevos antes de considerar terminado un directo. |
| `segment_poll_seconds` | `2.0` | Cada cuánto comprueba el grabador si hay segmentos nuevos. |
| `nvenc_preset` | `p4` | Preajuste del codificador GPU. La escala `p1`–`p7` se asigna al preajuste equivalente de velocidad/calidad de la familia de GPU elegida. |
| `nvenc_cq` | `23` | Nivel de calidad para la recodificación con GPU. Un valor más bajo da mejor calidad y archivos más grandes. |
| `audio_bitrate` | `128k` | Bitrate de audio para los renderizados recodificados. |
| `timezone_offset_hours` | `1` | Zona horaria usada en los nombres de sesión. |
| `timezone_label` | `+01_00` | Etiqueta añadida a los nombres de sesión. |
| `filename_template` | `{model_username}-{platform}-{DateTime}` | Plantilla del nombre del vídeo final (`.mp4` se añade automáticamente). |

Consulta [Configuración](/docs/configuration) para ver el archivo completo.
