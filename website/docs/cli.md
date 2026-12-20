---
title: CLI and API
sidebar_position: 12
description: Run the engine headless and use its local HTTP API.
---

# CLI and API

The Python engine can run without the desktop app. It exposes a local HTTP API for the app and
for scripts.

## Requirements

- Python 3.12 or later.
- `aiohttp` and `pyyaml` (`pip install -r requirements.txt`).
- ffmpeg and ffprobe in `PATH`, or configured in `config.yaml`.

## Run the engine

```bash
python engine.py --data-dir . --port 8085
```

| Argument | Default | Meaning |
| --- | --- | --- |
| `--data-dir` | Required | Folder containing `config.yaml`, `models.yaml` and state files. |
| `--port` | `8085` | HTTP port. |
| `--host` | `127.0.0.1` | Address to listen on. Use `0.0.0.0` to reach the panel from other machines. |
| `--start-recording` | Off | Start watching immediately instead of waiting for the saved state. |

Example with a dedicated data folder:

```bash
python engine.py --data-dir "$HOME/.local/share/StreamRecorder" --port 8085 --start-recording
```

The engine listens on `127.0.0.1` by default. To open the panel from another machine (a server),
use `--host 0.0.0.0` and read [Run on a server (Docker)](/docs/server) first: the panel controls
the whole program and is protected by the engine token.

## Desktop app sidecar

The Tauri app starts the packaged engine (`StreamRecorderEngine`) with the data folder and port.
For development, you can point it at the Python engine:

```powershell
$env:STREAMRECORDER_ENGINE_PY = "C:\path\to\StreamRecorder\engine.py"
$env:STREAMRECORDER_DATA = "C:\path\to\data"
```

```bash
export STREAMRECORDER_ENGINE_PY="$PWD/engine.py"
export STREAMRECORDER_DATA="$PWD"
```

Use `STREAMRECORDER_PORT` to change the port.

## API overview

The API routes described here are under `/api` and return JSON unless noted. Requests from a
browser with a foreign `Origin` are rejected; requests with no `Origin` (curl, scripts) are
allowed. The desktop app uses its own allowed origins.

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/ping` | Health check. |
| `GET` | `/api/state` | Full state: models, recordings, render queue, disks, history. |
| `GET` | `/api/events` | Server-Sent Events stream (`state`, `notify`). |
| `GET` | `/api/log?limit=400` | Recent engine log lines. |
| `GET` | `/api/settings` | Settings, paths, codecs and bundled ffmpeg path. |
| `POST` | `/api/settings` | Update settings. |
| `POST` | `/api/recording` | `{"action":"start"}` or `{"action":"stop"}`. |
| `POST` | `/api/model` | Model actions (pause, priority, focus, etc.). |
| `POST` | `/api/models/add` | Add a model from a URL or username. |
| `POST` | `/api/recover-temp` | Queue orphan temporary sessions for rendering. |
| `POST` | `/api/notify/test` | Send a test notification. |
| `POST` | `/api/shutdown` | Close recordings, stop renders and shut down. |
| `GET` | `/api/updates/latest.json` | Update manifest used by the app. |
| `GET` | `/api/profile?model=platform::user` | Public profile data (platform fields, cached info). With `profile_online_search` on, also online results and other-platform profiles. `refresh=1` forces a redownload. |
| `GET` | `/api/profile/avatar?model=platform::user` | Cached profile photo. |
| `GET` | `/api/profile/media?model=platform::user&id=...` | Cached public photo or video thumbnail from a profile (`media[].id`). |
| `GET` | `/api/live` | Live stream information. |
| `GET` | `/api/live/hls/{token}.m3u8` | Live HLS master playlist. |
| `GET` | `/api/live/hls/{token}/video.m3u8` | Video playlist. |
| `GET` | `/api/live/hls/{token}/audio.m3u8` | Audio playlist. |
| `GET` | `/api/live/seg/{token}/{name}` | HLS segment proxy. |
| `GET` | `/api/live/remux/{token}/index.m3u8` | Remuxed live playlist. |
| `GET` | `/api/live/remux/{token}/{name}` | Remuxed live segment. |

The live endpoints are internal to the viewer. Their tokens expire and are not a stable public
API.

## Examples

Health check:

```bash
curl http://127.0.0.1:8085/api/ping
```

Start watching:

```bash
curl -X POST http://127.0.0.1:8085/api/recording \
  -H "Content-Type: application/json" \
  -d '{"action":"start"}'
```

Add a model:

```bash
curl -X POST http://127.0.0.1:8085/api/models/add \
  -H "Content-Type: application/json" \
  -d '{"raw":"https://chaturbate.com/example_model/","platform":"Chaturbate"}'
```

Read the state:

```bash
curl http://127.0.0.1:8085/api/state
```

Follow events:

```bash
curl -N http://127.0.0.1:8085/api/events
```

The event stream sends:

- `state` when models, recordings, renders or disks change;
- `notify` with `title`, `message` and `time` for notifications.

## Security

- The engine listens on `127.0.0.1` by default. With `--host 0.0.0.0` (server mode) the panel asks
  for the engine token from other machines.
- The token is generated in `.engine_token` inside the data folder, or taken from
  `SR_ENGINE_TOKEN`. Send it in `X-SR-Token` (or `?token=`), or log in once at `/login` so the
  browser keeps the `sr_token` cookie.
- Requests with an `Origin` header must come from the app's own origins.
- The engine can start and stop recordings and delete files through the API. Treat access as
  full access, and do not expose the port to the internet without HTTPS and a reverse proxy.

## Logs

The engine keeps a bounded in-memory log and also prints to stdout. The app shows it in
**System → System and log**. For a bug report, include:

- the installed version;
- the operating system;
- the relevant log lines;
- whether the problem is recording, rendering or the live viewer.

Use `/api/log?limit=800` for the maximum number of lines.
