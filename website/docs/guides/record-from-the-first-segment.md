---
title: How to record a live stream from the first segment
sidebar_position: 2
slug: /guides/record-from-first-segment
description: Make StreamRecorder start capturing as soon as a model goes live, understand how the first HLS segment is saved, and fix recordings that start late or not at all.
keywords:
  - record live stream from the beginning
  - record HLS from first segment
  - StreamRecorder first segment
  - start recording when model goes live
  - automatic live stream recorder
---

# How to record a live stream from the first segment

StreamRecorder captures the stream itself, not the screen. It downloads the HLS fragments that
the platform publishes as they appear, so the first fragment of a session is written to the
temporary folder within seconds of the engine starting the capture. This guide shows how to make
that start as early as possible and how to check that it worked.

## What "from the first segment" means

When a model you follow goes live, the engine notices it on its next watch cycle. It resolves
the stream link, opens a session and starts saving the platform's media segments immediately:

```text
<temp_dir>/<user>-<Platform>-<date>T<time><tz>/video/000001.m4s
<temp_dir>/<user>-<Platform>-<date>T<time><tz>/audio/000001.m4s
```

- The engine does not record your screen and does not re-encode while capturing.
- Segments are written continuously to disk, not buffered in memory. If the app or the computer
  stops, at most the last few seconds are lost and the session can be recovered on the next
  start.
- StreamRecorder cannot capture video from before it started the session. If the show was
  already running for ten minutes before the app noticed it, those ten minutes are not available
  from the live HLS playlist. The first captured segment is the first one the platform serves
  after the session opens.

## Make the capture start earlier

1. **Add the model once and keep watching on.** The top-bar pill must say **Watching**. If it
   says **Watching stopped**, no new recordings start. See [Quick start](/docs/quickstart).
2. **Use a short enough check interval.** The default is 30 seconds
   (`check_interval_seconds`). With a small list you can lower it to 15–20 seconds to notice
   streams sooner. On Chaturbate, very short intervals across many models trigger HTTP 429 rate
   limits; with a long list keep 30–60 seconds and leave headroom.
3. **Leave room for recordings.** If **Maximum simultaneous recordings** is set and full, a new
   model waits or preempts a lower-priority one. Raise the limit, or give the model **high**
   priority so it starts first.
4. **Do not let focus mode hide it.** Focus mode records only the selected models until you press
   **Back to all**. **Schedule** also blocks new recordings outside its time window.
5. **Check the disk guard.** New recordings do not start when the temporary disk has less than
   `min_free_gb` (20 GB by default) free.
6. **Keep the temporary folder on a fast disk.** Use an SSD/NVMe and avoid rendering heavy
   sessions to the same slow disk while capturing.

## Record just one stream now

If you do not want to add a model to the watch list, open **Live** and use **Record now** next to
**Add**. Paste a room URL (or a direct HLS playlist ending in `.m3u8`) and press **Record now**.
It records that URL once through the normal segment, merge and library pipeline. Watching must
be on, because the engine reuses its connectors.

## Verify that recording started

- **Live** changes the row to **Recording** and shows the video/audio segment counters.
- **Overview** lists active recordings; **Rendering → Now** shows the session in detail.
- **Activity** and **System → Log** show the session start and any stream/HTTP warning.
- The temporary folder contains `video/` and `audio/` folders with growing segment files.

When the stream ends or the watchdog restarts it, the session goes to the render queue. With the
default **Merge without re-encoding** mode the MP4 is ready in seconds and appears in
**Library**.

## What happens during interruptions

- **Grace period** (40 s by default): if no new segments arrive, the engine waits this long
  before considering the stream finished.
- **Stall watchdog** (90 s by default): if a stream stalls while it is still supposed to be live,
  the engine closes the session and reopens it immediately without waiting for the next check.
- **Merge gap** (10 min by default): clips of the same model separated by a short offline gap can
  be merged into one final MP4 when codec and resolution match.
- **Crash recovery**: sessions left in the temporary folder are detected at startup and every 45
  seconds, then queued. You can also press **Look for temporary files** in **Rendering**.

## Troubleshooting

### The recording starts late

This is usually the watch interval: with a 30-second interval, the engine can take up to about
half a minute to notice a new stream, plus a moment to resolve the media link. Lower
`check_interval_seconds` only if your model list is small, and check **System → Log** for HTTP
errors or rate limits around that time.

### Nothing starts

1. Confirm **Watching** is on and the model is enabled and public.
2. Check the model state: private, password-protected, offline or geo-blocked rooms cannot be
   recorded.
3. Check the recording limit, focus mode, schedule and free-space guard.
4. Look for HTTP 403/410/429 messages in **Activity** or **System → Log**; see
   [HTTP 403 and 410 errors](/docs/guides/http-403-410).
5. Make sure ffmpeg is available: [Troubleshooting](/docs/troubleshooting#ffmpeg-is-not-found).

### A gap appears in the recording

A missed HLS fragment is logged as a continuity gap. See
[Continuity gaps in recordings](/docs/guides/continuity-gaps) for the meaning of each line and how to
reduce them.

## Related

- [Recording behaviour](/docs/recording)
- [Rendering](/docs/rendering)
- [Quick start](/docs/quickstart)
- [How the workspace is organised](/docs/workspace)
