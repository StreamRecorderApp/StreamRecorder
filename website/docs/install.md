---
title: Install guide
sidebar_label: Install
sidebar_position: 2
description: Download and install StreamRecorder on Windows, macOS or Linux, including first launch, package managers and data folders.
keywords:
  - install StreamRecorder
  - StreamRecorder download
  - StreamRecorder Windows
  - StreamRecorder macOS
  - StreamRecorder Linux
---

# Install StreamRecorder

For a step-by-step walkthrough that ends with the first recording, see
[How to install StreamRecorder on Windows, macOS and Linux](/docs/guides/install-streamrecorder).

## Prebuilt installers

Download the latest release from
[GitHub Releases](https://github.com/StreamRecorderApp/StreamRecorder/releases/latest).

| System | File | Notes |
| --- | --- | --- |
| Windows | `.exe` installer | Includes ffmpeg and ffprobe. |
| macOS | `.zip` (`.dmg` when available) | Apple Silicon build, made on a Mac; unzip and drag to Applications. Uses the system ffmpeg. |
| Linux | `.deb`, `.rpm`, `.AppImage` or AUR | Uses the system ffmpeg. The AppImage can update itself. |
| Server | Docker (`Dockerfile` + `docker-compose.yml`) | Headless engine with the full panel in the browser. See [Run on a server (Docker)](/docs/server). |

The macOS and Linux builds are not notarized with a paid developer certificate, so the operating
system may warn the first time. The Windows installer is code-signed with the free open-source
code signing provided by [SignPath Foundation](https://signpath.org/).

When a release includes `SHA256SUMS` and its OpenPGP signature, see
[Verify downloads](/docs/verify) to check a file before running it.

### Windows

SmartScreen may show **“Windows protected your PC”**. Choose **More info → Run anyway**.

### macOS

If macOS says the app is damaged or cannot be verified, remove the quarantine flag:

```bash
xattr -dr com.apple.quarantine /Applications/StreamRecorder.app
```

Then open the app normally.

### Linux

Install ffmpeg first if it is not already present:

```bash
# Debian / Ubuntu
sudo apt install ffmpeg

# Fedora
sudo dnf install ffmpeg

# Arch
sudo pacman -S ffmpeg
```

For the AppImage, make it executable:

```bash
chmod +x StreamRecorder_*.AppImage
./StreamRecorder_*.AppImage
```

If the app does not start, install the WebKitGTK runtime for your distribution. On Debian and
Ubuntu the package is usually `libwebkit2gtk-4.1-0`.

On Arch Linux every release includes a ready-made package:

```bash
sudo pacman -U streamrecorder-bin-<version>-1-x86_64.pkg.tar.zst
```

Pacman pulls the dependencies (`ffmpeg`, `gtk3`, `webkit2gtk-4.1`, `libayatana-appindicator`).

The AUR package (`streamrecorder-bin`) is prepared in `packaging/aur/` but not published yet:
AUR account registration is temporarily closed. Once it reopens, `yay -S streamrecorder-bin`
will work. The name carries the `-bin` suffix because the plain `streamrecorder` name on the AUR
belongs to an unrelated project.

### Package managers

Manifests for the common package managers live in the repository under `packaging/`, built from
each release's files and hashes:

| Manager | Manifest | Install from a clone |
| --- | --- | --- |
| winget (Windows) | `packaging/winget/` | `winget install --manifest packaging/winget/manifests/s/StreamRecorderApp/StreamRecorder/0.14.4` |
| Scoop (Windows) | `packaging/scoop/streamrecorder.json` | `scoop install packaging/scoop/streamrecorder.json` |
| Homebrew (macOS) | `packaging/homebrew/Casks/streamrecorder.rb` | `brew install --cask packaging/homebrew/Casks/streamrecorder.rb` |

They are not in the official winget, Scoop or Homebrew repositories yet; once they are accepted,
`winget install StreamRecorderApp.StreamRecorder`, `scoop install streamrecorder` and
`brew install --cask streamrecorder` will work without a clone. A Flatpak is not provided: the
Linux AppImage already runs without installing anything and the app needs ffmpeg from the system.

## First launch

When the app opens for the first time it creates its data folder and a default `config.yaml`.
The engine starts in the background and the **Overview** section is shown.

1. Open **Settings → Paths** and confirm the recordings and temporary folders.
2. Add a model in **Live → Add model** (or **Models**).
3. Start watching with the **Watching stopped** pill in the top bar.

See [Quick start](/docs/quickstart) for the full first-run flow.

## Data folders

The app keeps configuration and models separate from the program files, so updating or
uninstalling the app does not delete your setup.

| System | Data folder |
| --- | --- |
| Windows | `%APPDATA%\StreamRecorder` |
| macOS | `~/Library/Application Support/StreamRecorder` |
| Linux | `~/.local/share/StreamRecorder` |

The data folder contains:

- `config.yaml` — paths and settings.
- `models.yaml` — the models you follow.
- `app_state.json` — watching state, focus mode and similar runtime state.
- `urls.txt.bak` — a backup created when an old `urls.txt` is migrated.

### Default media folders

| System | Temporary | Recordings |
| --- | --- | --- |
| Windows | `%LOCALAPPDATA%\StreamRecorder\temp` | `%USERPROFILE%\Videos\StreamRecorder` |
| macOS | `~/Library/Caches/StreamRecorder/temp` | `~/Movies/StreamRecorder` |
| Linux | `~/.cache/StreamRecorder/temp` | `~/Videos/StreamRecorder` |

You can change both in **Settings → Paths**. New paths apply to the next recordings and renders.

## Portable mode

If a `config.yaml` exists next to the executable, the app uses that folder as its data folder.
This is useful for a portable install on a USB drive.

You can also force a data folder with an environment variable:

```powershell
$env:STREAMRECORDER_DATA = "D:\StreamRecorderData"
```

```bash
export STREAMRECORDER_DATA="$HOME/streamrecorder-data"
```

## ffmpeg

The Windows installer carries `ffmpeg.exe` and `ffprobe.exe` in its resources folder. The app
passes that folder to the engine, so a separate ffmpeg install is not required.

On macOS and Linux, install ffmpeg with your package manager or Homebrew. If you keep it in a
custom location, set the full path in **Settings → Paths → ffmpeg path**. Leave the field empty
to use the bundled ffmpeg (Windows) or the `ffmpeg` found in `PATH`.

Verify the engine can see it in **System**. If ffmpeg is missing, recordings do not start and
the log shows the ffmpeg error.

## Uninstall

- **Windows:** uninstall from Settings → Apps. The data folder in `%APPDATA%` remains.
- **macOS:** move the app to the Trash. The data folder in Application Support remains.
- **Linux:** remove the package or the AppImage. The data folder in `~/.local/share` remains.

To remove everything, delete the data folder and your recordings folder as well.
