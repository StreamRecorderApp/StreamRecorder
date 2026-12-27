---
title: Troubleshooting
sidebar_position: 13
description: Fix common install, recording, rendering, viewer and update problems.
---

# Troubleshooting

Start with **Activity** (latest events and finished renders) or **System → Log**. Most problems
leave a line there with the platform, the file or the ffmpeg error.

Practical guides: [install step by step](/docs/guides/install-streamrecorder),
[record from the first segment](/docs/guides/record-from-first-segment),
[live viewer](/docs/guides/live-viewer), [HTTP 403 and 410 errors](/docs/guides/http-403-410),
[continuity gaps](/docs/guides/continuity-gaps) and
[audio/video sync](/docs/guides/audio-video-desync).

## The app does not open

### Windows

- If SmartScreen blocks it, choose **More info → Run anyway**.
- If the app says the port is busy, another StreamRecorder or another program is using port
  `8085`. Close the old instance or set `STREAMRECORDER_PORT` to a free port.
- Check Windows Event Viewer if the process exits immediately.

### macOS

If macOS says the app is damaged or cannot be verified:

```bash
xattr -dr com.apple.quarantine /Applications/StreamRecorder.app
```

Then open it again. If it still fails, check that the version matches your macOS version.

#### The engine does not start (code 255) — 0.11.1 and older

The window opens but the warning says the engine stopped with `código 255`, and the update check
fails too (the app asks the engine for the list of versions). Those versions were signed with the
hardened runtime, which stops the engine from loading its own Python libraries.

Update to **0.11.2 or newer**, or re-sign the installed app:

```bash
codesign --force --deep --sign - /Applications/StreamRecorder.app
open /Applications/StreamRecorder.app
```

Because the update check needs the engine in those versions, the new version has to be downloaded
by hand from the releases page.

### Linux

- Install the WebKitGTK runtime (`libwebkit2gtk-4.1-0` on Debian/Ubuntu).
- Run the AppImage from a terminal to see the error:

```bash
chmod +x StreamRecorder_*.AppImage
./StreamRecorder_*.AppImage
```

- If the app needs a newer glibc, use the package for your distribution or build from source.

## ffmpeg is not found

Symptoms: recordings never start, renders fail immediately, or the log says `ffmpeg` is missing.

1. Check that ffmpeg runs:

```bash
ffmpeg -version
ffprobe -version
```

2. Install it if needed:

```bash
# macOS
brew install ffmpeg

# Debian / Ubuntu
sudo apt install ffmpeg

# Fedora
sudo dnf install ffmpeg
```

3. Or set the full path in **Settings → Paths → ffmpeg path**.
4. On Windows, the installer bundles ffmpeg. If you moved the app manually, reinstall it or point
   the setting at a valid `ffmpeg.exe`.

## Nothing is recorded

Check these in order:

1. **Watching is on.** The top-bar pill should say **Watching**, not **Watching stopped**.
2. **The model is enabled.** A paused model is not checked.
3. **The model is live and public.** Private, password-protected and geo-blocked rooms cannot be
   recorded.
4. **Focus mode.** If focus mode is active, only the selected models are watched.
5. **Recording limit.** If the maximum is reached, the model may be **Waiting**. Raise the limit
   or give the model a higher priority.
6. **Disk space.** The free-space guard pauses new recordings below `min_free_gb`.
7. **Platform error.** A 429, timeout or HTTP error is logged. Wait and let the next cycle retry.

### Chaturbate returns 429

Chaturbate rate-limits requests. Increase **Check channels every** to 60 seconds or more, and
avoid running two instances with the same model list.

### The model shows “Cannot record”

The platform reports that the stream is not recordable: private show, password, region block,
deleted room or a format the adapter does not support. The reason is shown in the model state and
the log.

## Recording stops by itself

- **Stall watchdog.** If no segments arrive for `stall_seconds`, the recording is closed and
  reopened. This is normal on unstable streams.
- **Preemption.** A higher-priority model took the slot. The recording was closed and queued for
  rendering.
- **Disk guard.** Free space dropped below `min_free_gb`.
- **Network or platform change.** The stream ended or the platform rotated the URL.

The log says which one happened.

### Frozen frames or missing fragments

An unstable connection or a CDN that rotates tokens can leave gaps in a recording. The log tells
you exactly what happened and to which session:

- `continuity gap on video: missing segment N`: a segment could not be downloaded before it left
  the playlist window. The line includes the approximate duration and the last error.
- `video segment N recovered after N attempt(s)`: the segment failed at first and arrived on a
  retry.
- `fixed N stream time restart(s)`: the platform restarted the timeline and the final merge shifted
  it back into place.
- `closed N time gap(s) ... to prevent the video from freezing`: missing fragments left a matching
  gap in every track, so the merge closed it without desynchronising audio and video.
- `N s time gap ... left open`: the gap only affected some tracks (or audio is recorded
  separately), so it was left untouched and may show as a pause in the final video.

If the log shows several missing segments for one model, the problem is usually that the platform
or its CDN is dropping fragments; try a lower recording quality or check the connection. A single
gap usually only causes a short jump and the rest of the recording is intact. See
[Continuity gaps](/docs/guides/continuity-gaps) and [Audio and video out of sync](/docs/guides/audio-video-desync).

## A render fails

1. Read the error in **Rendering → Finished** or the log.
2. Check free space on the output disk.
3. Confirm ffmpeg can read the temporary session.
4. Press **Look for temporary files** to retry.
5. If copy mode fails, try re-encoding with a supported codec.

### GPU encoding is not available

StreamRecorder detects and tries NVENC (NVIDIA), AMF (AMD), Quick Sync (Intel), VA-API (Linux)
and VideoToolbox (macOS), and falls back to the next GPU encoder or the CPU. The log shows which
one was used and why a candidate failed.

- Check the encoder list:

```powershell
ffmpeg -hide_banner -encoders | Select-String "nvenc|amf|qsv|vaapi"
```

```bash
ffmpeg -hide_banner -encoders | grep -E "nvenc|amf|qsv|vaapi"
```

- On Windows, update the GPU driver (NVIDIA, AMD or Intel). Laptop GPUs may disable hardware
  encoding on battery or when the discrete GPU is not in use.
- On Linux with VA-API, check that `/dev/dri/renderD*` exists and the user can access it.
- If no GPU encoder is usable, **Merge without re-encoding** does not need a GPU at all; when
  re-encoding, the CPU fallback still produces the chosen codec, but it is much slower.

### The output file is empty or tiny

- The session had no real segments. The engine deletes empty sessions.
- The recording was stopped before the first segment arrived.
- The output disk ran out of space.
- The render was interrupted; use **Look for temporary files**.

## The live viewer does not work

### Black tile

- Confirm the model is live on the platform.
- Close and reopen the tile; the token may have expired.
- Check **Activity** or **System → Log** for a `Live viewer` line naming the model, session,
  playlist or segment and the HTTP 403, 404 or timeout reason.
- Make sure the engine is running.

### No audio

- Check the volume and mute button.
- Only the selected tile plays audio; select the tile first.
- Chaturbate audio is supported. Some streams have no audio track.
- On Linux, install the WebKitGTK media backend.

### “Too many streams”

The viewer supports nine tiles at once. Close one before opening another.

## The library is empty

1. Check **Settings → Paths → Recordings folder**.
2. Confirm there are `.mp4` files there.
3. Press **Refresh** in the Library.
4. Check permissions on the folder.
5. If you moved the folder, update the path and refresh.

The Library reads the folder; it does not import files from other locations automatically.

## Favorites or playlists disappeared

They are stored in `favorites.json` and `playlists.json` in the data folder. If the data folder
changed (portable mode, `STREAMRECORDER_DATA`, reinstall), the app is looking at a different set
of files. Copy the JSON files to the new data folder.

## Stats take a long time

The first Stats calculation measures every video with ffprobe. On a large library or a slow disk
this can take minutes. Later runs use the duration cache. Press **Refresh** only when files
changed outside the app.

## The update does not install

- Close the app and the tray icon, then run the installer manually.
- On Windows, check antivirus quarantine.
- On Linux, `.deb` and `.rpm` are reinstalled manually; only the AppImage updates itself.
- If the signature is invalid, download the file again from the official release page.

## Reset the configuration

Back up the data folder first. Then:

1. Close the app completely.
2. Rename `config.yaml` to `config.yaml.bak`.
3. Start the app. It creates a new default configuration.
4. Re-add your paths and settings.

Do not delete `models.yaml` unless you want to lose the model list. Do not delete the recordings
folder unless you want to lose the videos.

## Get help

Open an issue at
[github.com/StreamRecorderApp/StreamRecorder/issues](https://github.com/StreamRecorderApp/StreamRecorder/issues)
with:

- StreamRecorder version (System view);
- operating system and version;
- what you expected and what happened;
- the relevant log lines;
- whether the problem is install, recording, rendering, live viewer or library.

Do not paste stream URLs with tokens, cookies or other private data.
