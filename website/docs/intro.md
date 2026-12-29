---
title: "StreamRecorder documentation: features, install and guides"
sidebar_label: Overview
sidebar_position: 1
slug: /
description: What StreamRecorderApp records, how the engine and desktop app fit together, and where to find install and platform guides.
---

# StreamRecorder documentation

StreamRecorder is a live stream recorder for **Chaturbate**, **Stripchat**, **AmateurTV** and
**CamSoda**. It watches the models you choose, records when they are live and public, merges the
fragments into MP4 files, and gives you a library to play, organize and clean them up.

It has two parts:

- a **Python engine** that does the watching, recording, rendering and serving;
- a **desktop app** built with Tauri and Svelte for Windows, macOS and Linux, with the Ledger
  workspace.

You can use the desktop app, run the engine headless, or both.

:::note
**Public is not permission to record.** Use StreamRecorder only for content you are allowed to
record, respect the platform terms and the law where you live, and read the
[responsible recording guide](/docs/responsible-use). 18+.
:::

## What it does

- Watches the models in `models.yaml` and records when they are live and public.
- Saves the stream in segments, so a stall, crash or power cut does not lose everything.
- Merges the fragments into MP4, either remuxing without re-encoding or re-encoding with the GPU
  when available (NVENC, AMD AMF, Intel Quick Sync, VA-API or VideoToolbox) and CPU fallback
  (H.264, HEVC or AV1).
- Keeps a library with thumbnails, a built-in player, resume points, favorites, playlists, tags,
  stats, an unseen view and automatic cleanup.
- Opens up to nine live streams in a grid from the **Viewer** section, with saved camera sets and
  a quality selector while recordings continue in the background.
- Organizes the app into the **Ledger** workspace: Overview, Live, Viewer, Models, Library,
  Rendering, Activity, Schedule, Stats, System and Settings, with OLED, Dark and Light themes and
  side or top navigation.
- Finds an exact model by pasting a room link into a search box, even when the same username
  exists on another platform.
- Decrypts streams that use a public key (AmateurTV HLS SAMPLE-AES and EasyStream ClearKey).
- Updates itself from inside the app on the stable or beta channel, with rendered release notes in
  the selected language.
- Speaks Spanish and English; the interface, logs, notifications, tray menu and update notes follow
  the app language, which follows the system language by default.

## Supported platforms

| Platform | Recording | Live viewer | Notes |
| --- | --- | --- | --- |
| [Chaturbate](/docs/record-chaturbate) | Yes | Yes, with audio | One-use stream links are requested again for the viewer. |
| [Stripchat](/docs/record-stripchat) | Yes | Yes | Room URLs with a language prefix such as `/es/user` are accepted. |
| [AmateurTV](/docs/record-amateurtv) | Yes | Yes | Public HLS streams are decrypted by the engine. |
| [CamSoda](/docs/record-camsoda) | Yes | Yes | Recording uses the platform's stream API. |

The exact behaviour depends on the platform. A private, password-protected, geo-blocked or
deleted room cannot be recorded.

## How it works

1. **Watch.** The engine checks your enabled models every `check_interval_seconds`.
2. **Record.** When a model is live, the platform adapter resolves the stream. Standard HLS
   rooms are downloaded in worker threads and each segment is validated and written to the
   temporary folder; AmateurTV HLS capture uses ffmpeg.
3. **Render.** When the stream ends (or the recorder stops), the segments are joined into an MP4
   in the recordings folder.
4. **Organize.** The library scans that folder, creates thumbnails and lets you play, favorite,
   add to playlists, check stats and clean up.

## Two ways to run it

### Desktop app

The app starts the engine as a sidecar, shows the interface, and manages the tray icon,
notifications and updates. This is the normal choice for most people.

[Install the desktop app →](/docs/install)

### Engine only

The engine exposes a local HTTP API and can run without the desktop app. This is useful on a
server, in a container, or while developing.

[Run the engine →](/docs/cli)

## Requirements

For the prebuilt installers, you only need a supported operating system:

- Windows 10 or later
- macOS 11 or later
- A modern Linux distribution with WebKitGTK

For running from source you need Python 3.12 or later, Node 20 or later, stable Rust and
ffmpeg/ffprobe. The Windows build bundles ffmpeg; macOS and Linux use the system ffmpeg.

[Build from source →](/docs/build)

## Where to go next

- [Install StreamRecorder](/docs/install) and run it for the first time.
- [Tour the Ledger workspace](/docs/workspace): sections, themes, search and languages.
- [Add your first model](/docs/quickstart) and start watching.
- [Understand the settings](/docs/settings) before leaving it running for days.
- [Follow the practical guides](/docs/guides/install-streamrecorder): install, first segment,
  viewer, HTTP 403/410 errors, continuity gaps and A/V sync.
- [Fix a problem](/docs/troubleshooting) if a recording or render does not behave as expected.
