---
title: Live viewer
sidebar_position: 7
description: Watch up to nine streams in a grid while recordings continue.
---

# Live viewer

The live viewer plays streams inside the app without opening a browser. It uses the same engine
that records, so you can watch a model while the recording continues in the background. For a
practical walkthrough, see
[How to use the live viewer](/docs/guides/live-viewer).

## Opening the viewer

Open **Viewer** in the workspace navigation. The live-room picker on the right lists the streams
being recorded; search by name or paste a room link, then press **Watch**. Each tile and tab also
has a close (×) button.

You can start watching from other sections too:

- In **Live**, press **Watch** on an active recording. The recording continues.
- In **Overview**, press **Open viewer** (or **Watch** on a live stream).
- On a model's page, press **Watch live** when the model is live.
- From the `Ctrl+K` command palette, choose **Watch live** for the model.

A stream that is already open shows **Watching** on its card and the button tooltip changes to
**Already in the viewer**.

The viewer has its own **Viewer** section, with a camera picker, search and the grid. The layout
adapts to the number of streams:

| Streams | Layout |
| --- | --- |
| 1 | Single tile. |
| 2 | Two tiles side by side. |
| 3 | 2×2 grid with one empty slot. |
| 4 | 2×2 grid. |
| 5-9 | 3-column grid. |

The maximum is **9 streams at once**. Trying to add a tenth shows a warning asking you to close
one first.

## Saved sets

**Save** under the viewer keeps the current set of cameras (and their order) in this computer.
Pick a saved set in **Sets** to reopen all of them at once, or delete the chosen one. Sets are
stored in the webview's local storage, so they are per installation.

## Arranging the tiles

When you watch more than one stream you can choose the order:

- Drag a tile and drop it on another to swap their positions. You can drag from anywhere on the
  tile; the handle in the corner is a reminder.
- The tabs under the tiles follow the same order and keep their 1–9 numbers, so the keyboard
  shortcuts always match what you see.
- Reordering does not reload the videos: playback continues while the tiles move.

## When a stream stops

- If the platform stops sending data (the model goes private, disconnects or the network drops),
  the tile says so over the frozen image and offers **Retry** instead of leaving a still frame.
- A failed tile retries on its own with a fresh link. If the recording restarted with a new
  session name, the tile follows the new session.
- **Retry** asks the engine for a new link. The recording is not affected.

## Audio

- Only the selected tile plays audio. The others are muted automatically.
- Use the volume slider or press **M** to mute/unmute. The volume is remembered between sessions.
- Selecting another tile moves the audio to it; the previous tile is muted.
- Chaturbate sends audio as a separate playlist. The engine merges video and audio into one master
  playlist, so the tile plays both. Other platforms play the stream's own audio track when it has
  one.
- Webviews can block autoplay with sound until you interact with the page. If a tile opens without
  audio, click the tile or move the volume slider.

## Quality

When the platform offers several video qualities, a quality selector appears in the control bar
under the tiles:

- **Auto** uses the best variant available.
- Choosing a resolution reopens the stream at that quality.

The list comes from the HLS master playlist of the current recording. It is empty for platforms
that serve a single stream, and for AmateurTV, whose stream is remuxed by the engine.

## Keyboard shortcuts

| Key | Action |
| --- | --- |
| `1`–`9` | Select the corresponding tile and route audio to it. |
| `M` | Mute or unmute. |
| `F` | Enter or leave full screen. |
| `Esc` | Leave full screen. |

The shortcuts are disabled while a dialog, the command palette or a text field has focus.

## How it works

The engine resolves the platform stream and exposes it through local HLS endpoints:

```text
/api/live/hls/{token}.m3u8
/api/live/hls/{token}/video.m3u8
/api/live/hls/{token}/audio.m3u8
/api/live/seg/{token}/{segment}
/api/live/remux/{token}/index.m3u8
```

The app plays the HLS playlist with hls.js whenever Media Source Extensions are available, which
keeps separate video and audio playlists in sync and honours the quality selector. It falls back
to native HLS only on Safari (ManagedMediaSource) or when hls.js is unavailable. The stream never
leaves your machine; the engine proxies it from the platform.

Chaturbate gives one-use stream links. The recorder requests its own link, and the viewer may
request a new one. This is expected and does not interrupt the recording.

If the platform rejects a playlist or a segment, returns an error or cuts a segment halfway, the
log shows a `Live viewer` warning with the model, session, segment name and reason.
Repeated failures are grouped so the log is not flooded, and one line is written when the source
answers again. Remux failures for AmateurTV or EasyStream include the ffmpeg exit code and the
end of its log.

## Limitations

- The platform can change its stream format or block the request at any time.
- A private, password-protected or geo-blocked stream cannot be opened.
- Some streams have separate video and audio playlists; the engine merges them into a master
  playlist.
- The viewer needs the engine. If the app cannot reach the engine, the tiles show a playback
  error.
- Nine streams is a hard limit in the current UI.

## Troubleshooting

### The tile stays black

1. Check that the model is actually live in the platform.
2. Open **Activity** or **System → Log** and look for a `Live viewer` line: it names the model,
   session and whether the playlist, a segment or the remux failed, with the HTTP status or
   timeout.
3. Close the tile and open it again; the token may have expired.
4. Make sure the engine is running (the Live view would be empty otherwise).

If the image freezes and the tile reports that the stream stopped, press **Retry**. The engine
requests a fresh link from the platform without touching the recording.

### There is video but no audio

- Check the volume slider and the mute button.
- Click the tile: only the selected tile plays audio.
- Chaturbate sends audio as a separate playlist, which the engine merges. If the stream has no
  audio track, there is nothing to play.
- On Linux, make sure the WebKitGTK media backend is installed.

### Closing the viewer does not stop the recording

The viewer and the recorder are separate. Closing a tile, or closing the whole viewer, only stops
playback. The recording keeps running until the stream ends or you stop watching.
