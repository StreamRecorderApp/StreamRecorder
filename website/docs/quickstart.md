---
title: Quick start
sidebar_position: 3
description: Add a model, start watching, and find the first recording.
---

# Quick start

This is the shortest path from a fresh install to a finished MP4.

## 1. Open Overview or Live

The app opens on **Overview**, with the new Ledger workspace on the left (or across the top if you
switched to horizontal tabs). The top bar shows **Watching stopped** while watching is off. Do not
start it yet; add a model first.

## 2. Add a model

Open **Live** (or **Models**) and press **Add model**. You can either:

- paste the room URL, for example `https://chaturbate.com/example_model/`; or
- type the username and choose the platform from the selector.

The supported URL shapes are:

| Platform | Example |
| --- | --- |
| Chaturbate | `https://chaturbate.com/example_model/` |
| Stripchat | `https://stripchat.com/example_model` |
| AmateurTV | `https://www.amateur.tv/example_model` |
| CamSoda | `https://www.camsoda.com/example_model` |

Language prefixes such as `https://stripchat.com/es/example_model` and
`https://www.amateur.tv/es/example_model` are accepted too. You can also paste a room link into
the search box of Live, Models, Viewer, Stats, Library or the Ctrl+K palette to filter that exact
model on that platform. See [Workspace and interface](/docs/workspace#search-and-the-command-palette).

In **Live** the model appears in the grid or compact table with its platform, priority and
notification state; the list is grouped by platform by default. **Models** shows compact cards
grouped by platform with A–Z/Z–A sorting and filters by state and platform.

## 3. Choose what matters

Open the model menu to:

- **Pause** a model without deleting it.
- Set **high** or **low** priority. With a recording limit, high-priority models go first.
- Turn on **Notify me** to get a system notification when the model goes live.
- Choose **Add to focus mode** to record only this model for a while. The rest are skipped until
  you press **Back to all**.
- Open the model page and press **Watch live** to preview the stream in the **Viewer** section
  without stopping the recorder.

## 4. Start watching

Press **Watching stopped** in the top bar. It changes to **Watching** and the engine begins
checking the enabled models.

When a model goes live and is public, the row changes to **Recording**. **Overview** shows active
recordings and render progress at a glance, and **Rendering** shows the active session in detail.
**Schedule** lets you restrict new recordings to a time window.

Watching can be stopped at any time. Renders that are already queued keep working.

## 5. Wait for the render

When the stream ends, the engine joins the segments. The default mode is **Merge without
re-encoding**, which is fast and lossless.

The finished video appears in:

- **Rendering → Finished**, with its duration, size, codec and how long the render took. Videos
  merged from several parts are marked as such.
- **Activity**, alongside the latest engine events and finished renders.
- **Library**, where it can be played, favorited, tagged or added to a playlist.

The default file name looks like:

```text
example_model-Chaturbate-2026-12-07T21_14_08+01_00.mp4
```

With **One folder per model** enabled, it is stored under a folder named after the model.

## Run the engine without the app

If you prefer the command line:

```bash
pip install -r requirements.txt
cp config.example.yaml config.yaml
cp models.example.yaml models.yaml  # optional legacy import on first start
python engine.py --data-dir . --port 8085
```

Then open the desktop app pointed at the same data folder, or use the local API. See
[CLI and API](/docs/cli) for the endpoints.

## First-run checklist

- [ ] The recordings folder is on a disk with enough free space.
- [ ] The temporary folder is on a fast disk (SSD/NVMe is ideal).
- [ ] `ffmpeg` is found, or the bundled Windows build is in use.
- [ ] The check interval is reasonable for the number of models (30 seconds is a good start).
- [ ] A maximum number of simultaneous recordings is set if bandwidth or disk is limited.
- [ ] Notifications work (**Settings → Notifications & window → Test notification**).
- [ ] The update channel is **Stable** (**Settings → General**) unless you want test builds.

## Next steps

- [How to install StreamRecorder](/docs/guides/install-streamrecorder)
- [Record from the first segment](/docs/guides/record-from-first-segment)
- [Use the live viewer](/docs/guides/live-viewer)
- [Workspace and interface](/docs/workspace)
- [Models and platforms](/docs/models)
- [Recording behaviour](/docs/recording)
- [Rendering and codecs](/docs/rendering)
- [Settings reference](/docs/settings)
