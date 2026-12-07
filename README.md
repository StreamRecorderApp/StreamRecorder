# StreamRecorder

[![Latest release](https://img.shields.io/github/v/release/StreamRecorderApp/StreamRecorder?label=release)](https://github.com/StreamRecorderApp/StreamRecorder/releases)
[![Build](https://img.shields.io/github/actions/workflow/status/StreamRecorderApp/StreamRecorder/build.yml?branch=main&label=build)](https://github.com/StreamRecorderApp/StreamRecorder/actions)
[![Downloads](https://img.shields.io/github/downloads/StreamRecorderApp/StreamRecorder/total?label=downloads)](https://github.com/StreamRecorderApp/StreamRecorder/releases)
[![License: GPL-3.0](https://img.shields.io/github/license/StreamRecorderApp/StreamRecorder)](LICENSE)
[![Docs](https://img.shields.io/badge/docs-streamrecorderapp.github.io%2FStreamRecorder-7b9bff)](https://streamrecorderapp.github.io/StreamRecorder/)
![Windows](https://img.shields.io/badge/Windows-0078D6?logo=windows&logoColor=white)
![macOS](https://img.shields.io/badge/macOS-000000?logo=apple&logoColor=white)
![Linux](https://img.shields.io/badge/Linux-FCC624?logo=linux&logoColor=black)

Live stream recorder for Chaturbate, Stripchat, AmateurTV and CamSoda, with a Python engine and a
desktop app (Tauri + Svelte) for Windows, macOS and Linux.

https://github.com/user-attachments/assets/0486aa81-b9b9-45ba-934d-5c8421a095df

<sub>A 53-second tour: watching, recording, rendering, the live viewer, the library and updates.</sub>

## What it does

- Watches the models in `models.yaml` and records when they are live and public.
- Merges the fragments and renders to MP4, either remuxing or re-encoding with NVENC (H.264, HEVC or AV1).
- Library with a built-in player, thumbnails, clips, favorites and playlists.
- Live viewer with up to 4 streams at once.
- Decrypts streams with a public key (AmateurTV HLS SAMPLE-AES and EasyStream ClearKey).
- Updates itself from inside the app when a new version is published.
- Interface in Spanish or English (defaults to the system language).

## Requirements

- Python 3.12 or later and `ffmpeg`/`ffprobe` in PATH (or configured in `config.yaml`).
- To build the app: Node 20 or later and stable Rust.

## Quick start

```bash
pip install -r requirements.txt
cp config.example.yaml config.yaml     # adjust the paths to your machine
cp models.example.yaml models.yaml     # model list (also editable from the app)
python engine.py --data-dir . --port 8085
```

`models.yaml` is the only place where models and their settings live (paused, notifications,
priority, tags and notes). If you come from an older version with `urls.txt`, it is migrated
automatically the first time and the original is kept as `urls.txt.bak`.

For the desktop interface:

```bash
cd app
npm install
npm run tauri dev
```

## Install (prebuilt)

Download the installer from the GitHub releases page: the `.exe` on Windows, the `.dmg` on macOS
and the `.deb`, `.rpm` or `.AppImage` on Linux.

The builds are not signed with a paid developer certificate, so the system warns the first time:

- **macOS**: if it says the app is damaged or cannot be verified, open Terminal and run
  `xattr -dr com.apple.quarantine /Applications/StreamRecorder.app`, then open it.
- **Windows**: SmartScreen may ask; choose «More info» → «Run anyway».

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

## License

GPL-3.0. See `LICENSE`.
