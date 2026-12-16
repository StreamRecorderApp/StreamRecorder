# StreamRecorder

<img src="website/static/img/showreel-poster.jpg" alt="StreamRecorder recording a live stream in the desktop app" width="880">

**Record the live streams you follow: from the first second, in full quality.**

[![Latest release](https://img.shields.io/github/v/release/StreamRecorderApp/StreamRecorder?label=release)](https://github.com/StreamRecorderApp/StreamRecorder/releases)
[![Build](https://img.shields.io/github/actions/workflow/status/StreamRecorderApp/StreamRecorder/build.yml?branch=main&label=build)](https://github.com/StreamRecorderApp/StreamRecorder/actions)
[![Downloads](https://img.shields.io/github/downloads/StreamRecorderApp/StreamRecorder/total?label=downloads)](https://github.com/StreamRecorderApp/StreamRecorder/releases)
[![License: GPL-3.0](https://img.shields.io/github/license/StreamRecorderApp/StreamRecorder)](LICENSE)
[![Docs](https://img.shields.io/badge/docs-streamrecorderapp.github.io%2FStreamRecorder-7b9bff)](https://streamrecorderapp.github.io/StreamRecorder/)
![Windows](https://img.shields.io/badge/Windows-0078D6?logo=windows&logoColor=white)
![macOS](https://img.shields.io/badge/macOS-000000?logo=apple&logoColor=white)
![Linux](https://img.shields.io/badge/Linux-FCC624?logo=linux&logoColor=black)

StreamRecorder watches the models you choose on **Chaturbate**, **Stripchat**, **AmateurTV** and
**CamSoda**, records them when they are live and public, and keeps everything in a library you can
play, tag and organize. It runs on Windows, macOS and Linux.

https://github.com/user-attachments/assets/0486aa81-b9b9-45ba-934d-5c8421a095df

<sub>A 53-second tour: watching, recording, rendering, the live viewer, the library and updates.</sub>

**[Install](#install)** · **[Documentation](https://streamrecorderapp.github.io/StreamRecorder/)** · **[Changelog](CHANGELOG.md)**

## Why not just streamlink + yt-dlp?

`streamlink` and `yt-dlp` are excellent at pulling one URL. StreamRecorder is built for following
many models over weeks without babysitting them:

| | streamlink / yt-dlp | StreamRecorder |
| --- | --- | --- |
| Starting a recording | You run a command | It watches your list and records on its own |
| Several models | One process per model, scripted | Built in, with priorities and per-model pause |
| Several sites | One extractor per site | Four platforms in the same app |
| A stream that stalls | You restart it | It reconnects and keeps the same session |
| What you get | One file per run | Fragments merged into a single MP4 per session |
| Afterwards | A folder of files | Library with player, thumbnails, tags, favorites and playlists |
| New versions | You update it | The app updates itself |

It is a desktop app, so there is nothing to script to get started.

## What it does

- Watches the models in `models.yaml` and records when they are live and public.
- Saves the stream in segments, so a stall, crash or power cut does not lose everything.
- Merges the fragments and renders to MP4, either remuxing or re-encoding with NVENC (H.264, HEVC or AV1).
- Library with a built-in player, thumbnails, clips, tags, favorites and playlists.
- Live viewer with up to 4 streams at once.
- Decrypts streams with a public key (AmateurTV HLS SAMPLE-AES and EasyStream ClearKey).
- Updates itself from inside the app when a new version is published.
- Interface in Spanish or English (defaults to the system language).

## Supported platforms

| Platform | Recording | Live viewer | Notes |
| --- | --- | --- | --- |
| [Chaturbate](https://streamrecorderapp.github.io/StreamRecorder/docs/record-chaturbate) | Yes | Yes, with audio | Stream links are one-use and requested again for the viewer. |
| [Stripchat](https://streamrecorderapp.github.io/StreamRecorder/docs/record-stripchat) | Yes | Yes | Room URLs with a language prefix such as `/es/user` are accepted. |
| [AmateurTV](https://streamrecorderapp.github.io/StreamRecorder/docs/record-amateurtv) | Yes | Yes | Public HLS streams are decrypted by the engine. |
| [CamSoda](https://streamrecorderapp.github.io/StreamRecorder/docs/record-camsoda) | Yes | Yes | Recording uses the platform's stream API. |

A private, password-protected, geo-blocked or deleted room cannot be recorded.

## Install

Download the latest release from
[GitHub Releases](https://github.com/StreamRecorderApp/StreamRecorder/releases/latest).

| System | File | Notes |
| --- | --- | --- |
| Windows | `.exe` installer | Includes ffmpeg and ffprobe. |
| macOS | `.zip` (`.dmg` when available) | Apple Silicon build; uses the system ffmpeg. |
| Linux | `.deb`, `.rpm`, `.AppImage` or the Arch `.pkg.tar.zst` | Uses the system ffmpeg. The AppImage can update itself. |
| Server | Docker (`Dockerfile`, `docker-compose.yml`) | Headless engine; the full panel opens in the browser. |

The builds are not signed with a paid developer certificate, so the system warns the first time:

- **Windows**: SmartScreen may show «Windows protected your PC». Choose **More info** → **Run anyway**.
- **macOS**: if it says the app is damaged or cannot be verified, run
  `xattr -dr com.apple.quarantine /Applications/StreamRecorder.app` and open it again.
  On **0.11.1 and older** the engine does not start (`código 255`); update to 0.11.2 or re-sign the
  app with `codesign --force --deep --sign - /Applications/StreamRecorder.app`.

## Run from source

Requirements: Python 3.12 or later and `ffmpeg`/`ffprobe` in PATH (or configured in `config.yaml`).

```bash
pip install -r requirements.txt
cp config.example.yaml config.yaml     # adjust the paths to your machine
cp models.example.yaml models.yaml     # model list (also editable from the app)
python engine.py --data-dir . --port 8085
```

`models.yaml` is the only place where models and their settings live (paused, notifications,
priority, tags and notes). If you come from an older version with `urls.txt`, it is migrated
automatically the first time and the original is kept as `urls.txt.bak`.

For the desktop interface you also need Node 20 or later and stable Rust:

```bash
cd app
npm install
npm run tauri dev
```

## Run on a server (Docker)

The engine serves the whole interface as a web page, so it can run headless on a server:

```bash
docker compose up -d --build
```

Open `http://<server-ip>:8085` and log in with the engine token
(`docker compose exec streamrecorder cat /data/.engine_token`). See
[Run on a server (Docker)](website/docs/server.md) for volumes, security and hardware acceleration.

## Build

The installers (`.exe`, `.app`/`.dmg`, `.deb`/`.rpm`/`.AppImage`) are produced by
`.github/workflows/build.yml` on GitHub Actions for all three platforms, or locally:

```bash
cd app && npm run tauri build
```

The engine is packaged first with PyInstaller (`StreamRecorderEngine.spec`) and the app uses it as a
sidecar. On Windows, `resources/ffmpeg` carries ffmpeg and ffprobe; on macOS and Linux the system
ffmpeg is used.

## Updates

The app checks the latest published release and shows in «System» whether a new version exists,
with a button to download and install it. The engine serves the manifest
(`/api/updates/latest.json`) and, in Settings → General, you can choose the **Stable** or **Beta**
update channel; the beta channel offers the latest pre-release instead of the latest stable one. The manifest (`latest.json`) and the signatures are
produced by the build workflow; the private signing key is stored as the
`TAURI_SIGNING_PRIVATE_KEY` secret on GitHub. On Linux only the AppImage updates itself; `.deb`
and `.rpm` packages are reinstalled.

Before publishing a version: bump the number in `app/src-tauri/tauri.conf.json` and
`app/package.json`, and push the `X.Y.Z` tag. The release is created as a draft for review.
Release notes are written in English (see `CHANGELOG.md`).

Branches: `main` is the stable code and `dev` is where changes land first. Every push to either
one builds the installers as workflow artifacts. For a beta, tag `dev` with a hyphenated version
(for example `0.10.0-beta.1`): the release is marked as a pre-release, so the app's updater
(which follows the latest stable release) does not offer it; beta installers are downloaded
manually from the release.

## Community

- **Questions and ideas:** [GitHub Discussions](https://github.com/StreamRecorderApp/StreamRecorder/discussions)
- **Bugs and feature requests:** [Issues](https://github.com/StreamRecorderApp/StreamRecorder/issues)
- **Documentation:** [streamrecorderapp.github.io/StreamRecorder](https://streamrecorderapp.github.io/StreamRecorder/)

## License

GPL-3.0. See `LICENSE`.
