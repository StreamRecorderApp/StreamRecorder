---
title: Platform support status
sidebar_position: 6
slug: /platform-status
description: Current support matrix and last review date for Chaturbate, Stripchat, AmateurTV and CamSoda in StreamRecorderApp.
---

# Platform support status

This table records what the StreamRecorderApp adapters are documented and tested to support,
checked against the repository and public platform pages on **1 January 2027**. Platforms
change their APIs without notice: this is a transparency record, not a guarantee that every room
will record at every moment.

| Platform | Public recording | Live viewer | Known limits | Guide |
| --- | --- | --- | --- | --- |
| Chaturbate | Yes | Yes, with separate audio | Rate limits (HTTP 429), one-use stream links, strict TLS fingerprint checks | [Chaturbate guide](/docs/record-chaturbate) |
| Stripchat | Yes | Yes | Localized URLs; some rooms use tokens that expire and reconnect | [Stripchat guide](/docs/record-stripchat) |
| AmateurTV | Yes | Yes | Public SAMPLE-AES and EasyStream rooms; ffmpeg handles HLS capture and decryption | [AmateurTV guide](/docs/record-amateurtv) |
| CamSoda | Yes | Yes | Strict TLS fingerprint checks; room page can answer 403 or challenge | [CamSoda guide](/docs/record-camsoda) |

## What is never supported

Private, password-protected, ticket, spy, geo-blocked, deleted or paid rooms are out of scope.
The app does not bypass DRM, accounts or payment, and provides no private-room proxy.

## Last verified

- Website content and platform terms links reviewed: **29 December 2026**.
- HTTP 403/410 and continuity-gap guidance reviewed: **29 December 2026**.
- If a platform changes, check [Troubleshooting](/docs/troubleshooting), the
  [HTTP 403/410 guide](/docs/guides/http-403-410) and
  [GitHub Issues](https://github.com/StreamRecorderApp/StreamRecorder/issues) before assuming a
  new bug.

## Responsible use

Public access is not permission to record. See
[Responsible recording](/docs/responsible-use) for the 18+ notice, creator rights and links to the
official platform terms.
