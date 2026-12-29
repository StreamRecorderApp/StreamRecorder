---
title: Architecture
sidebar_position: 15
description: How the engine, platform adapters, render pipeline and desktop app fit together.
---

# Architecture

StreamRecorder is a Python engine with a Tauri + Svelte desktop client. The engine owns all state
and does all media work; the app is a local client built around the Ledger workspace (Overview,
Live, Viewer, Models, Library, Rendering, Activity, Schedule, Stats, System and Settings).

```text
┌─────────────────────────────────────────────┐
│ Tauri app (Svelte, TypeScript)              │
│  Live · Library · Rendering · Settings      │
└───────────────┬─────────────────────────────┘
                │ HTTP + SSE on 127.0.0.1:8085
┌───────────────▼─────────────────────────────┐
│ Engine (Python, asyncio + aiohttp)          │
│                                             │
│  main.py          watch loop, recording     │
│  api.py           JSON API and SSE          │
│  web_panel.py     shared panel helpers      │
│                                             │
│  platforms/       chaturbate, stripchat,    │
│                   amateurtv, camsoda        │
│  core/            sessions, config, models, │
│                   render queue, library     │
└───────┬───────────────────────┬─────────────┘
        │ ffmpeg                │ ffprobe
        ▼                       ▼
  temp segments  ───────►  MP4 in output folder
```

## Components

| Component | Responsibility |
| --- | --- |
| `engine.py` | Headless entry point: parses arguments and starts the engine. |
| `main.py` | Watch loop, recording workers, render slots, post-processing, startup recovery. |
| `api.py` | Local JSON API, SSE events, live HLS proxy, settings and model actions. |
| `web_panel.py` | Shared helpers used by the API and the legacy web panel. |
| `record_url.py` | Direct URL recorder CLI and shared room URL parser. |
| `platforms/` | One adapter per platform plus the shared base class. |
| `core/session_manager.py` | Active sessions, focus mode, recording state, render queue. |
| `core/config_manager.py` | `config.yaml` defaults, path resolution, ffmpeg resolution. |
| `core/models_store.py` | `models.yaml` parsing, reloading and atomic writes. |
| `core/encoders.py` | GPU encoder detection and flags (NVENC, AMF, QSV, VA-API, VideoToolbox) with CPU fallback. |
| `core/nvenc_worker.py` | Remux and GPU/CPU re-encode render pipeline, output naming. |
| `core/postprocess.py` | Merge gap, short-video discard, candidate tracking. |
| `core/fmp4_fix.py` | Fragment merging and timestamp correction for fMP4 streams. |
| `core/library.py` | Video listing, thumbnails, duration cache, stats, junk check. |
| `core/favorites.py`, `playlists.py`, `watched.py` | Library metadata in JSON files. |
| `core/recorder_watcher.py` | Watches segment folders for progress and stalls. |
| `app/` | Tauri + Svelte desktop client: the Ledger workspace (Overview, Live, Viewer, Models, Library, Rendering, Activity, Schedule, Stats, System, Settings), themes and English/Spanish UI. |
| `website/` | This documentation site (Docusaurus). |
| `packaging/` | Build scripts, signing helpers and package manager manifests. |
| `scripts/` | Developer utilities such as icon generation. |
| `tests/` | Python test suite (pytest). |

## Recording lifecycle

1. The watch loop loads enabled models and asks the platform adapter for a stream URL.
2. If the stream is live and recordable, the engine creates a session directory under the
   temporary folder.
3. The adapter starts capture. Standard HLS adapters download playlists and segments in worker
   threads (with `curl_cffi` browser-like TLS where needed), validate each segment and write it to
   the session folder; AmateurTV HLS capture uses ffmpeg. The session manager tracks the task and
   the live URL.
4. A watcher checks segment progress. If no new segments arrive for `stall_seconds`, the task is
   cancelled and restarted. If none arrive for `grace_period_seconds`, the stream is considered
   finished.
5. When the task ends, the engine checks for real segments. If there are any, the session is
   queued for rendering; if not, the temporary folder is removed.
6. Rendering joins the segments, writes the MP4 to the output folder, removes the temporary
   session and records the result in the render history.

## Render pipeline

The render queue is an `asyncio.Queue`. A fixed number of slots (`max_concurrent_renders`)
consume it.

- **Copy mode** merges the fragments and fixes fMP4 timestamp jumps. It does not decode.
- **Re-encode mode** decodes and encodes with the best available GPU encoder for the chosen codec
  (NVENC, AMF, Quick Sync, VA-API or VideoToolbox), falling back to the next GPU encoder and then
  to the CPU (`libx264`, `libx265`, `libsvtav1`/`libaom-av1`).
- Output writes are serialized so several renders do not copy to disk at the same time.
- The post-processor merges sessions of the same model that are less than `merge_gap_minutes`
  apart, then moves videos shorter than `min_recording_seconds` to `Descartados`.
- Interrupted intermediate files are removed at startup.

## Live proxy

The engine resolves the platform stream and serves it as HLS from the local API. The viewer
prefers hls.js whenever Media Source Extensions are available, which keeps separate video and
audio playlists in sync and honours the quality selector; native HLS is kept for Safari
(ManagedMediaSource) or when hls.js is unavailable. Chaturbate audio may be a separate playlist;
the engine exposes a master playlist that combines video and audio and prefetches segments so
they do not expire before playback.

The proxy never exposes the platform URL to the webview directly, which keeps headers and tokens
in the engine.

## Storage

| Location | Contents |
| --- | --- |
| Data folder | `config.yaml`, `models.yaml`, `app_state.json`, `favorites.json`, `playlists.json`, `watched.json`, `tags.json`. |
| Temporary folder | One directory per active or pending session, plus render intermediates. |
| Recordings folder | Final MP4 files, optionally one subfolder per model. |
| App resources (Windows) | Bundled `ffmpeg.exe` and `ffprobe.exe`. |

Metadata is written atomically: a temporary file is written and then replaced, so a crash does
not leave a half-written JSON file.

## Concurrency and safety

- The engine runs on a single asyncio loop. Blocking work (disk scans, ffprobe, file copies) is
  moved to threads where needed.
- Each recording is an asyncio task tracked by the session manager. Stopping watching cancels new
  work but lets active captures close cleanly.
- Preemption cancels the lowest-priority, newest recording and keeps its segments.
- The API listens on `127.0.0.1` and rejects foreign `Origin` headers.
- The app and engine are separate processes, so closing the window does not kill a render unless
  the app asks the engine to shut down.

## Adding a platform

1. Read `platforms/base.py` and an existing adapter.
2. Implement stream resolution and recording for the new platform.
3. Add the adapter to the connector map in `main.py`.
4. Add the platform name to the URL parser and to the app's platform selector.
5. Test live, offline, private and rate-limited cases.
6. Document the supported URL shapes.

Platform adapters are the most fragile part of the project because platforms change their APIs
without notice. Keep error messages specific and log the HTTP status.

## Design choices

- **Segments first.** Recording to segments makes crashes, stalls and preemption survivable.
- **Copy by default.** Remuxing is fast, lossless and works everywhere. Re-encoding is opt-in.
- **Local only.** No cloud, no account and no telemetry in the app; the docs site uses cookieless
  GoatCounter analytics.
- **Files are the source of truth.** The library reads the recordings folder; metadata is a
  sidecar, not a database.
- **One model list.** `models.yaml` is the only place models live, editable by hand or by the app.
