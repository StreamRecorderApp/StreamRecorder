---
title: How to record a CamSoda stream
sidebar_position: 4
slug: /record-camsoda
description: Record a CamSoda stream with StreamRecorder. Add the room once and the app records public shows as MP4, with automatic reconnection and a built-in library.
keywords:
  - record camsoda
  - camsoda recorder
  - camsoda stream recorder
  - camsoda recording software
  - camsoda download
---

# How to record a CamSoda stream

StreamRecorder watches CamSoda rooms and records them automatically while they are **live and
public**. Recording reads the public room page and its embedded state with a browser TLS
fingerprint, so the same room works for the recorder and for the **Live viewer** at the same time.

The output is **one MP4 per session**, with video and audio.

## What you need

- The desktop app for [Windows, macOS or Linux](/docs/install), or the engine run from source.
- The model's username: from `https://www.camsoda.com/modelname` that is `modelname`.
- Free disk space for the recordings.

## Step by step

1. Open **Live** and choose **Add model**.
2. Paste the room URL or the username and pick **CamSoda** as the platform. You can also paste
   the link into a model search box to filter this exact model on CamSoda.
3. Leave the model enabled. The card shows *offline*, *live* or *recording*.
4. When the room goes public, the recording starts on its own.
5. When the show ends, the fragments are merged and the video appears in the **Library**.

## How recording works on CamSoda

The engine reads the public room page and its embedded `__PRELOADED_STATE__` JSON for the room
state. If the room is public, the state provides the edge server, the stream name and a **token**.
The recorder builds the stream URL from those parts and writes the segments to a temporary folder.
Media requests use a browser TLS fingerprint because CamSoda's CDN rejects script clients with
HTTP 403.

When the token expires or the connection drops, the engine asks for a new one and continues the
same session, so you get one file per show.

The public profile page also lists the model's CamSoda posts. When **Download model posts
automatically** is enabled in Settings, approved photos and videos with no token price and no fan
club access are saved with the profile photo; paid, preview-only and fan-club posts are skipped.

## When CamSoda blocks the request

CamSoda sits behind Cloudflare and sometimes answers even a browser-like request with **HTTP 403**
or a challenge page. In that case the app marks the room as *not recordable* and explains it on
the card, instead of pretending it is offline or writing a broken file. Private shows are reported
separately, and an offline room is not marked as blocked.

If a room starts working again later, the app clears the warning by itself on the next check.

## What cannot be recorded

- **Private, group and ticket shows.** Only public rooms are recorded.
- **Rooms protected by a password or geo-blocked.**
- **Rooms the platform refuses to describe to an automated client** (the 403 case above).

## Quality and size

CamSoda sends a single stream per room; the quality is what the model is broadcasting. To reduce
the size of the files, enable GPU re-encoding in **Settings → Final video** (NVENC, AMF, Quick Sync,
VA-API or VideoToolbox, with CPU fallback). Remuxing keeps the original quality and is much
faster.

The **Library** shows each file's size and can delete old recordings automatically after a number
of days.

## FAQ

**Does it need an account?** No.

**Can it record several rooms at once?** Yes, up to the limit in **Settings → Recording**, with a
priority per model.

**Why does a room show "not recordable"?** Almost always the Cloudflare 403 or challenge described
above. The app retries on its own.

**Does the live viewer work?** Yes, with sound, and it does not interrupt a running recording.

## Related

- [Add and manage models](/docs/models)
- [Recording settings](/docs/recording)
- [Library](/docs/library)
- [Record a Chaturbate stream](/docs/record-chaturbate) · [Stripchat](/docs/record-stripchat) · [AmateurTV](/docs/record-amateurtv)

:::note
Record only content you are allowed to keep. Respect the platform terms and the law in your
country.
:::
