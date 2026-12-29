---
title: "StreamRecorderApp vs VodLabs Recorder"
sidebar_position: 3
slug: /compare/streamrecorder-vs-vodlabs
description: Compare VodLabs Recorder, a source-available tool with cloud liveness checks, with StreamRecorderApp, a fully local GPL-3.0 recorder.
---

# StreamRecorderApp vs VodLabs Recorder

VodLabs Recorder and StreamRecorderApp both target people who want a free, public-only alternative
to subscription cam recorders. The key difference is where the work and data live.

| | **StreamRecorderApp** | **VodLabs Recorder** |
| --- | --- | --- |
| License | GPL-3.0 (open source) | Source-available under PolyForm Noncommercial 1.0.0 |
| Platforms | Chaturbate, Stripchat, AmateurTV, CamSoda | 56 platforms, including 21 cam sites (not AmateurTV or Stripchat VR, as of 29 Dec 2026) |
| Live detection | Local checks from your machine | Requires a cloud liveness service; your IP is also used for shared checks |
| Privacy | No account, no cloud, no telemetry in the app | Shares a client ID, followed-streamer list and IP with its service |
| Private rooms | Not supported | Public-only |
| Desktop and CLI | Desktop apps (Windows, macOS, Linux) plus self-hosted Docker engine | Desktop apps, CLI and Docker |
| Price | Free | Free |
| Language | English and Spanish | English-first |

## How to choose

- Pick **VodLabs Recorder** if you want its broader catalog of general platforms and accept its
  cloud liveness dependency and noncommercial license.
- Pick **StreamRecorderApp** if you want everything to stay on your machine with no cloud check,
  true open-source flexibility under GPL-3.0, and deeper support for AmateurTV and the four
  supported cam platforms.

Neither project supports private-room proxies or paid-show access. See
[Responsible recording](/docs/responsible-use).

## Sources

- VodLabs: [website](https://vodlabs.io/), [privacy](https://vodlabs.io/privacy),
  [license](https://raw.githubusercontent.com/vodlabs-io/recorder/main/LICENSE) (reviewed 29 December 2026).
- StreamRecorderApp: this site and [GitHub](https://github.com/StreamRecorderApp/StreamRecorder).
