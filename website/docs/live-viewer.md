---
title: Live viewer
sidebar_position: 7
description: Watch up to four streams in a grid while recordings continue.
---

# Live viewer

The live viewer plays streams inside the app without opening a browser. It uses the same engine
that records, so you can watch a model while the recording continues in the background.

## Opening the viewer

- In **Live**, open a model and choose **Watch live (recording continues)**.
- Or use the **Watch** button on a model card.
- A stream that is already open shows **Already in the viewer**.

The viewer opens in the lower part of the Live view. The layout adapts to the number of streams:

| Streams | Layout |
| --- | --- |
| 1 | Single tile. |
| 2 | Two tiles side by side. |
| 3–4 | 2×2 grid. |

The maximum is **4 streams at once**. Adding a fifth shows a warning.

## Audio

- Only the selected tile plays audio. The others are muted automatically.
- Use the volume slider or press **M** to mute/unmute.
- Audio support depends on the platform. Chaturbate audio is supported; AmateurTV audio is
  supported when the stream exposes it.
- Browsers block autoplay with sound, so the viewer starts muted and unmutes when you interact
  with the tile.

## Keyboard shortcuts

| Key | Action |
| --- | --- |
| `1`–`4` | Select the corresponding tile. |
| `M` | Mute or unmute. |
| `Esc` | Close the viewer or leave focus mode. |

## Focus mode

Focus mode is different from selecting a tile:

- **Selecting a tile** changes which stream plays audio.
- **Focus mode** tells the recorder to watch only the selected models. The rest are skipped until
  you press **Back to all**.

Focus mode is useful when you want one clean recording without pausing the entire list.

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
- Chaturbate audio is supported. If the stream has no audio track, there is nothing to play.
- On Linux, make sure the WebKitGTK media backend is installed.

### The viewer stops when I stop watching

Stopping watching closes new recordings and may close live sessions. Start watching again to
reopen them. Renders that are already queued continue.
