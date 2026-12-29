---
title: How to install StreamRecorder on Windows, macOS and Linux
sidebar_position: 1
slug: /guides/install-streamrecorder
description: Step-by-step install guide for StreamRecorder on Windows, macOS and Linux, from download to first recording and first-launch warnings.
keywords:
  - install StreamRecorder
  - StreamRecorder Windows
  - StreamRecorder macOS
  - StreamRecorder Linux
  - StreamRecorder download
  - live stream recorder install
---

# How to install StreamRecorder on Windows, macOS and Linux

StreamRecorder is a free, open-source desktop app that records public live streams from
Chaturbate, Stripchat, AmateurTV and CamSoda into local MP4 files. Everything runs on your
computer: there is no account, no cloud service and no telemetry in the app (the documentation
site uses cookieless GoatCounter analytics). This guide walks through the install on each system
and ends with the first recording.

If you prefer the complete reference (package managers, portable mode, data folders and
uninstall), see the [Install guide](/docs/install).

## Before you start

- A 64-bit Windows, macOS (Apple Silicon) or Linux system.
- Free space for recordings and, ideally, a second fast disk for the temporary fragments.
- `ffmpeg` and `ffprobe`. The Windows installer bundles them. On macOS and Linux, install them
  with your package manager or point **Settings → Paths → ffmpeg path** at an existing binary.
- Only public streams can be recorded. Private, password-protected and geo-blocked rooms are
  intentionally not supported.

## Download the installer

Open [GitHub Releases](https://github.com/StreamRecorderApp/StreamRecorder/releases/latest) and
pick the file for your system from the latest release:

| System | File | Notes |
| --- | --- | --- |
| Windows | `StreamRecorder_<version>_x64-setup.exe` | Includes ffmpeg and ffprobe. |
| macOS | `StreamRecorder-<version>-macos-arm64.zip` | Apple Silicon build; uses the system ffmpeg. |
| Linux | `.deb`, `.rpm`, `.AppImage` or Arch package | Uses the system ffmpeg. The AppImage updates itself. |

If the release publishes `SHA256SUMS` and its signature, check the file before running it. See
[Verify downloads](/docs/verify) for the commands.

## Windows

1. Run the `.exe` installer and follow the wizard. If SmartScreen shows *"Windows protected your
   PC"*, choose **More info → Run anyway**. The installer is code-signed by SignPath Foundation.
2. Launch StreamRecorder from the Start menu. The engine starts in the background and the
   **Overview** section opens.
3. You do not need to install ffmpeg separately: the Windows build ships its own copy.

More details and alternatives: [Install guide → Windows](/docs/install#windows).

## macOS

1. Download `StreamRecorder-<version>-macos-arm64.zip`, unzip it and drag
   `StreamRecorder.app` to **Applications**.
2. The macOS build is not notarized with a paid developer certificate. If macOS says the app is
   damaged or cannot be verified, remove the quarantine flag once in Terminal:

   ```bash
   xattr -dr com.apple.quarantine /Applications/StreamRecorder.app
   ```

3. Install ffmpeg if you do not have it:

   ```bash
   brew install ffmpeg
   ```

4. Open the app normally. If you use the system ffmpeg in a custom location, set it in
   **Settings → Paths → ffmpeg path**.

More details: [Install guide → macOS](/docs/install#macos).

## Linux

1. Install ffmpeg first if it is not already present:

   ```bash
   # Debian / Ubuntu
   sudo apt install ffmpeg

   # Fedora
   sudo dnf install ffmpeg

   # Arch
   sudo pacman -S ffmpeg
   ```

2. Install the package for your distribution:
   - Debian / Ubuntu: `sudo apt install ./StreamRecorder_<version>_amd64.deb`
   - Fedora: `sudo dnf install ./StreamRecorder-<version>-1.x86_64.rpm`
   - Arch: `sudo pacman -U streamrecorder-bin-<version>-1-x86_64.pkg.tar.zst`
   - Any distribution: make the AppImage executable and run it:

     ```bash
     chmod +x StreamRecorder_*.AppImage
     ./StreamRecorder_*.AppImage
     ```

3. If the app does not start, install the WebKitGTK runtime (on Debian/Ubuntu, usually
   `libwebkit2gtk-4.1-0`).

More details: [Install guide → Linux](/docs/install#linux).

## First launch and first recording

1. Open **Settings → Paths** and check the recordings folder and the temporary folder. Put the
   temporary folder on a fast disk (SSD/NVMe) and the recordings folder on a disk with enough
   free space.
2. Open **Live** (or **Models**) and press **Add model**. Paste the room URL, for example
   `https://chaturbate.com/example_model/`, or type the username and choose the platform.
3. Press **Watching stopped** in the top bar so it changes to **Watching**. The engine starts
   checking your models. When one is live and public, the row changes to **Recording**.
4. When the stream ends, the session is rendered to an MP4 with **Merge without re-encoding** by
   default. It appears in **Rendering → Finished** and in **Library**.

Follow the [Quick start](/docs/quickstart) for choices such as priority, focus mode and
notifications.

## Update and uninstall

- Updates are checked from **Settings → General**. On Linux, only the AppImage updates itself;
  `.deb` and `.rpm` packages are reinstalled from the new release.
- The app keeps configuration, models and state in its data folder (`%APPDATA%\StreamRecorder`
  on Windows, `~/Library/Application Support/StreamRecorder` on macOS,
  `~/.local/share/StreamRecorder` on Linux), so updating or uninstalling does not delete your
  setup or recordings.

## Common install problems

- **The app does not open:** check the port, GPU/WebKitGTK runtime or Event Viewer notes in
  [Troubleshooting](/docs/troubleshooting#the-app-does-not-open).
- **ffmpeg is not found:** install it or set its path in Settings. See
  [Troubleshooting](/docs/troubleshooting#ffmpeg-is-not-found).
- **Nothing is recorded:** check that watching is on, the model is enabled/public and the
  recording limit or disk guard is not blocking it. See
  [Why a recording does not start](/docs/guides/record-from-first-segment#troubleshooting).
- **HTTP errors in the log:** see
  [HTTP 403 and 410 errors](/docs/guides/http-403-410).

## Related

- [Install guide](/docs/install)
- [Quick start](/docs/quickstart)
- [Verify downloads](/docs/verify)
- [Updates](/docs/updates)
