---
title: How to record an AmateurTV stream
sidebar_position: 3
slug: /record-amateurtv
description: Record an AmateurTV (amateur.tv) stream with StreamRecorder, including encrypted HLS and EasyStream rooms, with automatic reconnection and one file per session.
keywords:
  - record amateurtv
  - amateurtv recorder
  - amateur.tv recorder
  - amateurtv stream recorder
  - amateurtv download
  - easystream recorder
---

# How to record an AmateurTV stream

StreamRecorder records [amateur.tv](https://www.amateur.tv) rooms automatically while they are
**live and public**. AmateurTV is the most unusual of the supported platforms: the streams are
encrypted and some rooms do not publish a normal HLS playlist, so the engine handles both cases.

The result is still **one MP4 per session**, with video and audio. If the model changes the
resolution in the middle of a show, each resolution ends up in its own MP4 (the parts with the
same resolution are joined).

## What you need

- The desktop app for [Windows, macOS or Linux](/docs/install), or the engine run from source.
- The room name: from `https://www.amateur.tv/modelname` that is `modelname`.
- Disk space for the recordings.

## Step by step

1. Open **Live** and choose **Add model**.
2. Paste the room URL or the name and pick **AmateurTV** as the platform. You can also paste the
   link into a model search box to filter this exact model on AmateurTV.
3. Leave the model enabled. The card shows *offline*, *live* or *recording*.
4. Recording starts on its own when the room goes public.
5. When the show ends, the fragments are merged and the video appears in the **Library**.

## The two kind of AmateurTV rooms

AmateurTV does not use one protocol for every room, and the engine deals with both.

### Public HLS with SAMPLE-AES

Most rooms publish an HLS playlist whose segments are encrypted with **SAMPLE-AES**. The catch is
that AmateurTV publishes the decryption key right next to the playlist, in the clear. The engine
downloads that key, keeps it with the session, and lets ffmpeg decrypt while it merges, so the
final MP4 is normal, unencrypted video.

### EasyStream rooms

Some rooms (`easystream` subdomains) do **not** publish a recordable HLS playlist at all. Their
video arrives over a **WebSocket** as fragmented MP4 with ClearKey. The engine has a native client
for that protocol and records those rooms too; internally they are stored as
`easystream://<sub>/<user>`.

You do not have to know which kind a room is: add it the same way and the engine picks the right
path.

## Continuous recordings

An AmateurTV stream is a single fMP4 that never "ends", so the recorder numbers fragments as they
arrive. If the connection stops sending data (the room freezes, the network drops, the token
expires), the engine **reconnects into the same session** instead of closing the file:

- it requests the playlist again and keeps appending;
- a real format change (another layer or resolution) opens a new **part** in the same session;
  parts with the same resolution are joined into one file at the end.

That is what prevents the "a new video every few minutes" problem. A two-hour show should give you
one two-hour file, not thirty small ones.

## What cannot be recorded

- **Private and group shows.** Only public rooms are recorded.
- **Rooms that encrypt without publishing a usable key.** The app then reports that the room is
  live but not recordable, instead of silently producing a broken file.
- **Password-protected or geo-blocked rooms.**

:::tip
The old `amateurtv.com` domain no longer works; the engine uses `amateur.tv`, the current site.
:::

## Quality and size

AmateurTV publishes one main variant per room, so the quality is whatever the model is sending.
You can re-encode with the GPU in **Settings → Final video** to save space, or keep the original
stream remuxed with no quality loss.

## FAQ

**Is the video encrypted after recording?** No. The key is downloaded during the session and the
MP4 you get plays in any player.

**Why did it create several files?** Only if the stream really changed resolution mid-show. A new
layer or resolution is recorded as a part of the same session; parts with the same resolution are
joined into one MP4, and a real resolution change is saved as one video per resolution.

**Does the live viewer work with these rooms?** Yes, including the EasyStream ones.

**Does it work without ffmpeg?** No. The engine uses ffmpeg to merge and decrypt.

## Related

- [Recording settings](/docs/recording)
- [Rendering and GPU encoding](/docs/rendering)
- [Troubleshooting](/docs/troubleshooting)
- [Record a Chaturbate stream](/docs/record-chaturbate) · [Stripchat](/docs/record-stripchat) · [CamSoda](/docs/record-camsoda)

:::note
Record only content you are allowed to keep. Respect the platform terms and the law in your
country.
:::
