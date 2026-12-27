---
title: Rendering
sidebar_position: 6
description: Turn recorded segments into MP4 files with copy mode or GPU re-encoding.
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
- Works on any machine, with or without a GPU.
- Can only join chunks with the same codec and compatible parameters.

This is the best choice for most people. The output is the stream as it arrived.

### Timestamp gaps and stream restarts

When the platform restarts a stream, the fragment timestamps can go back to zero. Copy mode
detects that per track and shifts the following fragments so the recording continues where it
left off instead of stalling.

If fragments are missing, the timestamps jump forward. When every observed track (for example
video and audio) has the same gap at the same point, the engine closes it for all of them so the
player does not freeze on a frozen picture while the timeline advances. When the gap differs
between tracks it is not modified, to avoid desynchronising audio and video.

Both cases are logged with the session and track:

- `corregidos N reinicio(s) de tiempo de la emisión` for corrected restarts.
- `cerrado(s) N hueco(s) de tiempo ... para evitar que el vídeo se congele` for closed gaps.
- `hueco de tiempo de X s en la pista ... sin cerrar` for gaps that were left untouched.

During recording, a segment that cannot be downloaded and leaves the playlist window is logged as
`hueco de continuidad en ...: falta el segmento N`, with the session, track, approximate duration
and the last error. Those entries point to the exact recording and fragment if a video still
shows a pause or missing frames. See [Continuity gaps](/docs/guides/continuity-gaps) and
[Audio and video out of sync](/docs/guides/audio-video-desync) for practical checklists.

### Re-encode with the GPU

`render_mode: nvenc` (kept for backward compatibility)

- Decodes the segments and encodes a new H.264, HEVC or AV1 video with the GPU.
- Can produce much smaller files, especially with HEVC or AV1.
- Uses NVIDIA NVENC, AMD AMF, Intel Quick Sync (QSV), Linux VA-API or macOS
  VideoToolbox, depending on the platform and available hardware.
- Takes longer than copy mode and uses GPU resources.
- Chunks with a different codec are not merged.

The engine detects the usable GPU encoders the first time they are needed (cached for the rest
of the process) and tries them in order of preference. On Windows that is NVENC, then AMF, then
Quick Sync; on Linux NVENC, VA-API, Quick Sync and AMF; on macOS VideoToolbox. If the selected
GPU encoder is missing or fails, the next hardware encoder is tried and, as a last resort, the
CPU encoder for the chosen codec (`libx264`, `libx265`, `libsvtav1`/`libaom-av1`). The log shows
which encoder was used.

With `hwaccel: auto` (the default) the *decoding* also runs on the GPU when possible, so
re-encoding barely touches the processor. Measured on a real 1080p stream with NVENC, one minute
of video:

| Decoding | Encoding | ffmpeg CPU time |
| --- | --- | --- |
| CPU | `libx264` (CPU) | 63 s |
| GPU (CUDA) | `libx264` (CPU) | 53 s |
| GPU (CUDA) | `h264_nvenc` | 0.4 s |

Use it when you want to save space or standardize the codec. On a machine with no usable GPU
encoder, the render still finishes with the CPU, but it is much slower.

If the GPU cannot decode a particular file, the engine logs it, retries that video on the
processor and keeps using the CPU-only path until it restarts.

Copy mode has one safety net: if a remux fails because the fragments are incompatible, the engine
retries that session with the re-encode pipeline (GPU first, CPU fallback). If every encoder
fails, the log shows the original remux error. Keep the temporary folder in that case.

## Codecs and GPU encoders

| Setting | GPU encoders | Notes |
| --- | --- | --- |
| `h264` | `h264_nvenc`, `h264_amf`, `h264_qsv`, `h264_vaapi`, `h264_videotoolbox` | Best compatibility. |
| `hevc` | `hevc_nvenc`, `hevc_amf`, `hevc_qsv`, `hevc_vaapi`, `hevc_videotoolbox` | 30–50 % smaller than H.264. Tagged `hvc1` for Windows and Apple players. |
| `av1` | `av1_nvenc`, `av1_amf`, `av1_qsv`, `av1_vaapi`, `av1_videotoolbox` | Smallest files. Requires a GPU/driver with AV1 encoding. |

AV1 encoding is not available on every GPU generation; when it is missing, the engine tries the
next hardware encoder and then the CPU AV1 encoders. CPU fallback encoders are `libx264`
(H.264), `libx265` (HEVC) and `libsvtav1`/`libaom-av1` (AV1).

The codec applies to the next renders. Changing it does not re-encode videos that are already
finished.

## Watermark

`watermark_text` (default empty) burns a small text into the bottom-right corner of the final video,
semi-transparent white with a soft shadow, for example `StreamRecorder`. The size and margin scale
with the video height, so it looks the same on 720p and 1080p.

A watermark forces a re-encode, so a render with it is no longer the instant, lossless merge even in
copy mode. The engine tries the detected hardware encoders for the selected codec first and falls
back to the CPU encoder (`libx264` or the selected codec's CPU encoder) if the GPU is missing or
fails; if all encoders fail it merges without the watermark rather than losing the recording, and
the log says so.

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

`min_recording_seconds` (default `0`) moves final videos shorter than that after merging to the `Descartados` folder inside the temporary folder (it notifies and never deletes them).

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

## The Rendering section

The **Rendering** section has four useful areas:

- **Now** — sessions being captured or rendered, with progress.
- **Queued** — sessions waiting for a render slot.
- **Finished** — completed renders with duration, size, codec and elapsed time. Use **Play** or
  **Watch** to open the result. Videos merged from several parts are marked with the number of
  parts merged, and the rows for the parts disappear once they are merged. A banner lists videos
  waiting for the merge window and how long is left.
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
- the GPU does not support the selected codec (the engine then tries another GPU encoder or the CPU);
- the session contains incompatible chunks and copy mode cannot join them.

If copy mode fails because the chunks are incompatible, try re-encoding with a supported codec.
If the GPU encoder you expected is not available, keep the temporary folder and ask for help with
the log.

## Performance tips

- Use copy mode unless you need smaller files.
- Keep the temporary folder on a fast disk.
- Render to a different physical disk than the one being recorded, if possible.
- Lower simultaneous renders if the GPU is shared with gaming or other work.
- HEVC and AV1 save space but take longer and are less compatible with old players.
