---
title: Updates
sidebar_position: 10
description: Stable and beta channels, signed updates and platform-specific behaviour.
---

# Updates

StreamRecorder updates itself from inside the app. The **System** view shows the installed
version, the latest available version and a button to download and install it.

## Checking for updates

1. Open **System**.
2. The app checks the latest published release and shows one of:
   - **Up to date**;
   - **New version** with the version number;
   - **Downloading…** with a percentage;
   - **Ready to install** with a **Restart now** button.
3. Press **Check for updates** to force a check.

When a new version is found on startup, or when you press **Update** in **System**, the app opens
a window with the rendered release notes and an **Update now** button. You can close it with
**Later**, the close button, `Esc` or by clicking outside; a dismissed version is not opened
automatically again, while the update stays available in **System** with a small dot on the
System entry. The notes are shown in the app's selected language (English or Spanish).

The engine serves the update manifest at:

```text
/api/updates/latest.json
```

The manifest and the signatures are produced by the build workflow. The app verifies the
signature before installing.

## Channels

Choose the channel in **Settings → General → Update channel**.

| Channel | What it offers |
| --- | --- |
| **Stable** | The latest final release. |
| **Beta** | The latest pre-release, including test builds. |

Releases with a hyphen in the tag (for example `0.10.0-beta.1`) are marked as pre-releases. The
stable channel ignores them; the beta channel offers them.

Changing the channel does not downgrade an installed version. It only changes what future checks
offer.

## What happens during an update

1. The app downloads the new package in the background.
2. The signature is verified.
3. The app asks to restart.
4. On restart, the installer replaces the program files.
5. Your data folder, settings, models and recordings are kept.

On Windows the app may need to close the engine before replacing `StreamRecorderEngine.exe`. The
app handles this automatically. If an antivirus blocks the replacement, close the app, run the
installer manually from the release page, and reopen it.

## Linux

- **AppImage** updates itself.
- **`.deb`** and **`.rpm`** packages are not replaced in place. Download the new package and
  reinstall it with your package manager.

Your data folder is not touched by either method.

## Manual update

If the in-app update fails:

1. Download the installer for your system from
   [GitHub Releases](https://github.com/StreamRecorderApp/StreamRecorder/releases/latest).
2. Close StreamRecorder completely, including the tray icon.
3. Run the installer.
4. Open the app and confirm the version in **System**.

Your configuration and recordings remain in the data folder.

## For maintainers

The build workflow (`.github/workflows/build.yml`) runs on every push to `main` or `dev` and
produces installers as artifacts. A pushed tag creates a release:

- a tag with a hyphen (`0.10.0-beta.1`) creates a **pre-release**;
- a plain tag (`0.10.0`) creates a **stable release**.

Before publishing, keep the version in sync in:

- `app/package.json`
- `app/package-lock.json` (two places)
- `app/src-tauri/tauri.conf.json`

Release notes can be written in English and Spanish (the GitHub release page uses a language
selector and the app picks the matching notes). The private signing key is stored as the
`TAURI_SIGNING_PRIVATE_KEY` secret. The public key is in the Tauri configuration.

## Troubleshooting

### “Update available” never appears

- Check that the app can reach GitHub.
- Try **Check for updates** in **System**.
- Switch between Stable and Beta and check again.
- Confirm the installed version is lower than the latest release.

### The download finishes but the install fails

- Close the app and the tray icon, then run the installer manually.
- On Windows, check antivirus quarantine.
- On Linux, use the package for your distribution instead of the AppImage.

### The app says the signature is invalid

Do not install that file. Download it again from the official release page. If the problem
persists, open an issue with the version, operating system and the log.
