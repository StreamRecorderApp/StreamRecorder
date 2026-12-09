---
title: 'StreamRecorder 0.10.12: arrange the live viewer'
description: Drag the tiles to choose your own camera order, see when a stream stops instead of a frozen frame, and a batch of engine hardening.
date: 2026-12-09T15:00:00+01:00
slug: streamrecorder-0-10-12
authors:
  - streamrecorder
tags: [release, live viewer, security]
---

The live viewer now lets you decide where each camera goes. Drag a tile onto another one and
they swap places; the tabs below follow the same order and keep their 1-4 numbers, so the
keyboard shortcuts always match the grid. Dragging works from anywhere on the tile, and the
videos keep playing while they move because only their visual position changes.

<!-- truncate -->

## When a stream stops

A tile used to keep showing the last frame when the model went private, disconnected or the
network dropped. Now it says what happened over that frozen image and offers **Retry**. The
tile also retries on its own with a fresh link, and if the recording restarted with a new
session name the tile follows the new session instead of staying on the old one.

Fix `0.10.11` is included as well: the in-app updater can read the release manifest again, so
**Check for updates** no longer fails with “Could not fetch a valid release JSON”.

## A hardened engine

Since `0.10.8` the engine requires a per-process token on every API and library request, so
other local programs and websites cannot drive the recorder through `127.0.0.1`. Model names
are validated before they become file or folder names, automatic cleanup re-checks every video
before deleting it, the live proxy refuses destinations on the local network, and the
configuration file is written atomically.

## Get it

Download `0.10.12` from [GitHub Releases](https://github.com/StreamRecorderApp/StreamRecorder/releases/latest)
for Windows, macOS (Apple Silicon) or Linux, or read the [install guide](/docs/install). On Arch
Linux the release also carries a `streamrecorder-bin` package ready for `sudo pacman -U`. The
[live viewer documentation](/docs/live-viewer) covers the new arrangement and the retry
behaviour.
