---
title: Open source and self-hosted
sidebar_position: 4
slug: /self-hosted
description: StreamRecorderApp is GPL-3.0 open source, runs locally, and can be self-hosted with Docker or the headless engine.
---

# Open source and self-hosted

StreamRecorderApp is free software under **GPL-3.0**. You can audit the code, build it
yourself, run the desktop app on Windows, macOS or Linux, or run the same engine headless on a
computer or server you control.

## What "self-hosted" means here

- **Your machine runs the whole app.** Recording, the nine-camera viewer, the local library and
  the render queue all run in the local Python engine; the desktop app is a Tauri client.
- **You choose the folders.** Models, settings, logs and MP4 files stay where you put them.
- **No account or cloud service.** There is no StreamRecorderApp subscription, remote dashboard
  or hosted archive. The app sends no telemetry.
- **Docker is optional.** The repository ships a `Dockerfile` and `docker-compose.yml`, and the
  engine serves the web panel on port `8085`.

## Ways to run it

| Option | Best for | Start here |
| --- | --- | --- |
| Desktop app | Everyday use with tray icon, notifications and automatic updates | [Install](/docs/install) |
| Docker | A home server or NAS-like machine with a browser panel | [Run on a server](/docs/server) |
| Headless engine | Scripting, automation and the local HTTP API | [CLI and API](/docs/cli) |
| From source | Development and auditing the build | [Build from source](/docs/build) |

## Security and privacy notes

- The local API listens on `127.0.0.1` and rejects foreign `Origin` headers. When you expose the
  Docker panel on a network, use the engine token and put it behind a trusted network or reverse
  proxy with TLS.
- Downloads and releases are published with `SHA256SUMS` and an OpenPGP signature. See
  [Verify downloads](/docs/verify).
- The app has no telemetry. This documentation site uses cookieless GoatCounter analytics; see
  [Privacy](/docs/privacy) for the full data flow.
- The app records public rooms only and does not bypass DRM, private rooms or paid access. See
  [Responsible recording](/docs/responsible-use).

## Factual comparisons

- [StreamRecorderApp vs StreamRecorder.io](/docs/compare/streamrecorder-vs-streamrecorder-io)
- [StreamRecorderApp vs CaptureGem](/docs/compare/streamrecorder-vs-capturegem)
- [StreamRecorderApp vs VodLabs Recorder](/docs/compare/streamrecorder-vs-vodlabs)
- [StreamRecorderApp vs Streamlink, yt-dlp and OBS](/docs/compare/streamrecorder-vs-streamlink-yt-dlp-obs)

Source code and licence: [github.com/StreamRecorderApp/StreamRecorder](https://github.com/StreamRecorderApp/StreamRecorder).
