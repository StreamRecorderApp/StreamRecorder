---
title: Run on a server (Docker)
sidebar_position: 4
description: Install StreamRecorder with Docker on a server and use the web panel from any browser.
---

# Run on a server (Docker)

The engine is the same program the desktop app uses. It serves the whole interface as a web page,
so it can run headless on a server and you open it from any browser on your network.

The repository ships a `Dockerfile` and a `docker-compose.yml` ready to use.

## Start it

```bash
git clone https://github.com/StreamRecorderApp/StreamRecorder.git
cd StreamRecorder
docker compose up -d --build
```

Or use the published image instead of building it:

```bash
docker compose pull
docker compose up -d
```

The panel listens on port `8085`:

- From the server: `http://127.0.0.1:8085`
- From another machine: `http://<server-ip>:8085`

The first visit from another machine asks for the **engine token**. If you did not set
`SR_ENGINE_TOKEN`, it is generated in the data volume:

```bash
docker compose exec streamrecorder cat /data/.engine_token
```

Paste it in the form (or open `http://<server-ip>:8085/?token=<token>` once) and the browser keeps
a cookie. From the panel you can add models, start recording, watch the live viewer, browse the
library and change settings exactly like in the desktop app.

Recording does not start by itself on a server. Press the watching / start button in the panel,
or set **Settings → Recording → When the app opens, watching** to **Starts active** (or **As it
was when closed**) so it resumes after a restart.

## Volumes

| Volume | Contents |
| --- | --- |
| `./data` | `config.yaml`, `models.yaml`, engine token, temporary segments and logs. |
| `./recordings` | Finished videos (`/recordings/StreamRecorder`). |

Back up `./data` to keep your model list and settings, and `./recordings` for the videos.

## Without Docker

On any Linux machine with Python 3.12+, ffmpeg and the requirements installed:

```bash
pip install -r requirements.txt
python engine.py --data-dir ~/streamrecorder-data --host 0.0.0.0 --port 8085
```

`--host 0.0.0.0` makes the panel reachable from other machines. Without it the engine only
listens on `127.0.0.1`, like the desktop app.

## Security

The panel can start recordings, delete files and change every setting, so treat access as full
access:

- A token is required. Requests from other machines need it; from `127.0.0.1` the panel opens
  directly.
- Do not expose port `8085` to the internet as is: the traffic is plain HTTP and the token would
  travel in clear text. If you need remote access, put it behind a reverse proxy with HTTPS and
  authentication (Caddy, nginx, Traefik…), or use a VPN such as WireGuard or Tailscale.
- Use a long random token. Set it with `SR_ENGINE_TOKEN` in `docker-compose.yml` instead of
  relying on the generated one if you prefer to manage it yourself.

## Hardware acceleration (optional)

By default videos are merged without re-encoding (`render_mode: copy`), which works on any CPU.
If your server has a compatible GPU and you want GPU re-encoding, install the matching container
toolkit on the host (NVIDIA Container Toolkit for NVENC; for Intel/AMD use VA-API or Quick Sync)
and give the container access to the GPU, for example:

```yaml
    gpus: all
```

You also need the matching driver inside the container; see the
[NVIDIA Container Toolkit documentation](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/).
If no GPU encoder is usable, the engine falls back to the CPU.

## Updating

```bash
git pull
docker compose up -d --build
```

Your data stays in the volumes.
