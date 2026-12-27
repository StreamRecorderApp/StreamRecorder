---
title: Workspace and interface
sidebar_position: 4
description: "Tour the Ledger interface: sections, themes, search, the command palette and languages."
---

# Workspace and interface

Version 0.14 introduced the **Ledger** interface: a graphite and amber workspace designed to stay
open all day. This page covers the main sections, the appearance options, search and languages.

## The main sections

The navigation is split into three groups:

| Group | Sections |
| --- | --- |
| Workspace | **Overview**, **Live**, **Viewer**, **Models**, **Library** |
| Production | **Rendering**, **Activity**, **Schedule**, **Stats** |
| Bottom | **System**, **Settings** |

| Section | What it is for |
| --- | --- |
| **Overview** | At-a-glance cards for active recordings, render progress, models, free space and library totals, plus live streams, the render queue and recent renders. |
| **Live** | Watch state, search, Add model, import/export and the model list in either **Thumbnails** or compact **Table** view. |
| **Viewer** | The multi-camera grid, with a live-room picker, search, saved camera sets and per-tile controls. See [Live viewer](/docs/live-viewer). |
| **Models** | Compact model cards grouped by platform, filters by state and platform, A–Z or Z–A sorting, search and link search. |
| **Library** | Recordings, playlists, favorites, junk scan, clips, tags and stats. See [Library and stats](/docs/library). |
| **Rendering** | Active captures and renders, the merge queue, finished renders and temporary file recovery. |
| **Activity** | The live engine event feed with level filters and search, a session summary and the list of finished renders. |
| **Schedule** | Enable the recording window, edit start and end times on a 24-hour timeline and see whether recording is allowed now. |
| **Stats** | Time recorded per hour and weekday and the models with the most hours. |
| **System** | Engine connection and state, render queue, disk space, restart engine, update status and the full log. |
| **Settings** | Appearance, language, recording, final video, notifications, network, cleanup and paths. |

Opening a model's profile opens its page with public profile data, galleries, automatic tags,
per-model settings and its recordings.

## Top bar

- **Search** opens the command palette (`Ctrl+K`).
- The **Watching / Watching stopped** pill starts and stops watching. Stopping watching lets active
  captures close cleanly while renders keep working.
- The **theme buttons** switch quickly between OLED, Dark and Light.
- The **bell** lets you pick the notification corner and opens appearance settings.

## Appearance

These options live in **Settings → Appearance** and are saved on this device:

| Option | Choices |
| --- | --- |
| Theme | **OLED** (pure black), **Dark** (graphite) or **Light**. |
| Tab position | **Vertical sidebar** on the left or **Horizontal tabs** across the top. |
| Notification corner | Top left, top right, bottom left or bottom right. |

They apply immediately, without restarting the engine.

## Search and the command palette

Press `Ctrl+K` anywhere to search models, videos and commands. You can jump to a section, start or
stop watching, add a model, watch a live stream or continue a video from the keyboard.

### Search by pasting a room link

In the search box of **Live**, **Models**, **Viewer**, **Stats**, **Library** or the command
palette you can paste a room link from any supported platform. StreamRecorder extracts the user
and platform and filters that exact model:

```text
https://chaturbate.com/example_model/
https://stripchat.com/es/example_model
https://www.amateur.tv/example_model
https://www.camsoda.com/example_model
```

It works without `https://`, with or without a trailing slash, with language subdomains such as
`es.stripchat.com/example_model` and with language paths such as `/es/example_model`. If the same
username exists on another platform, only the platform in the link is shown.

## Languages

The app speaks **English and Spanish**. On first run it follows the system language: Spanish if
the system is in Spanish, English otherwise. Change it in **Settings → General → Language**.

The choice applies to:

- the desktop interface, dates and numbers;
- the engine logs and system notifications;
- the tray menu labels;
- the update notes shown when a new version is available.

The engine and the app start in the saved language even before the first view is drawn, so startup
logs and notifications do not switch languages after a restart or update.
