---
title: Verify downloads
sidebar_position: 10
description: Check that a StreamRecorder release asset is authentic with the project's signing key.
---

# Verify downloads

From release `0.10.13`, every release includes two extra files:

| File | What it is |
| --- | --- |
| `SHA256SUMS` | The SHA-256 of each downloadable asset, one per line |
| `SHA256SUMS.asc` | The detached OpenPGP signature of `SHA256SUMS` |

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

- **Windows** may still show the SmartScreen warning ("Windows protected your PC") because the
  installers are not code-signed yet. Use *More info → Run anyway*.
- **macOS** may say the app is from an unidentified developer (Gatekeeper) because it is not
  notarized with an Apple Developer certificate. Right-click the app → *Open* the first time.
- The in-app updater uses its own separate signature (minisign), which the app verifies
  automatically before installing an update.
