---
title: Rendering
sidebar_position: 6
description: Turn recorded segments into MP4 files with copy mode or NVENC.
---

# Rendering

When a recording ends, the engine queues the session for rendering. Rendering joins the segments
into a single MP4, applies the naming and folder rules, and reports the result in the **Rendering**
view and the **Library**.

## Two render modes

### Merge without re-encoding (default)

`render_mode: copy`

- Joins the segments without decoding or re-encoding.
- Almost instant and lossless.
- Keeps the codec and quality of the original stream.
- Works on any machine, with or without an NVIDIA GPU.
- Can only join chunks with the same codec and compatible parameters.

This is the best choice for most people. The output is the stream as it arrived.

### Re-encode with the GPU (NVENC)

`render_mode: nvenc`

- Decodes the segments and encodes a new H.264, HEVC or AV1 video with the NVIDIA GPU.
- Can produce much smaller files, especially with HEVC or AV1.
- Requires an NVIDIA GPU with NVENC support and a recent driver.
- Takes longer than copy mode and uses GPU resources.
- Chunks with a different codec are not merged.

With `hwaccel: auto` (the default) the *decoding* also runs on the GPU, so re-encoding barely
touches the processor. Measured on a real 1080p stream, one minute of video:

| Decoding | Encoding | ffmpeg CPU time |
| --- | --- | --- |
| CPU | `libx264` (fallback) | 63 s |
| GPU (CUDA) | `libx264` (fallback) | 53 s |
| GPU (CUDA) | `h264_nvenc` | 0.4 s |

Use it when you want to save space or standardize the codec. If NVENC is unavailable, use copy
mode; the engine does not fall back to CPU encoding.

If the GPU cannot decode a particular file, the engine logs it, retries that video on the
processor and keeps using the CPU-only path until it restarts.

Copy mode has one safety net: if a remux fails because the fragments are incompatible, the engine
retries that session with NVENC. On a machine without a usable NVENC encoder, that retry also
fails; the log then shows the original remux error. Keep the temporary folder in that case.

## Codecs

| Setting | Encoder | Notes |
| --- | --- | --- |
| `h264` | `h264_nvenc` | Best compatibility. |
| `hevc` | `hevc_nvenc` | 30–50 % smaller than H.264. Tagged `hvc1` for Windows and Apple players. |
| `av1` | `av1_nvenc` | Smallest files. Requires a GPU with AV1 encoding. |

The codec applies to the next renders. Changing it does not re-encode videos that are already
finished.

## Watermark

`watermark_text` (default empty) burns a small text into the bottom-right corner of the final video,
semi-transparent white with a soft shadow, for example `StreamRecorder`. The size and margin scale
with the video height, so it looks the same on 720p and 1080p.

A watermark forces a re-encode, so a render with it is no longer the instant, lossless merge even in
copy mode. The engine tries the selected NVENC encoder first and falls back to the CPU (`libx264`)
if NVENC is missing or fails; if both fail it merges without the watermark rather than losing the
recording, and the log says so.

The font comes from the system: Arial/Segoe UI on Windows, Arial/Helvetica on macOS, DejaVu Sans or
Liberation Sans on Linux. The Docker image installs `fonts-dejavu-core`.

## Simultaneous renders

`max_concurrent_renders` (default `2`) controls how many sessions are rendered at once. More
slots drain the queue sooner but use more GPU and disk. The setting is applied immediately; you do
not need to restart the app.

The queue is processed in order. A session that is waiting for another chunk of the same stream
is not rendered yet; see **Merge gap** below.

## Merge gap

`merge_gap_minutes` (default `10`) merges clips of the same model that are separated by less than
that many minutes. This handles streams that reconnect or briefly go offline.

- `0` disables merging.
- The merge only happens when the codec and resolution match.
- A session can wait in the queue while the engine checks whether another chunk will arrive.
- The **Rendering** view shows how many videos are waiting for a possible merge.

Merging is done without re-encoding.

## Discard short videos

`min_recording_seconds` (default `0`) moves final videos shorter than that after merging to the `Descartados` folder (it notifies and never deletes them).

- `0` disables discarding.
- The check happens after the merge, so a short clip that is merged into a longer one is kept.
- Discarded files are removed from the output folder.

This is useful for accidental recordings that last a few seconds.

## Folder per model

`folder_per_model` (default `true`) stores each model's videos in a subfolder named after the
model:

```text
<output_dir>/example_model/example_model-Chaturbate-2026-12-07T21_14_08+01_00.mp4
```

Disable it to put every video directly in the recordings folder.

## The Rendering view

The view has four useful areas:

- **Now** — sessions being captured or rendered, with progress.
- **Queued** — sessions waiting for a render slot.
- **Finished** — completed renders with duration, size, codec and elapsed time. Use **Play** or
  **Watch** to open the result.
- **Look for temporary files** — scans the temporary folder for sessions left behind by a crash,
  a power cut or a closed app, and queues them.

Rendering keeps working even if watching is stopped.

## Output naming

The final file name comes from `filename_template` (default: the classic name):

```text
{model_username}-{platform}-{DateTime}   ->   <user>-<Platform>-<YYYY-MM-DD>T<HH_MM_SS><tz>.mp4
```

Placeholders: `{model_username}`, `{Platform}` (uppercase), `{platform}` (as written),
`{DateTime}`, `{Date}` and `{Time}`. Anything else is kept literally; only characters Windows
does not allow are replaced by `_`, and `.mp4` is added automatically. See
[Settings → File name](/docs/settings#file-name).

The timezone of `{DateTime}` comes from `timezone_offset_hours` and `timezone_label` in
`config.yaml`. Model, platform and start time are stored in a hidden index next to the
recordings, so custom names keep working in the Library, search, cleanup and the rest of the app.

## Recovering a failed render

If a render fails:

1. Open **Rendering** and read the error in the finished list or the system log.
2. Make sure the temporary folder still has the session.
3. Check that ffmpeg can read the segments and that the output disk has free space.
4. Press **Look for temporary files** to queue the session again.

Common causes:

- the output disk is full or read-only;
- ffmpeg is missing or the path is wrong;
- the GPU does not support the selected codec;
- the session contains incompatible chunks and copy mode cannot join them.

If copy mode fails because the chunks are incompatible, try NVENC with a supported codec. If
NVENC is not available, keep the temporary folder and ask for help with the log.

## Performance tips

- Use copy mode unless you need smaller files.
- Keep the temporary folder on a fast disk.
- Render to a different physical disk than the one being recorded, if possible.
- Lower simultaneous renders if the GPU is shared with gaming or other work.
- HEVC and AV1 save space but take longer and are less compatible with old players.
