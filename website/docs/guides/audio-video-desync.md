---
title: "Audio and video out of sync in recordings: causes and fixes"
sidebar_position: 6
slug: /guides/audio-video-desync
description: Why a recorded live stream can have delayed audio or video, how StreamRecorder keeps separate tracks aligned, and what to check before reporting a desync.
keywords:
  - audio video out of sync recording
  - StreamRecorder desync
  - lip sync live stream recording
  - separate audio video tracks
  - Chaturbate audio sync
  - mp4 audio delay
---

# Audio and video out of sync in recordings: causes and fixes

A recording can show audio ahead of or behind the picture when the platform sends video and audio
as separate playlists, when timestamps jump at a stream restart or when fragments are missing.
StreamRecorder handles the common cases while merging, but the result also depends on the source
stream, the render mode and the player. This guide explains what happens under the hood and what
to do if a finished video is still out of sync.

## Why live streams lose sync

- **Separate tracks.** Chaturbate sends video and audio as two HLS playlists. Each one has its own
  sequence and timestamps; the first video and audio fragments may not start at exactly the same
  moment.
- **Platform restarts.** When the model reconnects, the platform can reset timestamps to zero or
  switch to a new URL. Without correction, the merge would jump backwards or freeze.
- **Missing fragments.** A lost segment creates a gap in one track. Closing it on only one side
  would shift audio against video; the engine therefore only closes gaps that match on every
  observed track.
- **Reconnections and merges.** A session split into parts may be merged with the next clip when
  the model comes back within the merge gap window.
- **Player behaviour.** Some players cache or seek differently with copy-mode MP4 files. Check
  the same file in mpv or VLC before assuming the file itself is wrong.

## What StreamRecorder does automatically

- **Keeps each source track offset.** Since **0.14.5**, the final merge preserves the source
  offset with `-itsoffset` so the relative timing of video and audio is not reset to zero.
- **Fixes stream time restarts.** Copy mode detects timestamps that go back to zero per track and
  shifts the following fragments so the recording continues in order.
- **Closes shared gaps only.** When video and audio have the same gap at the same point, it is
  closed for both. When the gap differs between tracks, it is left open to avoid shifting audio
  against video; the log says so.
- **Logs the decisions** in `System → Log` and **Activity**:
  - `fixed N stream time restart(s)` / `corregidos N reinicio(s) de tiempo de la emisión`;
  - `closed N time gap(s) ...` / `cerrado(s) N hueco(s) de tiempo ...`;
  - `time gap ... left open` / `hueco de tiempo ... sin cerrar`.

## What to check if a video is out of sync

1. **Update to 0.14.6 or newer** (it includes the 0.14.5 A/V offset fix and the 0.14.6 stability
   fixes). See [Updates](/docs/updates).
2. **Play the file in a second player.** Try VLC or mpv and seek near the start, in the middle
   and near the end. If only one player is off, it is a player issue.
3. **Stay on Merge without re-encoding.** This is the default `render_mode: copy` and the mode
   that preserves the original timestamps and applies the offset and gap fixes. Re-encoding with
   the GPU changes codec and size; it is not a sync repair tool.
4. **Look at the log for that session.** Search for the session name and the time-gap lines from
   the previous section. A `time gap ... left open` line points to a hole that only affected one
   track or to a separate audio recording, which can appear as a pause in that clip.
5. **Check the source stream.** If the model's stream itself is out of sync in a browser (some
   cameras or OBS setups start misaligned), the recording preserves that behaviour.
6. **Avoid moving or editing the session while it renders.** Let the render finish, then play the
   MP4 in **Rendering → Finished** or in **Library**.

## When to report a desync

If a fresh recording on **0.14.6 or newer** has audio and video clearly out of sync in both VLC
and mpv, open an [issue](https://github.com/StreamRecorderApp/StreamRecorder/issues/new/choose)
and include:

- StreamRecorder version, OS, platform and recording quality setting;
- the session/file name (the timestamp in the name identifies the log lines);
- whether it happens from the beginning or after a specific moment (a gap, a reconnect, a seek);
- the log lines mentioning `time gap`, `continuity gap`, `restart` or `offset` for that session;
- the player(s) tested and whether a re-render changes anything.

Remove stream URLs, tokens and cookies from the log before sharing it. Keep the temporary session
folder if it still exists: it is the best evidence for reproducing the timeline.

## Related

- [Rendering](/docs/rendering#timestamp-gaps-and-stream-restarts)
- [Recording behaviour](/docs/recording)
- [Continuity gaps in recordings](/docs/guides/continuity-gaps)
- [Troubleshooting](/docs/troubleshooting)
- [Changelog](https://github.com/StreamRecorderApp/StreamRecorder/blob/main/CHANGELOG.md)
