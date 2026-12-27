# Code signing

## Release checksums (GPG)

Every published release includes `SHA256SUMS` and its detached OpenPGP signature
`SHA256SUMS.asc`. They are generated from the release assets by `scripts/release_checksums.py`:

- the `Sumas y firma` workflow runs when a release is published;
- the `Paquete Arch` and `Firmar macOS` workflows regenerate them after uploading their assets.

Add the private OpenPGP key of `StreamRecorderApp <StreamRecorderApp@users.noreply.github.com>` as
the repository secret `GPG_PRIVATE_KEY`. The public key is `packaging/keys/StreamRecorderApp.asc`.
To regenerate the files manually:

```bash
GPG_PRIVATE_KEY="$(cat key.asc)" GH_TOKEN=... python3 scripts/release_checksums.py --tag 0.14.7
```

## Platform signing

The release builds are not signed today. This folder collects what each platform needs so the
moment the accounts exist the pipeline can be switched on without redesigning it.

| Platform | Mechanism | Status | Needs |
| --- | --- | --- | --- |
| macOS | Developer ID + notarization | Workflow ready, secrets missing | Apple Developer Program (99 USD/year) |
| Windows | Authenticode via SignPath | Procedure prepared | SignPath Foundation approval (free for OSS) |
| Linux | None | Not needed | Package repositories sign their own metadata |

## macOS

The workflow already exports the variables Tauri reads. Nothing runs while the secrets are
empty, so unsigned builds keep working. To enable signing:

1. Join the Apple Developer Program and create a **Developer ID Application** certificate.
2. Export it as a `.p12` with a password.
3. Base64 it as a single line:
   ```bash
   openssl base64 -A -in DeveloperID.p12 -o certificate.txt
   ```
4. Create an **app-specific password** for the Apple ID at <https://appleid.apple.com>.
5. Add these repository secrets (Settings → Secrets and variables → Actions):

   | Secret | Value |
   | --- | --- |
   | `APPLE_CERTIFICATE` | contents of `certificate.txt` |
   | `APPLE_CERTIFICATE_PASSWORD` | password of the `.p12` |
   | `APPLE_SIGNING_IDENTITY` | `Developer ID Application: Your Name (TEAMID)` |
   | `APPLE_ID` | Apple ID email |
   | `APPLE_PASSWORD` | app-specific password, not the account password |
   | `APPLE_TEAM_ID` | 10-character team identifier |

6. The next tagged build signs the app and notarizes the `.dmg`. Verify on a Mac:

   ```bash
   spctl -a -vvv -t install /Applications/StreamRecorder.app
   codesign --verify --deep --strict --verbose=2 /Applications/StreamRecorder.app
   ```

Until then the install guide tells users to remove the quarantine flag, and macOS keeps showing
the "cannot be verified" warning.

## Windows

Windows needs Authenticode, and it has to be applied **while the installer is bundled**. Signing
after the release is published would invalidate the minisign signature inside `latest.json`, and
the in-app updater would reject the file.

[SignPath Foundation](https://signpath.org/) signs open-source projects for free once approved.
The flow is:

1. Apply to the Foundation with the repository URL and a short description of the project.
2. After approval, create a project, an artifact configuration for the `.exe` installer and a
   signing policy (for example `release-signing`).
3. Install the SignPath GitHub App on the repository and add `SIGNPATH_API_TOKEN` and
   `SIGNPATH_ORGANIZATION_ID` as repository secrets.
4. Wire the signing into Tauri's bundling step with `bundle.windows.signCommand`, so the
   executable is signed before Tauri writes `latest.json`. The exact command comes with the
   SignPath plan; it is the only Windows-specific change left.

Do not add a signing step that runs after `tauri-action`; it would break automatic updates.

## Verifying a Windows signature

```powershell
Get-AuthenticodeSignature .\StreamRecorder_0.10.12_x64-setup.exe | Format-List
```

`Status` should be `Valid` and `SignerCertificate.Subject` should name the project or the
foundation that issues the certificate.
