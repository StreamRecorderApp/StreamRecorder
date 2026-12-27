---
title: How to record a Chaturbate stream
sidebar_position: 1
slug: /record-chaturbate
description: Record a Chaturbate stream automatically with StreamRecorder. Add the model once, and the app records every public show as a single MP4 with sound.
keywords:
  - record chaturbate
  - chaturbate recorder
  - chaturbate stream recorder
  - chaturbate recording software
  - chaturbate download
  - chaturbate hls
---

# How to record a Chaturbate stream

StreamRecorder records Chaturbate rooms automatically while they are **live and public**. You add
the model once; from then on the app checks the room in the background and starts recording by
itself when the show begins, without any command to type.

Each session ends up as **one MP4 file with video and audio**, not a folder of fragments.

## What you need

- The desktop app for [Windows, macOS or Linux](/docs/install), or the engine run from source.
- The model's username, for example `modelname` from `https://chaturbate.com/modelname/`.
- Enough disk space: a long show at 1080p can take several gigabytes.

## Step by step

1. Open the **Live** view and choose **Add model**.
2. Paste the room URL or just the username and pick **Chaturbate** as the platform. You can also
   paste the link into a model search box to filter this exact model on Chaturbate.
3. Leave the model enabled. The app shows *offline*, *live* or *recording* next to the name.
4. When the model goes public, recording starts on its own and the card shows the elapsed time
   and the current bitrate.
5. When the show ends, the fragments are merged into an MP4 in your recordings folder and the
   video appears in the **Library**.

You can also start a recording by hand from the model's menu, and pause watching a single model
without removing it.

## How recording works on Chaturbate

Chaturbate serves an HLS playlist (`m3u8`) that is only valid while the room is public. The engine:

- asks the public room API for the current stream URL;
- writes the segments to a temporary folder as they arrive;
- merges them at the end, either remuxing without re-encoding or re-encoding with the GPU.

Because the stream URL is **single-use**, the app requests a fresh one for the **Live viewer**, so
watching a room in the grid does not break an ongoing recording.

:::note
Chaturbate rate-limits its API. Checking models too often returns HTTP 429, so the engine spaces
the checks and keeps going; a busy check does not mark the model as offline.
:::

## What cannot be recorded

- **Private shows, group shows and ticket shows.** The recorder only handles public rooms.
- **Password-protected or geo-blocked rooms.**
- **Deleted or renamed accounts.**

This is deliberate: StreamRecorder records what the platform publishes publicly.

## Quality and size

If the room offers several HLS variants, the quality selector in the live viewer lets you pick
one per tile, or leave it on **Auto**. For recordings, the engine takes the best variant the
platform offers, and **Settings → Final video** decides whether the result is remuxed (fast, same
quality) or re-encoded with the GPU (smaller, with CPU fallback if no GPU encoder is available).

## FAQ

**Does it record the chat?** No. Only the video and audio of the stream.

**Can it record several models at once?** Yes. The number of simultaneous recordings is set in
**Settings → Recording**; each model has its own priority so the important ones start first.

**What happens if the connection drops?** The engine keeps the session and reconnects. You get one
file per session, not one per interruption.

**Where are the files saved?** In the recordings folder from `config.yaml`, grouped by model and
date. You can change it in **Settings → Paths**.

## Related

- [Add and manage models](/docs/models)
- [Recording settings](/docs/recording)
- [Rendering and GPU encoding](/docs/rendering)
- [Record a Stripchat stream](/docs/record-stripchat) · [AmateurTV](/docs/record-amateurtv) · [CamSoda](/docs/record-camsoda)

:::note
Record only content you are allowed to keep. Respect the platform terms and the law in your
country.
:::
