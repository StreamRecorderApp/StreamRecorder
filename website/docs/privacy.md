---
title: Privacy
sidebar_position: 11
description: What StreamRecorder and this website do (and do not) collect.
---

# Privacy and data flow

## Short version

- **The app has no telemetry, no account and no cloud service.** It does not send usage data,
  analytics or crash reports to StreamRecorderApp.
- **This documentation website uses cookieless GoatCounter analytics.** That is separate from the
  desktop app and is described below.

## The app

StreamRecorder runs on your machine. What leaves it, and why:

| Destination | When | Data sent |
| --- | --- | --- |
| Supported streaming platforms (Chaturbate, Stripchat, AmateurTV, CamSoda) | Watching enabled, or when you open a live stream or public profile | Normal HTTPS requests for public pages, room status, playlists, segments, profile photos and public profile fields |
| Public photo/video hosts | When you view a public profile or cover | Normal HTTPS request for that public asset |
| GitHub Releases | Update check or in-app update | A normal HTTPS request; no account or personal data is added by the app |
| Webhook URL or proxy you configure | Only if you enabled it in Settings | The configured payload or proxied traffic |

Everything else stays in your local data folder:

- **Models and settings:** `models.db`, `config.yaml`, library metadata JSON files and app state.
- **Recordings:** MP4 files in the folder you choose.
- **Logs:** local Activity/System log lines; check them before posting to issues.
- **Public profile cache:** public profile fields (including real name and birth date when the
  platform publishes them), public photos and video covers. You can clear it with the app's data
  folder or by deleting the cache files.
- **Authentication:** the local engine token is stored locally. The local API listens on
  `127.0.0.1` and rejects foreign `Origin` headers; if you self-host with Docker and expose the
  panel, protect it as described in [Open source and self-hosted](/docs/self-hosted).

The app records **public rooms only** and has no private-room proxy, paid-show bypass or DRM
circumvention. Recordings can contain personal data of third parties: you are responsible for
how you store, share or publish them, and for following platform terms and local law. See
[Responsible recording](/docs/responsible-use).

## This documentation website

The documentation site is hosted on GitHub Pages. It uses
[GoatCounter](https://www.goatcounter.com/), a privacy-friendly analytics service:

- no cookies and no fingerprinting;
- aggregated page views, referrers and optional download events, without storing IP addresses;
- the data is not sold or shared.

GitHub may keep technical logs (such as IP addresses) as described in
[GitHub's privacy statement](https://docs.github.com/site-policy/privacy-policies/github-general-privacy-statement).

The docs site also embeds a small client script that records a download event when you follow a
GitHub Releases link, attributed to a UTM campaign parameter if present. It does not read or
store personal data.

## Contact

Questions or requests about data: open an issue at
[github.com/StreamRecorderApp/StreamRecorder](https://github.com/StreamRecorderApp/StreamRecorder/issues)
or see [About and contact](/docs/about).
