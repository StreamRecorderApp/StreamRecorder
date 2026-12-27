---
title: Verify downloads
sidebar_position: 10
description: Check that a StreamRecorder release asset is authentic when checksum or signature files are provided.
---

# Verify downloads

Releases that include the checksum and signature files publish two extra assets:

| File | What it is |
| --- | --- |
| `SHA256SUMS` | The SHA-256 of each downloadable asset, one per line |
| `SHA256SUMS.asc` | The detached OpenPGP signature of `SHA256SUMS` |

When those files are present on the release page, verify them as described below. If a release
does not include them, compare the SHA-256 shown on the release page or compute it locally with
`sha256sum` / `shasum -a 256`. The in-app updater always verifies its own minisign signature
automatically before installing.

The signing key belongs to `StreamRecorderApp <StreamRecorderApp@users.noreply.github.com>`:

```
FA5A 8BD2 4A6B 9F2B 53B2 31E6 4BF6 BA45 E719 8081
```

Its public key is in the repository at `packaging/keys/StreamRecorderApp.asc`, and you can also
fetch it from GitHub:

```bash
curl -LO https://raw.githubusercontent.com/StreamRecorderApp/StreamRecorder/main/packaging/keys/StreamRecorderApp.asc
```

## Check an asset

Download the asset you want, plus `SHA256SUMS` and `SHA256SUMS.asc` from the same release, into one
folder, then:

```bash
gpg --import StreamRecorderApp.asc
gpg --verify SHA256SUMS.asc SHA256SUMS
```

A good result says `Good signature from "StreamRecorderApp ..."`. Then compare the checksum:

```bash
# Linux
sha256sum -c SHA256SUMS --ignore-missing

# macOS
shasum -a 256 -c SHA256SUMS --ignore-missing
```

`OK` next to the file means it arrived intact. If the signature fails or the checksum does not
match, do not run the file: delete it and download it again.

## What this does not cover

The signature proves the file came from the project, not that the operating system will trust it:

- **Windows** builds are code-signed through SignPath Foundation, but SmartScreen may still warn
  for new releases. Choose *More info → Run anyway* if needed.
- **macOS** may say the app is from an unidentified developer (Gatekeeper) because it is not
  notarized with an Apple Developer certificate. Right-click the app → *Open* the first time, or
  remove the quarantine flag as shown in the [install guide](/docs/install#macos).
- The in-app updater uses its own separate signature (minisign), which the app verifies
  automatically before installing an update.
