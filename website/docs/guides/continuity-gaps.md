---
title: "Continuity gaps in recordings: causes and fixes"
sidebar_position: 5
slug: /guides/continuity-gaps
description: Understand continuity gap lines in StreamRecorder logs, why HLS fragments go missing and how renders close the recording.
keywords:
  - continuity gap video
  - missing HLS segment
  - StreamRecorder gap
  - live stream recording freeze
  - HLS missing fragments
---

# Continuity gaps in recordings: causes and how to reduce them

A **continuity gap** means one or more HLS segments could not be downloaded before they left the
platform's playlist window. The recording keeps going, but the missing pieces can show up as a
short jump or a pause in the final MP4. StreamRecorder logs every gap with the session, track,
segment number, approximate duration and last error so you can tell what happened.

## How to read the log line

Search **Activity** or **System → Log** for `continuity gap` or the localized equivalent (for
example `hueco de continuidad` in a Spanish log). A complete line names:

- the session and track (`video` or `audio`);
- the sequence number of the missing segment;
- the approximate duration of the hole;
- the last error, such as `HTTP 403`, `HTTP 404`, `HTTP 410`, a timeout or a connection reset.

Related lines:

- `segment N recovered after N attempt(s)` — the fragment failed at first but arrived on a retry.
  This is not a gap in the final file.
- `continuity gap ... missing segment N` — the fragment left the window before it could be saved.
- `fixed N stream time restart(s)` — the platform restarted its timeline and the render shifted
  it back into place.
- `closed N time gap(s) ... to prevent the video from freezing` — every observed track had the
  same hole, so the render removed it from all of them.
- `time gap ... left open` — the hole affected some tracks only or audio is separate; the render
  left it untouched to avoid desynchronising audio and video.

Each gap is independent: one lost fragment does not corrupt the rest of the file. Check the
video around the logged time to see how noticeable it is.

## Why fragments go missing

1. **Network drops or slow internet.** The segment window is short; a download that starts late
   may finish after the playlist has moved on.
2. **Platform or CDN errors (403, 404, 410, timeouts).** Tokens rotate, edges fail, or the model's
   stream restarts. See [HTTP 403 and 410 errors](/docs/guides/http-403-410).
3. **Too many simultaneous recordings.** If bandwidth, CPU or the temporary disk cannot keep up,
   every session takes longer to fetch its fragments and more of them expire.
4. **Slow or busy temporary disk.** HDDs, network drives or a disk also doing heavy renders or
   copies can delay writes and event-loop work. Keep the temporary folder on an SSD/NVMe and keep
   some free space.
5. **Old versions with blocking event-loop work.** StreamRecorder **0.14.6** moved synchronous
   disk scans out of the engine loop and buffered the engine log to avoid multi-second stalls
   that caused mass gaps. Update if you are on an older build.
6. **Stalled streams and watchdog restarts.** A stream that stops sending data for
   `stall_seconds` (90 s by default) is closed and reopened; the gap between the old and new
   session can remain in the final file unless the merge closes it.

## How to reduce gaps

- **Update to 0.14.6 or newer** if you have not already.
- **Lower the recording quality** if your connection is the bottleneck: in **Settings →
  Recording → Recording quality** choose a height cap such as `720p` instead of **Best
  available**. Smaller segments arrive faster. The engine also tries the next variant if the
  chosen one fails.
- **Limit simultaneous recordings** to what your connection and disk can sustain. Use
  **Maximum simultaneous recordings** and high/low priority so important models go first.
- **Use a fast temporary disk** (SSD/NVMe) separate from the recordings disk if possible, and do
  not render many large sessions while many streams are being captured.
- **Prefer a wired connection**, avoid VPNs/proxies that add latency or trigger CDN blocks, and
  keep some free space above the free-space guard (`min_free_gb`, 20 GB by default).
- **Check the interval.** With many models, 30–60 seconds avoids rate limits; with a small list a
  shorter interval can start sessions sooner.
- **Do not run two engines** on the same models; they compete for the same links and bandwidth.

## What the render does with gaps

When a recording ends, the default **Merge without re-encoding** mode joins the fragments:

- If the platform restarted the stream and timestamps went back to zero, copy mode shifts the
  following fragments so playback continues instead of stalling.
- If video and audio have the same gap at the same point, the render closes it for both and the
  video skips the empty time without freezing.
- If only one track has the gap, or audio is recorded separately, the render leaves it open and
  logs it, because closing it on one side would shift audio against video. The result may show a
  brief pause or an audio jump.
- Missing fragments cannot be downloaded later once they have left the platform's playlist
  window. Keeping the source recording and temporary session lets you inspect or manually trim
  the result if a single gap matters.

## When to report it

Open an [issue](https://github.com/StreamRecorderApp/StreamRecorder/issues/new/choose) if you see
many continuity gaps across sessions on a stable connection, especially if the log shows long
engine stalls (`Motor bloqueado` / `Engine blocked`) or repeated CDN errors. Attach:

- StreamRecorder version, OS, platform and connection type;
- the `continuity gap` lines with timestamps and session names;
- how many models were recording at the same time;
- **Activity** or `engine.log` excerpts (remove stream URLs and tokens).

## Related

- [Recording behaviour](/docs/recording)
- [Rendering and timeline gaps](/docs/rendering#timestamp-gaps-and-stream-restarts)
- [HTTP 403 and 410 errors](/docs/guides/http-403-410)
- [Audio and video out of sync](/docs/guides/audio-video-desync)
- [Troubleshooting](/docs/troubleshooting)
- [Changelog](https://github.com/StreamRecorderApp/StreamRecorder/blob/main/CHANGELOG.md)
