<div align="center">

<img src="website/static/img/icon.png" alt="StreamRecorder icon" width="112">

# Never miss the start.

StreamRecorder watches the models you follow on **Chaturbate**, **Stripchat**, **AmateurTV** and **CamSoda** and records them the moment they go live — in full quality, from the first second.<br>
It runs on Windows, macOS and Linux and keeps every session in a library you can play, tag and organize. Free and open source.

[![Latest release](https://img.shields.io/github/v/release/StreamRecorderApp/StreamRecorder?label=release)](https://github.com/StreamRecorderApp/StreamRecorder/releases)
[![Build](https://img.shields.io/github/actions/workflow/status/StreamRecorderApp/StreamRecorder/build.yml?label=build)](https://github.com/StreamRecorderApp/StreamRecorder/actions)
[![Downloads](https://img.shields.io/github/downloads/StreamRecorderApp/StreamRecorder/total?label=downloads)](https://github.com/StreamRecorderApp/StreamRecorder/releases)
[![License: GPL-3.0](https://img.shields.io/github/license/StreamRecorderApp/StreamRecorder)](LICENSE)

### [Download the latest release](https://github.com/StreamRecorderApp/StreamRecorder/releases/latest) · [Documentation](https://streamrecorderapp.github.io/StreamRecorder/) · [Changelog](CHANGELOG.md)

[Windows](https://streamrecorderapp.github.io/StreamRecorder/docs/install#windows) · [macOS](https://streamrecorderapp.github.io/StreamRecorder/docs/install#macos) · [Linux](https://streamrecorderapp.github.io/StreamRecorder/docs/install#linux) · [Docker](https://streamrecorderapp.github.io/StreamRecorder/docs/server)<br>
[Discussions](https://github.com/StreamRecorderApp/StreamRecorder/discussions) · [Issues](https://github.com/StreamRecorderApp/StreamRecorder/issues) · [Verify a download](https://streamrecorderapp.github.io/StreamRecorder/docs/verify)

</div>

https://github.com/user-attachments/assets/a7b242ad-2ad6-422b-beda-665ef067acf2

<sub>A 42-second tour: the Ledger workspace, recording from the first segment, model search by link, the nine-camera viewer and the library.</sub>

StreamRecorder is a desktop app for following many models over weeks without babysitting them. It watches your list, starts recording when a room is live and public, survives stalls and reconnects, and renders each session to a single MP4. Everything else — thumbnails, tags, favorites, playlists, clips and a live viewer — lives in the same app.

## Why not just streamlink + yt-dlp?

`streamlink` and `yt-dlp` are excellent at pulling one URL. StreamRecorder is built for following many models over weeks without babysitting them:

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

## What you get

- **Automatic recording**: watches the models in `models.yaml` and starts recording when they are live and public.
- **Nothing lost to a stall**: saves the stream in segments, so a stall, crash or power cut does not lose everything.
- **One MP4 per session**: merges the fragments and renders to MP4, either remuxing or re-encoding with the GPU when available (NVENC, AMD AMF, Intel Quick Sync, VA-API or VideoToolbox) and CPU fallback (H.264, HEVC or AV1).
- **A Ledger workspace**: Overview, Live, Viewer, Models, Library, Rendering, Activity, Schedule, Stats, System and Settings, with OLED, Dark and Light themes.
- **A library, not a folder**: built-in player, thumbnails, clips, tags, favorites, playlists, unseen view and stats.
- **Live viewer**: watch up to nine streams at once in a grid with saved camera sets, audio routing and quality selection.
- **Search by link**: paste a Chaturbate, Stripchat, AmateurTV or CamSoda room link into a model search to filter that exact model on that platform.
- **Encrypted public streams**: decrypts AmateurTV HLS SAMPLE-AES and EasyStream ClearKey.
- **Runs where you do**: Windows, macOS, Linux, or headless on a server with Docker.
- **Updates itself**: stable or beta channel, from inside the app, with release notes in the selected language.
- **Your language**: interface, logs, notifications, tray menu and update notes in Spanish or English, following the system language.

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

The macOS and Linux builds are not notarized with a paid developer certificate, so the system may
warn the first time. The Windows installer is code-signed through SignPath Foundation, though
SmartScreen may still warn for new releases:

- **Windows**: SmartScreen may show «Windows protected your PC». Choose **More info** → **Run anyway**.
- **macOS**: if it says the app is damaged or cannot be verified, run
  `xattr -dr com.apple.quarantine /Applications/StreamRecorder.app` and open it again.
  On **0.11.1 and older** the engine does not start (`código 255`); update to 0.11.2 or re-sign the
  app with `codesign --force --deep --sign - /Applications/StreamRecorder.app`.

### First run

1. Open **Live** (or **Models**) and press **Add model**.
2. Paste a room URL or type the username and choose the platform.
3. Pick the folders for recordings and temporary files in **Settings**.
4. Press **Start watching**. Recordings appear in the library when they finish rendering.

The full walkthrough is in [Quick start](https://streamrecorderapp.github.io/StreamRecorder/docs/quickstart).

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
update channel; the beta channel offers the latest pre-release instead of the latest stable one. The
manifest (`latest.json`) and the signatures are produced by the build workflow; the private signing
key is stored as the `TAURI_SIGNING_PRIVATE_KEY` secret on GitHub. On Linux only the AppImage updates
itself; `.deb` and `.rpm` packages are reinstalled.

Before publishing a version: bump the number in `app/src-tauri/tauri.conf.json` and
`app/package.json`, and push the `X.Y.Z` tag. The release is created as a draft for review.
Release notes are written in English (see `CHANGELOG.md`).

Branches: `main` is the stable code and `dev` is where changes land first. Every push to either one
builds the installers as workflow artifacts. For a beta, tag `dev` with a hyphenated version (for
example `0.10.0-beta.1`): the release is marked as a pre-release, so the app's updater (which follows
the latest stable release) does not offer it; beta installers are downloaded manually from the
release.

## Repository layout

- `engine.py`, `main.py`, `api.py`, `web_panel.py`, `record_url.py`: headless engine, watch loop,
  JSON API, shared helpers and direct URL recorder.
- `core/`: shared engine modules (config, models, sessions, rendering, library, translations).
- `platforms/`: platform adapters for Chaturbate, Stripchat, AmateurTV and CamSoda.
- `app/`: Tauri + Svelte desktop client.
- `website/`: Docusaurus documentation site.
- `packaging/`: installers, signing helpers and Homebrew, Scoop, winget and AUR manifests.
- `scripts/`: developer utilities such as `scripts/make_icon.py`.
- `tests/`: pytest suite.

## Community

- **Questions and ideas:** [GitHub Discussions](https://github.com/StreamRecorderApp/StreamRecorder/discussions)
- **Bugs and feature requests:** [Issues](https://github.com/StreamRecorderApp/StreamRecorder/issues)
- **Documentation:** [streamrecorderapp.github.io/StreamRecorder](https://streamrecorderapp.github.io/StreamRecorder/)

## Credits

- [ffmpeg](https://ffmpeg.org/) and ffprobe for capture and rendering.
- [Tauri](https://tauri.app/) and [Svelte](https://svelte.dev/) for the desktop app.

## License

GPL-3.0. See `LICENSE`.
