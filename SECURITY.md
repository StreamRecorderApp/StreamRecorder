# Security policy

StreamRecorderApp maintains **StreamRecorder**, a local desktop app and headless engine for
recording public live streams. We welcome reports about security issues in our code, releases,
local API and documentation site.

## Supported versions

| Version | Supported |
| --- | --- |
| Latest stable release (currently 0.14.x) | Yes |
| Latest beta release (0.15.0-beta.x) | Yes, with fixes landing in the next beta |
| Older releases | No |

Always test against the latest release before reporting, and mention the exact version shown in
**System**.

## Reporting a vulnerability

**Do not open a public issue for a security problem.**

Use GitHub's private vulnerability reporting:

1. Open <https://github.com/StreamRecorderApp/StreamRecorder/security/advisories/new>.
2. Include:
   - affected version and operating system;
   - whether it affects the desktop app, engine, local HTTP API, Docker panel, release assets or
     the documentation website;
   - steps to reproduce, expected impact and any proof of concept;
   - relevant log lines with tokens, cookies and private room URLs removed.

If private reporting is unavailable, contact the maintainer through the
[StreamRecorderApp GitHub profile](https://github.com/StreamRecorderApp) without publishing
exploit details.

## What to expect

- We aim to acknowledge reports within a few days and confirm scope or ask for details.
- We will agree on a disclosure timeline with you before publishing a fix or advisory.
- There is no paid bug bounty. We credit reporters in the advisory unless you prefer otherwise.
- Please give us reasonable time to ship a release before public disclosure.

## In scope

- Code in this repository: Python engine, Tauri/Svelte app, local API, Docker setup and website.
- Release integrity: signature, checksum and update-manifest flaws.
- Local API authentication or origin-validation bypasses, including the Docker panel token flow.
- Path traversal, command injection, unsafe file handling or unintended network data exposure in
  the app.
- Website vulnerabilities such as script injection through build inputs or search.

## Out of scope

- Platform terms-of-service violations or whether recording a public room is permitted. See
  [Responsible recording](https://streamrecorderapp.github.io/StreamRecorder/docs/responsible-use/).
- Vulnerabilities in Chaturbate, Stripchat, AmateurTV, CamSoda or other third-party services.
- Missing features such as private-room access, DRM bypass, account automation or parking
  domains. Those are intentionally unsupported.
- Self-XSS, physical access to an unlocked machine, or attacks requiring a compromised local
  account or malicious browser extension with full page access.
- Denial of service against third-party platforms from excessive automated requests.

## Safe harbour

Good-faith research that follows this policy, respects third-party systems and avoids accessing
other people's data or disrupting live recordings will not be pursued by the project. This policy
does not override applicable law.
