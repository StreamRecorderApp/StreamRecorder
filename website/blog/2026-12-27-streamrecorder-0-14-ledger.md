---
title: 'StreamRecorder 0.14: the Ledger redesign'
description: 'A graphite and amber workspace with new Overview, Viewer, Models, Activity and Schedule sections, nine live cameras, model search by link and full English and Spanish support.'
date: 2026-12-27T12:00:00+01:00
slug: streamrecorder-0-14-ledger
authors:
  - streamrecorder
tags: [release, redesign, live viewer, languages]
---

StreamRecorder **0.14** is out, and it is the biggest interface change so far. The new **Ledger**
workspace replaces the old single-pile layout with a graphite and amber interface built around
the things you check every day: what is recording, what is live, what is waiting to render and
what is already in the library.

`0.14.4` is the final release of this redesign and includes all the fixes from the 0.14 line.

<!-- truncate -->

## A workspace instead of a settings panel

The navigation is grouped into three areas:

- **Workspace:** Overview, Live, Viewer, Models and Library.
- **Production:** Rendering, Activity, Schedule and Stats.
- **Bottom:** System and Settings.

**Overview** puts active recordings, render progress, models, free space and library totals in
one place, with live streams, the render queue and recent renders below. **Models** adds compact
cards grouped by platform with state and platform filters, A–Z/Z–A sorting and link search.
**Activity** shows the live engine event feed and finished renders, while **Schedule** edits the
recording window on a 24-hour timeline.

**Live** now switches between the classic thumbnail cards and a compact **Table** view with state,
recording details, last recorded video and multi-selection. The Library keeps all its views and
filters, including the new **Unseen** view.

## Three themes and two layouts

Settings → **Appearance** lets you pick **OLED** (pure black), **Dark** (graphite) or **Light**,
move the main tabs to a **vertical sidebar** or **horizontal top bar**, and choose which corner
shows notifications. The theme buttons in the top bar switch themes instantly without opening
Settings.

## The live viewer moves to its own section

The multi-camera viewer has its own **Viewer** section with a camera picker, search and close
buttons on every tile and tab. It handles up to **nine streams** at once, keeps saved camera sets,
lets you drag tiles to reorder them and keeps separate video/audio playlists in sync. The 0.14
line also fixed Chaturbate audio drift: the viewer prefers hls.js whenever Media Source
Extensions are available instead of relying on the native player.

## Paste a room link to find a model

Issue #20 is implemented in **0.14.4**: paste a room link from Chaturbate, Stripchat, AmateurTV
or CamSoda into any model search box and it filters that exact model on that platform, even when
the same username exists elsewhere. It works in Live, Models, Viewer, Stats, Library and the
`Ctrl+K` command palette, with or without `https://`, trailing slashes, language subdomains or
`/es/...` paths.

## English and Spanish, all the way down

The interface, engine logs, notifications, tray menu and update notes now follow the chosen
language. Engine catalogs live in `core/locales/*.json` and are loaded automatically, while the
app language registry drives dates, numbers and labels. Update notes can be shown in the app's
language, and the GitHub release page now has an English/Español language selector.

## Recording and rendering fixes

The 0.14 releases also brought reliability fixes:

- Session timestamps now honour the timezone offset in the filename when merging clips.
- Stopping watching closes pending merge chains immediately instead of waiting for the window.
- The Rendering page lists which videos are waiting to merge and how long is left, and marks
  videos merged from several parts.
- Orphan temporary folders are removed after a successful render.
- Startup logs use the saved/system language from the very first line.

## Get it

Download **0.14.4** from
[GitHub Releases](https://github.com/StreamRecorderApp/StreamRecorder/releases/latest) for
Windows, macOS (Apple Silicon) or Linux, or read the [install guide](/docs/install). The new
[workspace guide](/docs/workspace) covers every section, theme and language option.
