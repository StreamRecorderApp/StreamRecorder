---
title: "How to use the live viewer: up to nine cameras, audio and shortcuts"
sidebar_position: 3
slug: /guides/live-viewer
description: Open the StreamRecorder live viewer, watch up to nine streams in a grid, arrange cameras, route audio, pick quality and fix black tiles.
keywords:
  - StreamRecorder live viewer
  - watch multiple live streams grid
  - nine camera live viewer
  - open source live stream viewer
  - live stream multitwitch alternative
---

# How to use the live viewer: up to nine cameras, audio and shortcuts

The **Viewer** section plays live streams inside StreamRecorder without opening a browser. It
uses the same local engine that records, so you can watch a stream while the recording keeps
running in the background. You can show up to nine streams at once and keep working in other
sections of the app.

## Open a stream in the viewer

- Open **Viewer** in the left navigation. The live-room picker on the right lists streams you
  can watch; search by name or paste a room link, then press **Watch**.
- From **Live**, press **Watch** on an active recording. Recording continues.
- From **Overview**, press **Open viewer** or **Watch** on a live stream.
- On a model page, press **Watch live**.
- Press `Ctrl+K` and choose **Watch live** for the model.

The layout adapts to the number of tiles: one stream fills the area, two sit side by side, three
to four use a 2×2 grid and five to nine use three columns. A tenth stream is refused with a
message asking you to close one first.

## Arrange, save and close cameras

- **Swap positions:** drag any tile and drop it on another tile. Playback does not reload while
  tiles move.
- **Numbers follow the order:** the tabs under the grid keep the 1–9 numbers, so the keyboard
  shortcuts always match what you see.
- **Save a set:** press **Save** to store the current cameras and their order on this computer.
  Pick it in **Sets** to reopen them all at once, or delete the chosen set.
- **Remove one:** close a tile or tab with its × button. Closing a tile only stops playback; it
  never stops the background recording.

## Audio and quality

- Only the selected tile plays sound. Click a tile or press its number key to move the audio to
  it; the previous tile is muted automatically.
- Use the volume slider or press `M` to mute and unmute. The volume is remembered.
- If a tile opens silent, click it or move the volume slider once: webviews can block autoplay
  with sound until you interact with the page.
- When the platform offers several qualities, the **Quality** selector appears under the grid.
  **Auto** uses the best variant; choosing a resolution reloads the stream at that quality.
  Platforms with a single stream, and AmateurTV remuxes, do not show a selector.

## Keyboard shortcuts

| Key | Action |
| --- | --- |
| `1`–`9` | Select the tile and route audio to it. |
| `M` | Mute or unmute. |
| `F` | Enter or leave full screen. |
| `Esc` | Leave full screen. |

Shortcuts are ignored while a dialog, the command palette or a text field has focus.

## When a stream stops

If the model goes private, disconnects or the platform stops sending data, the tile shows a
message over the last frame and offers **Retry** instead of staying frozen. The viewer follows a
new session automatically if the recording restarted with a new name. Press **Retry** to ask the
engine for a fresh link; the recording is not affected.

## Troubleshooting the viewer

- **Black tile:** confirm the model is live and public, close and reopen the tile (the link token
  may have expired), and check **Activity** or **System → Log** for a `Live viewer` line naming
  the model and the HTTP status. Make sure the engine is running.
- **No audio:** check the volume and mute button, click the tile so it is selected, and confirm
  the stream actually has an audio track. On Linux, make sure the WebKitGTK media backend is
  installed.
- **“Too many streams”:** close one of the nine tiles first.
- **Closing the viewer does not stop recording:** the viewer and recorder are separate. The
  recording continues until the stream ends or you stop watching.

For the full reference, including the local HLS endpoints and how links are refreshed, see
[Live viewer](/docs/live-viewer).

## Related

- [Live viewer reference](/docs/live-viewer)
- [Workspace and interface](/docs/workspace)
- [Recording behaviour](/docs/recording)
- [Troubleshooting](/docs/troubleshooting#the-live-viewer-does-not-work)
