---
title: Build from source
sidebar_position: 14
description: Build the engine, the desktop app and this documentation site.
---

# Build from source

## Requirements

| Tool | Version | Used for |
| --- | --- | --- |
| Python | 3.12+ | Engine and PyInstaller sidecar. |
| Node.js | 20+ | Svelte app and docs site. |
| Rust | Stable | Tauri desktop app. |
| ffmpeg / ffprobe | Recent | Recording, rendering and thumbnails. |

Platform build dependencies for Tauri are the usual ones:

- **Windows:** WebView2 (installed on current Windows) and the C++ build tools.
- **macOS:** Xcode Command Line Tools.
- **Linux:** `libwebkit2gtk-4.1-dev`, `libappindicator3-dev`, `librsvg2-dev`, `patchelf` and the
  usual build tools.

## Clone

```bash
git clone https://github.com/StreamRecorderApp/StreamRecorder.git
cd StreamRecorder
```

## Run the engine

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp config.example.yaml config.yaml
cp models.example.yaml models.yaml  # optional legacy import on first start
python engine.py --data-dir . --port 8085
```

`config.yaml` and `models.db` are ignored by git, so your local setup stays out of the
repository.

## Run the desktop app

In another terminal:

```bash
cd app
npm install
npm run tauri dev
```

## macOS installer from a Mac

GitHub Actions builds Windows and Linux only: the macOS installer is built on an Apple Silicon
Mac. From the repository root:

```bash
git checkout 0.14.4           # the version you are publishing
bash packaging/macos/build.sh
```

The script checks the tools (Xcode Command Line Tools, Node, Rust, Python), builds the engine
with PyInstaller, places it next to the app and runs `npm run tauri build`. Everything is copied
to `dist-macos/`: the `.app`, a `.zip` and, if `TAURI_SIGNING_PRIVATE_KEY` is exported, the
updater `.app.tar.gz` with its `.sig`. Then attach it to the draft release:

```bash
gh release upload 0.14.4 dist-macos/* --repo StreamRecorderApp/StreamRecorder
```

The app starts the engine sidecar. For development you can run the Python engine instead:

```powershell
$env:STREAMRECORDER_ENGINE_PY = "C:\path\to\StreamRecorder\engine.py"
$env:STREAMRECORDER_DATA = "C:\path\to\StreamRecorder"
$env:STREAMRECORDER_PORT = "8085"
npm run tauri dev
```

```bash
export STREAMRECORDER_ENGINE_PY="$PWD/../engine.py"
export STREAMRECORDER_DATA="$PWD/.."
export STREAMRECORDER_PORT=8085
npm run tauri dev
```

## Build the engine sidecar

The desktop app expects a binary named `StreamRecorderEngine` in
`app/src-tauri/binaries/`, with the target triple appended:

```bash
pip install pyinstaller
pyinstaller --noconfirm --distpath dist StreamRecorderEngine.spec
mkdir -p app/src-tauri/binaries
cp "dist/StreamRecorderEngine" "app/src-tauri/binaries/StreamRecorderEngine-$(rustc -vV | sed -n 's/^host: //p')"
```

On Windows the binary is `StreamRecorderEngine.exe`. The GitHub workflow does this for each
platform.

## Build the desktop installers

```bash
cd app
npm run tauri build
```

The output is in `app/src-tauri/target/release/bundle/`:

- Windows: `.exe` (NSIS) and `.msi` depending on the configuration;
- macOS: `.app` and `.dmg`;
- Linux: `.deb`, `.rpm` and `.AppImage`.

The Windows build copies `ffmpeg.exe` and `ffprobe.exe` into
`app/src-tauri/resources/ffmpeg/`. The app sets `SR_FFMPEG_DIR` so the engine uses them. On macOS
and Linux the system ffmpeg is used.

## Build this documentation site

```bash
cd website
npm ci
npm run build
npm run serve
```

The static site is written to `website/build/`. The `Docs` GitHub Actions workflow builds and
deploys it to GitHub Pages on every push to `main`.

To preview with hot reload:

```bash
npm run start
```

## Versioning

Keep the version in sync before a release:

- `app/package.json`
- `app/package-lock.json` (two places)
- `app/src-tauri/tauri.conf.json`

Tag the commit with the same version. A hyphenated tag is a pre-release:

```bash
git tag 0.10.0-beta.1
git push origin 0.10.0-beta.1
```

A plain tag is a stable release:

```bash
git tag 0.10.0
git push origin 0.10.0
```

The build workflow creates a draft release with the installers and the update manifest.

## Branches

- `main` is stable.
- `dev` is where changes land first.
- Every push to either branch builds the installers as workflow artifacts.
- Docs are deployed from `main`.

## Checks

Install the test dependencies and run the suite:

```bash
pip install -r requirements-dev.txt
python -m pytest
```

The `Checks` workflow runs the tests on Python 3.12 and `svelte-check` for the app on every push
to `main` or `dev` and on pull requests.

Other useful checks:

```bash
python -m compileall -q main.py engine.py web_panel.py api.py record_url.py core platforms scripts tests
cd app && npm run check
cd website && npm run build
```

Run the engine and exercise a recording before opening a pull request that changes the recording
or rendering path.
