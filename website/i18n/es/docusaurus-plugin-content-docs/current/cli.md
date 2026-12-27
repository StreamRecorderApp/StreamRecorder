---
title: CLI y API
sidebar_position: 12
description: Ejecuta el motor sin interfaz y usa su API HTTP local.
---

# CLI y API

El motor de Python puede ejecutarse sin la aplicación de escritorio. Expone una API HTTP local para la
aplicación y para scripts.

## Requisitos

- Python 3.12 o posterior.
- `aiohttp` y `pyyaml` (`pip install -r requirements.txt`).
- ffmpeg y ffprobe en `PATH`, o configurados en `config.yaml`.

## Ejecutar el motor

```bash
python engine.py --data-dir . --port 8085
```

| Argumento | Predeterminado | Significado |
| --- | --- | --- |
| `--data-dir` | Obligatorio | Carpeta que contiene `config.yaml`, `models.yaml` y archivos de estado. |
| `--port` | `8085` | Puerto HTTP. |
| `--host` | `127.0.0.1` | Dirección de escucha. Usa `0.0.0.0` para llegar al panel desde otras máquinas. |
| `--start-recording` | Desactivado | Empezar a vigilar de inmediato en lugar de esperar al estado guardado. |

Ejemplo con una carpeta de datos dedicada:

```bash
python engine.py --data-dir "$HOME/.local/share/StreamRecorder" --port 8085 --start-recording
```

El motor escucha en `127.0.0.1` de forma predeterminada. Para abrir el panel desde otra máquina (un
servidor), usa `--host 0.0.0.0` y lee primero
[Ejecutar en un servidor (Docker)](/docs/server): el panel controla todo el programa y está protegido por
el token del motor.

## Sidecar de la aplicación de escritorio

La aplicación Tauri inicia el motor empaquetado (`StreamRecorderEngine`) con la carpeta de datos y el
puerto. Para desarrollo, puedes apuntarla al motor de Python:

```powershell
$env:STREAMRECORDER_ENGINE_PY = "C:\path\to\StreamRecorder\engine.py"
$env:STREAMRECORDER_DATA = "C:\path\to\data"
```

```bash
export STREAMRECORDER_ENGINE_PY="$PWD/engine.py"
export STREAMRECORDER_DATA="$PWD"
```

Usa `STREAMRECORDER_PORT` para cambiar el puerto.

## Resumen de la API

Las rutas de la API descritas aquí están bajo `/api` y devuelven JSON salvo que se indique otra cosa. Las
peticiones de un navegador con un `Origin` ajeno se rechazan; las peticiones sin `Origin` (curl, scripts)
se permiten. La aplicación de escritorio usa sus propios orígenes permitidos.

| Método | Ruta | Propósito |
| --- | --- | --- |
| `GET` | `/api/ping` | Comprobación de estado. |
| `GET` | `/api/state` | Estado completo: modelos, grabaciones, cola de renderizado, discos, historial. |
| `GET` | `/api/events` | Flujo de Server-Sent Events (`state`, `notify`). |
| `GET` | `/api/log?limit=400` | Líneas recientes del registro del motor. |
| `GET` | `/api/settings` | Ajustes, rutas, códecs y ruta de ffmpeg incluido. |
| `POST` | `/api/settings` | Actualizar ajustes. |
| `POST` | `/api/recording` | `{"action":"start"}` o `{"action":"stop"}`. |
| `POST` | `/api/model` | Acciones sobre modelos (pausar, prioridad, enfoque, etc.). |
| `POST` | `/api/models/add` | Añadir un modelo a partir de una URL o un nombre de usuario. |
| `POST` | `/api/recover-temp` | Poner en cola para renderizado sesiones temporales huérfanas. |
| `POST` | `/api/notify/test` | Enviar una notificación de prueba. |
| `POST` | `/api/shutdown` | Cerrar grabaciones, detener renderizados y apagar. |
| `GET` | `/api/updates/latest.json` | Manifiesto de actualizaciones usado por la aplicación. |
| `GET` | `/api/profile?model=platform::user` | Datos del perfil público (campos de la plataforma, información en caché). `refresh=1` fuerza una nueva descarga. |
| `GET` | `/api/profile/avatar?model=platform::user` | Foto de perfil en caché. |
| `GET` | `/api/profile/media?model=platform::user&id=...` | Foto pública en caché o miniatura de vídeo de un perfil (`media[].id`). |
| `GET` | `/api/live` | Información del directo. |
| `GET` | `/api/live/hls/{token}.m3u8` | Lista maestra HLS del directo. |
| `GET` | `/api/live/hls/{token}/video.m3u8` | Lista de vídeo. |
| `GET` | `/api/live/hls/{token}/audio.m3u8` | Lista de audio. |
| `GET` | `/api/live/seg/{token}/{name}` | Proxy de segmentos HLS. |
| `GET` | `/api/live/remux/{token}/index.m3u8` | Lista del directo remux. |
| `GET` | `/api/live/remux/{token}/{name}` | Segmento del directo remux. |

Los endpoints de directo son internos del visor. Sus tokens caducan y no son una API pública estable.

## Ejemplos

Comprobación de estado:

```bash
curl http://127.0.0.1:8085/api/ping
```

Empezar a vigilar:

```bash
curl -X POST http://127.0.0.1:8085/api/recording \
  -H "Content-Type: application/json" \
  -d '{"action":"start"}'
```

Añadir un modelo:

```bash
curl -X POST http://127.0.0.1:8085/api/models/add \
  -H "Content-Type: application/json" \
  -d '{"raw":"https://chaturbate.com/example_model/","platform":"Chaturbate"}'
```

Leer el estado:

```bash
curl http://127.0.0.1:8085/api/state
```

Seguir los eventos:

```bash
curl -N http://127.0.0.1:8085/api/events
```

El flujo de eventos envía:

- `state` cuando cambian los modelos, las grabaciones, los renderizados o los discos;
- `notify` con `title`, `message` y `time` para las notificaciones.

## Seguridad

- El motor escucha en `127.0.0.1` de forma predeterminada. Con `--host 0.0.0.0` (modo servidor), el panel
  pide el token del motor desde otras máquinas.
- El token se genera en `.engine_token` dentro de la carpeta de datos, o se toma de `SR_ENGINE_TOKEN`.
  Envíalo en `X-SR-Token` (o `?token=`), o inicia sesión una vez en `/login` para que el navegador conserve
  la cookie `sr_token`.
- Las peticiones con cabecera `Origin` deben venir de los orígenes propios de la aplicación.
- El motor puede iniciar y detener grabaciones y eliminar archivos a través de la API. Trata el acceso como
  acceso completo y no expongas el puerto a internet sin HTTPS y un proxy inverso.

## Registros

El motor mantiene un registro en memoria de tamaño limitado y también imprime en stdout. La aplicación lo
muestra en **Actividad** o **Sistema → Registro**. Para un informe de error, incluye:

- la versión instalada;
- el sistema operativo;
- las líneas relevantes del registro;
- si el problema es de grabación, renderizado o del visor en directo.

Usa `/api/log?limit=800` para el número máximo de líneas.
