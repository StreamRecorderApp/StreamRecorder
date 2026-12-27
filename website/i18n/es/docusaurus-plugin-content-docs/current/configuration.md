---
title: Configuración
sidebar_position: 11
description: Referencia completa de config.yaml y de la carpeta de datos.
---

# Configuración

StreamRecorder guarda su configuración en `config.yaml`, en la carpeta de datos. La aplicación de
escritorio crea un archivo predeterminado en el primer inicio; también puedes copiar
`config.example.yaml` del repositorio.

```yaml
paths:
  temp_dir: ""
  output_dir: ""
  ffmpeg_path: "ffmpeg"

settings:
  check_interval_seconds: 30
  max_concurrent_renders: 2
  max_concurrent_recordings: 0
  recording_quality: "best"
  render_mode: "copy"
  grace_period_seconds: 40
  segment_poll_seconds: 2.0
  nvenc_preset: "p4"
  nvenc_cq: 23
  audio_bitrate: "128k"
  timezone_offset_hours: 1
  timezone_label: "+01_00"
  filename_template: "{model_username}-{platform}-{DateTime}"
  merge_gap_minutes: 10
  min_recording_seconds: 0
  min_free_gb: 20
  recording_on_launch: "off"
  notify_on_live: true
  notify_on_render: false
  close_to_tray: true
  focus_new_models: false
  stall_seconds: 90
  video_codec: "h264"
  folder_per_model: true
  cleanup_max_age_days: 0
  cleanup_max_gb_per_model: 0
  update_channel: "stable"
  proxy_url: ""
  dns_servers: ""
  webhook_url: ""
  webhook_template: '{"content": "{title}: {message}"}'
  record_schedule_enabled: false
  record_schedule_from: "00:00"
  record_schedule_to: "08:00"
  post_action_command: ""
  telegram_bot_token: ""
  telegram_chat_id: ""
  low_priority: true
  hwaccel: "auto"

models: []
```

`models` es una clave heredada. La lista de modelos está en `models.yaml`; consulta
[Modelos y plataformas](/docs/models).

## Rutas

| Clave | Predeterminado | Significado |
| --- | --- | --- |
| `temp_dir` | Carpeta de caché del sistema | Dónde se escriben los segmentos mientras se graba y se renderiza. |
| `output_dir` | Carpeta Vídeos del sistema | Dónde se guardan los archivos MP4 finales. |
| `ffmpeg_path` | `ffmpeg` o incluido | Binario de ffmpeg. Déjalo vacío para usar la compilación incluida de Windows. |

### Rutas predeterminadas

| Sistema | `temp_dir` | `output_dir` |
| --- | --- | --- |
| Windows | `%LOCALAPPDATA%\StreamRecorder\temp` | `%USERPROFILE%\Videos\StreamRecorder` |
| macOS | `~/Library/Caches/StreamRecorder/temp` | `~/Movies/StreamRecorder` |
| Linux | `~/.cache/StreamRecorder/temp` | `~/Videos/StreamRecorder` |

Si una ruta está vacía o pertenece a otro sistema operativo, el motor la sustituye por la ruta
predeterminada del sistema actual. Una ruta copiada de Windows a macOS (o al revés) no rompe la
aplicación.

La propia carpeta de datos la elige la aplicación de escritorio, no `config.yaml`:

| Sistema | Carpeta de datos |
| --- | --- |
| Windows | `%APPDATA%\StreamRecorder` |
| macOS | `~/Library/Application Support/StreamRecorder` |
| Linux | `~/.local/share/StreamRecorder` |

Cámbiala con `STREAMRECORDER_DATA`, o usa el modo portátil colocando `config.yaml` junto al ejecutable.

## Referencia de ajustes

| Clave | Tipo | Predeterminado | Significado |
| --- | --- | --- | --- |
| `check_interval_seconds` | número | `30` | Segundos entre comprobaciones de modelos. |
| `max_concurrent_renders` | número | `2` | Renderizados que se ejecutan al mismo tiempo. |
| `max_concurrent_recordings` | número | `0` | Grabaciones al mismo tiempo. `0` = sin límite. |
| `recording_quality` | cadena | `best` | `best` (mayor resolución), `bitrate` (mayor anunciado) o un límite de altura como `720p`. |
| `render_mode` | cadena | `copy` | `copy` (remux) o `nvenc` (recodificar con la GPU, con respaldo en la CPU). |
| `hwaccel` | cadena | `auto` | Decodificar en la GPU al recodificar (`auto`) o en la CPU (`off`). |
| `grace_period_seconds` | número | `40` | Segundos sin segmentos nuevos antes de considerar terminado el directo. |
| `segment_poll_seconds` | número | `2.0` | Cada cuánto comprueba el grabador si hay segmentos nuevos. |
| `nvenc_preset` | cadena | `p4` | Preajuste del codificador GPU (`p1` el más rápido a `p7` el más lento/mejor calidad; se asigna a cada familia de GPU). |
| `nvenc_cq` | número | `23` | Calidad del codificador GPU. Más bajo = mejor y más grande. |
| `audio_bitrate` | cadena | `128k` | Bitrate de audio para los renderizados recodificados. |
| `timezone_offset_hours` | número | `1` | Desplazamiento usado en los nombres de sesión. |
| `timezone_label` | cadena | `+01_00` | Etiqueta añadida a los nombres de sesión. |
| `filename_template` | cadena | `{model_username}-{platform}-{DateTime}` | Plantilla del nombre del vídeo final. Marcadores: `{model_username}`, `{Platform}`, `{platform}`, `{DateTime}`, `{Date}`, `{Time}`. `.mp4` se añade automáticamente. |
| `merge_gap_minutes` | número | `10` | Unir clips del mismo modelo separados por menos de esto. `0` = nunca. |
| `min_recording_seconds` | número | `0` | Mover los vídeos finales más cortos que esto (tras unirlos) a la carpeta `Descartados` dentro de la carpeta temporal. `0` = nunca. |
| `min_free_gb` | número | `20` | Pausar grabaciones nuevas por debajo de este espacio libre. `0` = desactivado. |
| `recording_on_launch` | cadena | `off` | `off`, `on` o `last`. |
| `low_priority` | booleano | `true` | Ejecutar el motor y ffmpeg con prioridad inferior a la normal. Se aplica tras reiniciar. |
| `record_schedule_enabled` | booleano | `false` | Iniciar grabaciones nuevas solo dentro de la ventana diaria. |
| `record_schedule_from` / `record_schedule_to` | cadena | `00:00` / `08:00` | Ventana diaria en `HH:MM`; puede cruzar la medianoche. |
| `post_action_command` | cadena | `""` | Comando que se ejecuta cuando un vídeo final está listo. Vacío = desactivado. |
| `notify_on_live` | booleano | `true` | Avisar cuando un modelo con campana se ponga en directo. |
| `focus_new_models` | booleano | `false` | Añadir un modelo mientras el modo enfoque está activo también lo añade al modo enfoque. |
| `notify_on_render` | booleano | `false` | Avisar cuando termina un renderizado. |
| `close_to_tray` | booleano | `true` | La X de la ventana minimiza a la bandeja. |
| `stall_seconds` | número | `90` | Reiniciar una grabación tras este número de segundos sin segmentos nuevos. `0` = desactivado. |
| `video_codec` | cadena | `h264` | `h264`, `hevc` o `av1` para recodificar con GPU/CPU. |
| `folder_per_model` | booleano | `true` | Guardar los vídeos de cada modelo en su propia carpeta. |
| `cleanup_max_age_days` | número | `0` | Eliminar vídeos de más antigüedad que esto. `0` = nunca. |
| `cleanup_max_gb_per_model` | número | `0` | GB máximos por modelo. `0` = sin límite. |
| `update_channel` | cadena | `stable` | `stable` o `beta`. |
| `proxy_url` | cadena | `""` | Proxy HTTP/HTTPS para las conexiones salientes. Vacío = directo. Se aplica tras reiniciar el motor. |
| `dns_servers` | cadena | `""` | Servidores DNS personalizados para descargas con huella de navegador, separados por espacios o comas. Vacío = sistema. |
| `telegram_bot_token` | cadena | `""` | Token del bot de Telegram para control remoto. Vacío = desactivado. Se aplica tras reiniciar el motor. |
| `telegram_chat_id` | cadena | `""` | Solo este chat de Telegram puede controlar el bot. Vacío = cualquier chat. |
| `webhook_url` | cadena | `""` | URL que recibe los avisos de la aplicación como JSON. Vacío = desactivado. |
| `webhook_template` | cadena | Formato Discord | Cuerpo JSON con los marcadores `{title}`, `{message}`, `{target}`, `{model}`, `{platform}` y `{time}`. |

### Proxy

`proxy_url` se usa en todas las conexiones salientes: las peticiones a las plataformas, el visor en
directo, las descargas de perfiles públicos y multimedia y la grabación con ffmpeg. ffmpeg lo recibe como
`-http_proxy`, así que la grabación también pasa por él. Solo se admiten proxies HTTP y HTTPS
(`http://user:pass@host:port`).

### Webhooks {#webhooks}

Cada aviso que muestra la aplicación (modelo en directo, vídeo listo, poco disco, el aviso de prueba)
también se envía a `webhook_url` con un POST de `webhook_template` representado como JSON:

```yaml
webhook_url: "https://discord.com/api/webhooks/123/abc"
webhook_template: '{"content": "{title}: {message}"}'   # Discord (default)

webhook_url: "https://ntfy.sh/mi-tema"
webhook_template: '{"title": "{title}", "message": "{message}"}'   # ntfy

webhook_url: "https://api.telegram.org/bot<TOKEN>/sendMessage"
webhook_template: '{"chat_id": 123456, "text": "{title}: {message}"}'   # Telegram
```

Los valores se escapan como JSON antes de sustituir los marcadores, así que las comillas y los saltos de
línea del mensaje no rompen el cuerpo.

## Variables de entorno

| Variable | La usa | Significado |
| --- | --- | --- |
| `STREAMRECORDER_DATA` | Aplicación de escritorio | Carpeta de datos con `config.yaml`, `models.yaml` y archivos de estado. |
| `STREAMRECORDER_PORT` | Aplicación de escritorio | Puerto del motor. Predeterminado `8085`. |
| `STREAMRECORDER_ENGINE_PY` | Aplicación de escritorio | Ejecutar `engine.py` directamente en lugar del sidecar empaquetado (desarrollo). |
| `SR_FFMPEG_DIR` | Motor | Carpeta que contiene `ffmpeg`/`ffprobe` incluidos. La define la aplicación. |
| `SR_ENGINE_TOKEN` | Motor | Token fijo del motor en lugar del `.engine_token` generado (Docker/servidor). |

## Cómo funciona la recarga

- El motor recarga `config.yaml` antes de cada renderizado y antes de cada ciclo de vigilancia.
- `models.yaml` se recarga cuando cambia su hora de modificación.
- Los ajustes cambiados en la aplicación se escriben en disco inmediatamente después de **Guardar**.
- Los ajustes cambiados a mano se recogen en la siguiente recarga; la aplicación puede mostrar valores
  antiguos hasta que vuelvas a abrir la vista.

## Notas sobre YAML

- Usa espacios, no tabulaciones.
- Entrecomilla los nombres de usuario que YAML podría leer como booleanos o números, como `"no"`, `"on"`
  o `"123"`. La aplicación los entrecomilla automáticamente al escribir el archivo.
- Las rutas con barras invertidas en Windows pueden usar barras normales (`C:/Users/me/Videos`) para evitar
  problemas de escape.
- Mantén `models.yaml` como la única lista de modelos. No pongas modelos en `config.yaml`.

## Copias de seguridad

Haz una copia de seguridad de toda la carpeta de datos para conservar:

- los ajustes;
- los modelos;
- los favoritos;
- las listas de reproducción;
- el estado de visualización;
- las etiquetas de los vídeos;
- la copia de migración antigua `urls.txt.bak`.

La carpeta de grabaciones es independiente y se puede respaldar por separado. Los favoritos y las listas
de reproducción guardan rutas relativas a la carpeta de grabaciones, así que mantén la misma estructura
al restaurar.
