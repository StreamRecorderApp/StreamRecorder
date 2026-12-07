---
title: Live viewer
sidebar_position: 7
description: Watch up to four streams in a grid while recordings continue.
---

# Live viewer

The live viewer plays streams inside the app without opening a browser. It uses the same engine
that records, so you can watch a model while the recording continues in the background.

## Opening the viewer

- In **Live**, press **Watch** on an active recording. The recording continues.
- On a model's page, press **Watch live** when the model is live.
- From the command palette, choose **Watch live** for the model.

A stream that is already open shows **Watching** on its card and the button tooltip changes to
**Already in the viewer**.

The viewer opens in the lower part of the Live view. The layout adapts to the number of streams:

| Streams | Layout |
| --- | --- |
| 1 | Single tile. |
| 2 | Two tiles side by side. |
| 3 | 2×2 grid with one empty slot. |
| 4 | 2×2 grid. |

The maximum is **4 streams at once**. Trying to add a fifth shows a warning asking you to close
one first.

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
| `1`–`4` | Select the corresponding tile and route audio to it. |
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

The app plays the HLS playlist with native support when the webview has it (macOS WKWebView) or
with hls.js (Windows WebView2). The stream never leaves your machine; the engine proxies it from
the platform.

Chaturbate gives one-use stream links. The recorder requests its own link, and the viewer may
request a new one. This is expected and does not interrupt the recording.

## Limitations

- The platform can change its stream format or block the request at any time.
- A private, password-protected or geo-blocked stream cannot be opened.
- Some streams have separate video and audio playlists; the engine merges them into a master
  playlist.
- The viewer needs the engine. If the app cannot reach the engine, the tiles show a playback
  error.
- Four streams is a hard limit in the current UI.

## Troubleshooting

### The tile stays black

1. Check that the model is actually live in the platform.
2. Open the system log and look for an HTTP error or a timeout.
3. Close the tile and open it again; the token may have expired.
4. Make sure the engine is running (the Live view would be empty otherwise).

### There is video but no audio

- Check the volume slider and the mute button.
- Click the tile: only the selected tile plays audio.
- Chaturbate sends audio as a separate playlist, which the engine merges. If the stream has no
  audio track, there is nothing to play.
- On Linux, make sure the WebKitGTK media backend is installed.

### Closing the viewer does not stop the recording

The viewer and the recorder are separate. Closing a tile, or closing the whole viewer, only stops
playback. The recording keeps running until the stream ends or you stop watching.
