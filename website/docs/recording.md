---
title: Recording
sidebar_position: 5
description: How StreamRecorder watches, captures and survives interruptions.
---

# Recording

Recording has three stages: **watch**, **capture** and **hand off to rendering**. This page covers
the first two. See [Rendering](/docs/rendering) for what happens after the stream ends.

## The watch cycle

Every `check_interval_seconds` (30 by default) the engine:

1. loads `models.yaml` if it changed;
2. skips paused models and models outside focus mode;
3. asks the platform whether the model is live and public;
4. starts a recording if there is room and the model is recordable;
5. waits for the next cycle, or wakes early when a recording ends.

High-priority models are checked first. A shorter interval detects streams sooner but increases
the chance of rate limits, especially on Chaturbate (HTTP 429). If you follow many models, keep
the interval at 30 seconds or more. To capture a stream as soon as possible, see
[How to record from the first segment](/docs/guides/record-from-first-segment).

## Starting and stopping

The **Watching / Watching stopped** pill in the top bar toggles watching:

- **Watching** means the engine is checking models and may start recordings.
- **Watching stopped** means no new recordings start.

Stopping watching does **not** stop:

- recordings that are already being captured (they are closed cleanly and queued);
- the render queue;
- the live viewer's existing sessions until they end;
- the library or settings.

Use **Settings → Recording → When the app opens, watching** to choose whether watching starts
stopped, active, or as it was when the app closed. The **Schedule** section (or
**Settings → Recording**) can restrict new recordings to a daily time window.

### Record a URL once

The add form on the Live page has a **Record now** button next to **Add**: paste a room URL (or a
direct HLS playlist such as `https://cdn.example.com/live/stream.m3u8`) and it records it once
without adding it to the watch list. The recording goes through the same pipeline as any other
session: segments, merge, library. It needs watching to be on, because it reuses the engine's
connectors.

## Capture

When a model is live, the platform adapter resolves the stream URL and the engine writes segments
into the temporary folder. For standard HLS rooms, worker threads download playlists and segments
with a browser-like HTTP session (`curl_cffi` where needed), validate each segment and write it to
disk. AmateurTV HLS capture uses ffmpeg.

```text
<temp_dir>/<user>-<Platform>-<date>T<time><tz>/
```

The exact container depends on the platform (`.ts`, fragmented `.mp4` or `.m4s`). The engine
watches the folder for new segments and keeps the session alive until the stream ends, the
recorder is stopped, or the stall watchdog fires.

Segments are written continuously, not buffered in memory. A crash or power cut loses at most the
last few seconds, and the rest can be recovered.

## Recording limits

### Maximum simultaneous recordings

`max_concurrent_recordings` (default `0`, no limit) caps how many streams are captured at once.
When the limit is full:

- a higher-priority model can preempt the newest recording of a lower priority;
- the preempted recording is closed and rendered with what was captured;
- a model with no higher priority waits in the **Waiting** state.

This is useful when bandwidth, disk or CPU is limited.

### Disk space guard

`min_free_gb` (default `20`) pauses new recordings when the temporary disk has less free space.
Existing recordings finish normally. The guard is checked before starting a new capture.

Set it to `0` to disable the check. Do not disable it on a small disk.

### Stall watchdog

`stall_seconds` (default `90`) restarts a recording when no new segments arrive for that long.
The engine keeps what was recorded and reopens the stream immediately, without waiting for the
next check interval.

Set it to `0` to disable the watchdog. This is not recommended on unstable networks.

### Grace period

`grace_period_seconds` (default `40`) is how long the engine waits without new segments before it
considers the stream finished. It is different from the stall watchdog: the grace period ends the
session, the watchdog restarts it.

## File names and folders

Session names use the model, platform, start time and timezone label:

```text
example_model-Chaturbate-2026-12-07T21_14_08+01_00.mp4
```

You can change the final video name with `filename_template` (Settings → Final video → Name of the
final video). The internal session name keeps this classic shape, so temporary folders, the render
queue and recovery are unaffected. See [Settings → File name](/docs/settings#file-name).

With **Settings → Final video → One folder per model** enabled, the output is:

```text
<output_dir>/example_model/example_model-Chaturbate-2026-12-07T21_14_08+01_00.mp4
```

The timezone is controlled by `timezone_offset_hours` and `timezone_label` in `config.yaml`.
Change them if the timestamps in file names do not match your local time.

## Notifications

Two notifications are available:

- **Notify when a model with a bell goes live** — sent when a recording starts.
- **Notify when a final video is ready** — sent when a render finishes.

Both are in **Settings → Notifications & window**. Use **Test notification** to check that the
operating system allows them.

## Recovery after a crash

If the app or the machine stops while a recording is in progress, the segments remain in the
temporary folder. The engine runs a recovery check at startup and then every 45 seconds; sessions
left unrendered are queued for rendering.

You can trigger the check manually in **Rendering → Look for temporary files**. The button looks
for sessions that were left unrendered and adds them to the queue.

Sessions with no real segments are deleted instead of queued.

## What cannot be recorded

StreamRecorder records public streams that the platform exposes to a normal viewer. It cannot
record:

- private or password-protected rooms;
- rooms that are offline or deleted;
- streams blocked by your region or account;
- platforms that require an interactive login or DRM that is not supported.

Some platforms return one-use stream links. The recorder requests its own link; the live viewer
may request another one. This is normal.

## Performance notes

- Keep the temporary folder on an SSD or NVMe disk. Recording writes continuously.
- Keep the recordings folder on a large disk. Final videos are written there.
- With many models, a 30–60 second check interval is usually enough.
- If disk I/O is the bottleneck, reduce simultaneous recordings before reducing the check
  interval.
- The engine logs each session start, stall, preemption and render hand-off. Read the live feed
  in **Activity** or the full log in **System → Log**.
