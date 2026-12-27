---
title: How to record a Stripchat stream
sidebar_position: 2
slug: /record-stripchat
description: Record a Stripchat stream automatically with StreamRecorder. Add the room once and get one MP4 per public show, with quality selection and automatic reconnection.
keywords:
  - record stripchat
  - stripchat recorder
  - stripchat stream recorder
  - stripchat recording software
  - stripchat download
---

# How to record a Stripchat stream

StreamRecorder follows the Stripchat rooms you add and records them automatically while they are
**live and public**. There is no command to run and no URL to refresh: the app checks the room in
the background and starts when the show does.

Each show is saved as **one MP4 file with video and audio**.

## What you need

- The desktop app for [Windows, macOS or Linux](/docs/install), or the engine run from source.
- The model's username: from `https://stripchat.com/modelname/` that is `modelname`.
- Free space for the recordings. A long 1080p show can take several gigabytes.

## Step by step

1. Open **Live** and choose **Add model**.
2. Paste the room URL or the username; the platform is detected, or pick **Stripchat** by hand.
   You can also paste the link into a model search box to filter this exact model on Stripchat.
3. Leave the model enabled and wait. The card shows *offline*, *live* or *recording*.
4. When the room goes public, the recording starts and the card shows the elapsed time.
5. When the show ends, the fragments are merged into the recordings folder and the video shows up
   in the **Library**, ready to play.

## Room URLs and language prefixes

Stripchat serves localized sites, so the same room can appear as `stripchat.com/modelname` or as
`es.stripchat.com/modelname`, `de.stripchat.com/modelname` and so on.

Both forms work: the engine reads the public room page and accepts URLs with a language prefix,
with or without a trailing slash. If you paste the full URL, it normalizes it to the username.

## How recording works on Stripchat

The engine loads the public room page and extracts the HLS playlist from it. From there:

- segments are written to a temporary folder while they arrive;
- the quality is the best one the platform offers, or a specific variant if you chose one;
- at the end everything is merged into an MP4, remuxed or re-encoded with the GPU depending on
  your settings.

While a recording is running you can open the same room in the **Live viewer**: it asks for its own
stream URL, so the grid does not interfere with the file being written.

## What cannot be recorded

- **Private, group and ticket shows.** Only public rooms are recorded.
- **Password-protected or geo-blocked rooms.**
- **Rooms that no longer exist or changed their username.**

## Quality and storage

When the room publishes several HLS variants, the **Live viewer** lets you choose one per tile or
leave it on **Auto**. Recordings take the best variant by default.

To keep the files smaller, enable GPU re-encoding in **Settings → Final video** (NVENC, AMF, Quick
Sync, VA-API or VideoToolbox, with CPU fallback) or set a bitrate cap. The **Library** shows the
size of each file and can clean up old ones automatically.

## FAQ

**Does it work with the language-prefixed URL?** Yes, `stripchat.com/user` and
`es.stripchat.com/user` are both accepted.

**Can it record more than one model at once?** Yes, up to the limit in
**Settings → Recording**, with a priority per model.

**What if the stream stalls?** The engine reconnects and continues the same session, so you get
one file instead of many short ones.

**Do I need an account?** No. The app reads the public room the same way a browser does.

## Related

- [Add and manage models](/docs/models)
- [Recording settings](/docs/recording)
- [Live viewer](/docs/live-viewer)
- [Record a Chaturbate stream](/docs/record-chaturbate) · [AmateurTV](/docs/record-amateurtv) · [CamSoda](/docs/record-camsoda)

:::note
Record only content you are allowed to keep. Respect the platform terms and the law in your
country.
:::
