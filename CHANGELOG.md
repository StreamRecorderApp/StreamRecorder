# Changelog

Release notes are written in English and copied into the GitHub release (the app shows them when
offering an update).

## 0.16.0-beta.1 - 2027-01-02

### Added
- Stripchat viewers and refresh interval: the Live view now shows the viewer count read from the model's page (`numUsers` and equivalent fields) in the viewers column and clears it when the room is not public or the field is absent. A new `viewers_refresh_seconds` setting (default 30 s, `0` = every check cycle) controls how often viewer counts are refreshed independently of `check_interval_seconds`, including active recordings; it is exposed in Settings and the legacy panel, with EN/ES docs.
- Posts summary per model: the model page shows a compact table with Videos, Images and Profile pictures across Total, Downloaded and Missing rows, backed by `GET /api/posts/summary` (`model_posts_summary` counts unique index entries without double-counting re-downloads), and warns when files are missing from disk; the engine prints a single `[aviso]` line in `posts_loop` only when the missing set changes.
- CamSoda posts download: approved CamSoda photos and videos with `token_price=0` and no `fanclub_access_level` are downloaded from the public page's `__PRELOADED_STATE__` (`userMediaList` plus detail pages requiring `access_type=free`, up to 40 pages and per-host throttle) into `Posts/Images`, `Posts/Videos` and the profile picture into `Profile-Picture`, with profile/creation dates and browser TLS (`safe_browser_get`) for CamSoda media; paid, preview, fan-club and non-approved items are skipped, and re-runs avoid repeating complete detail pages (partial albums are retried, and missing files only with `posts_redownload_missing`).

### Fixed
- Watch state when stopping: stopping watching now clears stale model state (`unrecordable`, `waiting_limit`, check backoff/failures and connector `unrecordable`/viewer caches) and `_model_state` returns "En pausa" before "No grabable" or "En espera (límite)", so a model no longer stays shown as online/private show with watching stopped; "Pausado" and "Fuera del modo solo" are preserved.
- Stripchat master refresh: recordings now upgrade to a better master variant as soon as it appears even after the initial `master_upgrade_window` (without requiring the same audio variant), keep the upgrade hint for the restarted session, and log a line when recording below the master's maximum quality; vertical variants such as 480x640 and 720x960 are compared by height.
- Chaturbate post and profile picture dates: post `created_at` and filenames now use the real upload date decoded from the CDN path `/uploads/(videos|photos)/YYYY/MM/DD/HH/MM/` (falling back to download time only when absent or invalid), and the profile picture uses the profile's `avatarUpdatedAt`, `createdAt` or `updatedAt` date instead of the download time.
- Stripchat free videos and profile media: public videos with `accessMode=free` are accepted even when they carry `minFanClubTier` (with `videoUrlSource` fallback, ready-state filtering, `totalItems` pagination and up to 30 video pages), and profile gallery media is built from public videos linked to `/videos/<id>` (no longer the camera `previewUrl`); `/api/profile/media` serves only IDs in the current profile manifest (`PROFILE_SCHEMA=4`) and the app cache-busts media URLs with `fetched_at`, so cached images from older profiles are no longer served.

## 0.15.0 - 2027-01-01

### Security
- Hardened the local panel/API: loopback `Host` is required for the automatic local cookie, mutating requests check Origin/Referer, cookies are `Secure` over HTTPS, and cookie-authenticated mutations without same-origin headers are explicitly rejected as CSRF.
- Remote URL validation (SSRF) covers initial `record-url` input, media fetches, profile/media/posts downloads and AmateurTV playlists; API, profile, posts, AmateurTV, CamSoda and Stripchat fetchers validate every redirect hop with `safe_remote_url`, HLS embedded URLs (segments, keys, maps, variants, including single-quoted `URI='...'`) are validated against private/loopback destinations, Stripchat reports a blocked redirect as a security error instead of claiming the model was not found, and ffmpeg HLS commands restrict the protocol whitelist.
- ffmpeg no longer contacts the upstream host for HLS segments, encryption keys or init maps: master playlists downloaded by posts, AmateurTV and the viewer remux are resolved and validated in Python (first variant and default or first audio group of `EXT-X-MEDIA`, nested masters rejected, unchosen children not fetched), relative URIs (including child playlists) resolve against the final URL after redirects, playlists are normalized to start exactly with `#EXTM3U`, and ffmpeg only receives validated loopback playlists whose `/media/...` URLs are fetched by a local proxy one redirect hop at a time with `safe_remote_url` (redirects to private/loopback addresses are refused without reaching the destination, ambiguous or malformed HLS attribute lists such as duplicate `URI=` are rejected, and the proxy refuses playlist bodies).
- Posts downloads no longer accept DASH manifests (`.mpd` URLs or MPD bodies): only HLS playlists (`.m3u8`) and direct video files (`.mp4`/`.m4v`/`.mov`) are downloaded, and other URLs (including `.m3u` and extensionless URLs) or MPD bodies are rejected before calling ffmpeg; AmateurTV HLS capture also rejects non-HLS or MPD playlist bodies before starting ffmpeg.
- Loopback HLS limits: the local server requires a random per-download token in playlist and media paths (404 without it or with another download's token, including non-ASCII token paths without tracebacks), binds its own ephemeral port without address reuse, and is always closed on exit, error or cancellation; the viewer remux closes it as soon as its ffmpeg process exits. Manifest and child-playlist downloads use a 4 MiB chunked cap, the loopback media proxy enforces a 64 MiB per-resource cap (by `Content-Length` and while streaming), direct MP4 fallbacks stream to a temporary file under the shared `MAX_VIDEO_BYTES` limit, and malformed `#EXT-X-` attribute lines fail closed (AmateurTV turns a rejected rewrite into the normal "not recorded" path); token-in-argv and DNS re-resolution limits are documented as accepted trade-offs.
- Sensitive URLs and Discord/Slack webhook tokens are redacted in logs, diagnostics and webhook error messages; `SR_ENGINE_TOKEN` must be at least 32 characters, the saved token file is created atomically with `0600` permissions, and empty Telegram chat IDs no longer authorize commands.
- `verify_tauri_signature.py` verifies the Ed25519 signature over the trusted comment and the artifact content (blake2b-512 prehash or legacy), parses the trusted comment, compares the version exactly, requires the signed artifact and rejects small-order Ed25519 points, so forged signatures or a version prefix can no longer pass.

### Added
- Automatic download of public posts and profile pictures per model (issue #23): enable it in Settings -> Posts and profile, or override it per model in Models -> model -> Settings. Free public photos and videos from Chaturbate and Stripchat are saved under `Recordings/<model>/Posts/Images` and `Posts/Videos`, and the profile picture under `Profile-Picture`, using the Final video name template (with the post date when the platform provides it). The app remembers what it already downloaded even if you delete the files; "Re-download deleted posts" downloads missing files again. Paused models and models outside focus mode are ignored.
- Live view table: click any column header to sort by model, platform, status, quality, viewers or priority; click again to reverse the order. Platform labels keep their colors and online models show a green "Online" status.
- Viewer counts: the Live view table shows current viewers when the platform publishes them (Chaturbate and AmateurTV via `viewers.totalNumber`); Stripchat does not expose the viewer count publicly, so it keeps showing `—`. A new "Show exact viewer counts" setting switches between `2.3K` and `2,286`; sorting always uses the real number.
- Temporary watching pause (30 minutes from Directo, the app bar or the command palette): new channel checks pause while active recordings continue, then watching resumes automatically.
- Export diagnostics from System: saves a redacted JSON with platform, engine state, paths, disks, settings without secrets and the latest log lines.
- Release preflight (`scripts/preflight_release.py`) validates app versions, CHANGELOG section, bilingual notes, the signed-updater requirement and that the English notes cover every CHANGELOG bullet before a build.
- Cross-platform test matrix: GitHub Actions runs Linux (22.04/24.04/26.04) and Windows (2022/2025) across every supported Python (3.12–3.15) and Node (20–26) version, plus Rust checks; every release (including betas) is blocked if a single test fails. On the Mac the single `packaging/macos/build.sh` script runs the full local matrix first and only compiles if every test passes (`--dry-run` simulates tests and build).

### Fixed
- Engine and background work: recording no longer stalls the engine when many streams are active because media playlist and segment downloads use dedicated worker threads (one pool for playlists and one for segments, with per-thread curl_cffi sessions). Background posts state saves, download finalization, config reloads, profile/gallery scans, posts/profile downloads, avatar checks/listing, the initial `/api/state` recordings-drive check, model SQLite queries and library `exists`/`stat` checks run off the event loop with throttled config reloads, bounded pagination and size caps, explicit `RateLimited` handling, thread-safe profile locks and cached watched-model scans, profile JSON/avatar listings, automatic tags, ffmpeg paths, free disk checks and library stats; posts state is saved once per model and orphan library cache entries are pruned.
- Recorder robustness under rate limits and flaky CDNs: shared host cooldowns for HTTP 429 across Chaturbate, Stripchat, AmateurTV and CamSoda; transient 5xx/WAF/invalid responses no longer count as the model being offline; Chaturbate offline backoff adapts to watched models and priority budget, its 2.5 s API pacing grows up to 3x after HTTP 429 and relaxes after sustained valid responses (the notice reports how many seconds checks are paused); early video-playlist 404/403 `link_expired` failures back off per model (5 s, then 30 s, 60 s and up to 5 min); Stripchat, AmateurTV and CamSoda requests are throttled and their caches (encryption probe, viewers, posts pagination) are bounded; check timeouts are treated as transient (warning and short backoff) instead of a hard error with a long backoff; private rooms, HTTP 429 limits and continuity-gap notices are logged as information or warnings instead of errors.
- Stripchat: recordings that start with a reduced master playlist refresh it briefly during startup and inherit a better variant for the next session; master-playlist 404/410 responses are logged at info level instead of as errors and keep exponential backoff.
- Model list storage moved from a single YAML file to an indexed SQLite database (`models.db`): model lookups are O(1), changes only touch one row, and lists with thousands of models no longer stall the engine or panel. Existing `models.yaml` is migrated automatically once and kept as `models.yaml.migrated`; YAML import/export remains available in the app.
- Live detection runs bounded concurrent checks per platform (Chaturbate keeps its 2.5 s API spacing), rechecks a model right after its recording ends, and gives priority/fairness to live polling so background profiles/avatars do not steal Chaturbate API slots. Expired playlist links renew silently and open merge gaps are logged as warnings.
- Live view thumbnails: missing thumbnails go first and then the oldest ones (LRU), so active recordings get and refresh their thumbnails fairly instead of sessions late in the alphabet being starved when the 30 s retry expires.
- Playlist and segment handling: HLS state and anonymous sequence maps are bounded; stale playlist refreshes are ignored; rotating tokens without `MEDIA-SEQUENCE` no longer duplicate segments; huge sequence jumps are handled in bulk; obsolete init downloads are cancelled; fMP4/TS classification uses the URL path; explicit `null` keys in `parts.json` are respected by live remux and segment lookups; metadata/HTML answers are rejected. Expired CDN links (HTTP 401/403/404/410) while recording close the session after two failed polls and reopen it with a fresh link instead of waiting the full 40 s grace period, and the live viewer renews its stream link transparently and retries without showing an error for a token that expired mid-view.
- Audio/video sessions bind each audio playlist to the selected video variant, stop cleanly when audio fails, and never render video-less sessions. EasyStream ignores empty/incomplete binary keepalives, no longer resets the media timeout on WebSocket keepalives/text messages, queues fragments received while requesting a key and preserves unrecordable reasons; fragments are grouped into ~2 s `.m4s` files instead of ~30 per second, and captures recover when video returns after an audio-only stretch even if the format is unchanged (reconnecting in about 15 s instead of waiting for the 90 s stall watchdog when audio-only persists).
- Viewer: remux processes and proxy tokens are tied to the session generation, LRU-capped and awaited before cleanup; the live viewer proxy re-checks that its session is still alive inside playlist retries and refreshes (a finished session stops requesting stale URLs and does not log errors, a 403 renewed successfully does not pollute the log, and failed renewal warnings only print when the session is still alive); prefetched segments use canonical sequence keys with failed-segment cooldowns, actor deadlines and a dedicated pool; playlists are resolved once per request and require `#EXTM3U`, and diagnostics report upstream statuses and client disconnects cleanly.
- Live viewer quality: it shows the single available quality (or the actual recording resolution when the master has no variants), catches `ffprobe` timeouts, reads fMP4 init resolution without spawning `ffprobe`, and retries `.render_candidates.json` writes on Windows access errors; the active recording resolution is no longer cached before the first segment exists, so the panel and live viewer show the real quality as soon as the recording starts.
- Render recovery: a temporary fMP4 session without an init/`moov` segment is discarded directly by orphan recovery instead of being re-queued forever; normal renders keep a 3-attempt `.render_attempts` counter and sessions with an unusable or empty `parts.json` are bounded by a 3-attempt `.parts_attempts` counter. Transient render I/O failures (such as `OSError` from a disconnected drive or missing ffmpeg) no longer burn valid temporary sessions, sessions discarded at the retry cap are moved to `Descartados` keeping their segments instead of being deleted, and session joinability scans top-level MP4 boxes so a `moov` after a large `free` box is detected.
- Render history: the "Terminados" render history deduplicates rows per session/result (and deduplicates all rows before trimming to 25) instead of filling with the same failed session.
- Post-processing merges run in parallel up to the configured "Renders at once" limit instead of one at a time, and the Render view reports every active merge accurately.
- Posts and recording: `sync_model_posts` no longer saves state or updates `last_scan` when a scan is aborted by rate limits or cancellation, and pausing a model while its check is in flight no longer starts a recording.
- Recording: the EasyStream remux reap only stops a remux when ffmpeg has exited and the feed has finished, so replacing the ffmpeg process on a part change no longer cuts the live remux; normal remux shutdown still closes when ffmpeg dies.
- Library caches: cache keys carry a format version and use normalized absolute paths; on the first library prune after updating, legacy duration/junk entries are migrated and existing thumbnails/frames are renamed to the new digests instead of being pruned and regenerated, leaving no orphan cache entries. Cache pruning is skipped when the library is unavailable, duration cache writes are atomic and keep the dirty flag on failure or concurrent updates, and the binaries cache is updated only after resolution completes. Cache keys normalize paths (relative, symlink/junction, `..`, case/unit).
- Library: the junk scan poll stops on mode changes and unmounts with its own request sequence so stale responses cannot reopen an orphan interval, and compression tracking and viewer playback polls can no longer be recreated after unmount or `closeAll`, closing race conditions with interval leaks.
- Frontend: destructive confirmation dialogs no longer accept a stray Enter, intervals/timers are cleaned up on unmount, stale Library loads and Player actions can no longer overwrite newer state, busy buttons recover after errors, `Cmd+K` and shortcuts respect modifiers, light theme contrast is improved (BarChart highlight opacity affects only the background layer and the light-theme online pill uses `#0b704d`, reaching AA contrast), and large logs are capped when rendered. Palette commands `focus_clear` and `/api/recover-temp` show the engine-down notice on failure, and `retryEngine` catches restart rejections while a concurrent restart returns a translated `engine.restarting` error.
- Keyboard: Escape in a confirmation dialog no longer reaches Player, LiveViewer or LibraryView, and the ModelView lightbox ignores already-handled events, IME composition and open confirm, palette or popup menus.
- Diagnostics and config: `/api/diagnostics` redacts path lists and dictionaries, and `ConfigManager.reload()` publishes a new complete snapshot atomically.
- Engine state: fixed a missing internal import that left the app stuck on "Connecting...".
- Stream URLs: parsing no longer consumes a language prefix on CamSoda URLs such as `/es/<model>` (shared locale-prefix helper in `core/names.py` used by `main.py`, `record_url.py` and the web panel fallback), and the web panel fallback now maps `amateurtv.com` to `amateur.tv`.
- CamSoda: the room is now read from the page's `__PRELOADED_STATE__` using the browser TLS fingerprint, and the master playlist is built from that web state (the legacy API is only a fallback), so private, offline and real blocked responses are distinguished honestly. Master playlist URLs are restricted to an HTTPS `livemediahost.com` allowlist that validates explicit URLs and edge servers before appending the token; viewer counts are restored from room and stream state (and cleared when absent), legacy public statuses (`public`, `1`, `true`) are accepted, and stale block reasons are cleared on 403/404 responses.
- Stripchat: stream name, status and CDN host are now read only from the viewed model's own data block instead of any other card on the page (picking the `viewCamBase.model` block with `streamName` when the page includes another `viewCam` block first), unescaped (`\/`) and trimmed, the CDN host is normalized (no duplicated `edge-hls.` prefix or scheme) and validated against the allowed `doppiocdn.media` suffix, and an explicit playlist URL is honored when present only if it is http(s) with an HLS path or a playlist/master path.
- Windows signing: the `Firmar Windows` workflow now signs with the release version (`--app-version`) and re-verifies the signature before uploading the installer, the `.sig` and `latest.json`.
- macOS packaging: the zip no longer contains AppleDouble `._*` files that broke the code signature after extraction, stale updater archives from old versions are never uploaded, the extracted app signature is checked, and the updater signature is bound to its version (`requireSignedVersion`, with the `Firmar macOS` workflow verifying the signature before updating `latest.json`). `StreamRecorderEngine` no longer loses its executable permission during packaging and updates (the Rust test placeholder was created with mode 644, causing `No se pudo arrancar el motor: Permission denied (os error 13)` after installing 0.15.0-beta.10): the build forces and verifies `+x` in the app bundle, the zip, the extracted zip and the `.app.tar.gz` updater archive, and `make_updater_archive.py` and the `Firmar macOS` workflow reject any non-executable binary.
- CI/packaging: Docker `latest` is only updated from `main`; `.dockerignore` excludes secrets/artifacts; Arch packages are also built for betas with the real release tag (`_tag`) and a dotted `pkgver`; checksum updates are serialized and signing workflows share the `checksums-<tag>` concurrency group (`cancel-in-progress: false`); `build_ref` is propagated to the test matrix and release notes checkout; comment moderation skips trusted maintainers; and a cross-platform cache bug where `time.monotonic()` below the TTL on freshly started runners/containers skipped the first viewer cache request is fixed.
- Release tooling/docs: release notes are written into the GitHub release body and `latest.json` after a tag build, signing docs match the real SignPath and macOS workflows, and release tags use no `v` prefix in `build.yml`, preflight and docs.
- Tests: HLS polling tests are deterministic without clock assertions or a fixed grace period, with a simulated-latency harness and a configurable drain timeout in `_poll_playlist`; legacy CamSoda fallback tests are restored.

## 0.15.0-beta.16 - 2027-01-02

### Fixed
- Stream URLs: parsing no longer consumes a language prefix on CamSoda URLs
  such as `/es/<model>` (shared locale-prefix helper in `core/names.py` used by
  `main.py`, `record_url.py` and the web panel fallback), and the web panel
  fallback now maps `amateurtv.com` to `amateur.tv`.
- Stripchat: the connector now picks the `viewCamBase.model` block that carries
  `streamName` when the page includes another `viewCam` block first, restoring
  recordings that were left empty by the earlier block-selection regression.

## 0.15.0-beta.15 - 2027-01-01

### Fixed
- CamSoda: the room is now read from the page's `__PRELOADED_STATE__` using the
  browser TLS fingerprint, and the master playlist is built from that web state
  (the legacy API is only a fallback), so private, offline and real blocked
  responses are distinguished honestly.
- CamSoda: master playlist URLs are restricted to an HTTPS `livemediahost.com`
  allowlist that validates explicit URLs and edge servers before appending the
  token; viewer counts are restored from room and stream state (and cleared
  when absent), legacy public statuses (`public`, `1`, `true`) are accepted,
  and stale block reasons are cleared on 403/404 responses.
- Stripchat: stream name, status and CDN host are now read only from the viewed
  model's own data block, are unescaped (`\/`) and trimmed, and the CDN host is
  validated against the allowed `doppiocdn.media` suffix; explicit playlist
  URLs are only accepted when they are http(s) with an HLS path or a
  playlist/master path.
- Render recovery: temporary sessions with an unusable or empty `parts.json`
  are bounded by a 3-attempt `.parts_attempts` counter so they are no longer
  re-queued forever.
- Render recovery: transient render I/O failures (such as `OSError` from a
  disconnected drive or missing ffmpeg) no longer burn valid temporary
  sessions, and sessions discarded at the retry cap are moved to `Descartados`
  keeping their segments instead of being deleted.
- Tests: HLS polling tests are deterministic without clock assertions or a
  fixed grace period, with a simulated-latency harness and a configurable
  drain timeout in `_poll_playlist`.
- Review findings: the live viewer proxy only logs a failed renewal warning
  when the session is still alive, render history deduplicates all rows before
  trimming to 25, and session joinability scans top-level MP4 boxes so a
  `moov` after a large `free` box is detected; legacy CamSoda fallback tests
  are restored.

## 0.15.0-beta.14 - 2026-12-31

### Fixed
- Stripchat: the stream name, status and CDN host are now read from the viewed model's own
  data block instead of any other card on the page, the CDN host is normalized (no duplicated
  `edge-hls.` prefix or scheme) and an explicit playlist URL is honored when present;
  master-playlist 404/410 responses are logged at info level instead of as errors and keep
  the existing backoff.
- Chaturbate: check timeouts are treated as transient (warning and short backoff) instead of a
  hard error with a long backoff.
- Live viewer: the proxy re-checks that its session is still alive inside playlist retries and
  refreshes, so a finished session stops requesting stale URLs and does not log errors; a 403
  that is renewed successfully no longer pollutes the log.

## 0.15.0-beta.13 - 2026-12-31

### Fixed
- Render/orphan recovery: a temporary fMP4 session without an init/`moov` segment can no
  longer be re-queued forever: orphan recovery discards unjoinable sessions directly, normal
  renders keep a 3-attempt counter (`.render_attempts`) like split sessions, and the
  "Terminados" render history deduplicates rows per session/result instead of filling with
  the same failed session.

## 0.15.0-beta.12 - 2026-12-31

### Security
- Hardening of the validated loopback HLS path: viewer remux playlists and child playlists
  over the 4 MiB manifest cap are rejected instead of silently truncated;
  `hls_embedded_urls` fails closed on malformed HLS attribute lines like the async playlist
  validator, and AmateurTV turns a rejected attribute rewrite into the normal "not recorded"
  path. The loopback media proxy enforces a 64 MiB per-resource cap (by `Content-Length` and
  while streaming), and the token-in-argv and DNS re-resolution limits are documented as
  accepted trade-offs.
- The loopback HLS server used before ffmpeg now requires a random per-download token in the
  playlist and media paths and rejects requests without it (or with another download's token)
  with 404, including non-ASCII token paths without tracebacks. Each download binds its own
  ephemeral port without address reuse, the server is
  always closed on exit, error or cancellation, and the viewer remux closes it as soon as its
  ffmpeg process exits instead of waiting for the 600 s reap.
- Posts manifest and child-playlist downloads now read responses in chunks with a 4 MiB cap,
  and direct MP4 fallbacks stream to a temporary file under the shared `MAX_VIDEO_BYTES`
  limit instead of reading the whole body into memory. Oversized fake MP4 responses can no
  longer exhaust memory or bypass the video size limit; AmateurTV playlist fetches use the
  same manifest cap.
- ffmpeg no longer contacts the upstream host for HLS segments, encryption keys or init maps:
  the validated local playlist hands ffmpeg only loopback `/media/...` URLs, and a local proxy
  downloads each resource in Python following redirects one hop at a time with
  `safe_remote_url`. Redirects to private/loopback addresses are refused without reaching the
  destination, while legitimate redirects to public URLs keep working. Ambiguous or malformed
  HLS attribute lists (for example duplicate `URI=` attributes) are rejected, and the media
  proxy refuses playlist bodies so ffmpeg never receives unvalidated embedded URLs.
- HLS master playlists downloaded by posts, AmateurTV and the viewer remux are now resolved and
  validated in Python before ffmpeg: the first variant and the default (or first) audio group
  of `EXT-X-MEDIA` are checked for public URLs, unchosen children are not fetched and cannot
  reject the master, nested masters are rejected, and ffmpeg only receives validated playlists
  served from a local loopback server, closing an SSRF bypass through nested playlists.
- HLS playlists downloaded by posts, AmateurTV and the viewer remux now resolve relative URIs
  (including child playlists) against the final URL after redirects, and the playlist served to
  ffmpeg is normalized to start exactly with `#EXTM3U` (leading BOM, whitespace and blank
  lines removed).
- Posts downloads no longer accept DASH manifests (`.mpd` URLs or MPD responses): only HLS
  playlists (`.m3u8`) and direct video files (`.mp4`/`.m4v`/`.mov`) are downloaded, and any
  other URL (including `.m3u` and extensionless URLs) or MPD body is rejected before calling
  ffmpeg. DASH manifests can reference
  arbitrary `BaseURL`/segment URLs, so removing DASH support closes that SSRF surface instead
  of relying on a home-grown manifest validator. AmateurTV HLS capture also rejects non-HLS
  or MPD playlist bodies before starting ffmpeg.
- API, profile, posts, AmateurTV, CamSoda and Stripchat fetchers validate every redirect hop
  with `safe_remote_url`, and HLS playlists validate embedded URLs (segments, keys, maps,
  variants, including single-quoted `URI='...'`) against private/loopback destinations.
  Stripchat now reports a blocked redirect as a security error instead of claiming the model
  was not found.
- Discord and Slack webhook tokens in URLs are redacted in logs, diagnostics and webhook
  error messages.
- `verify_tauri_signature.py` now verifies the Ed25519 signature over the trusted comment and
  the artifact content (blake2b-512 prehash or legacy), parses the trusted comment, compares
  the version exactly, requires the signed artifact and rejects small-order Ed25519 points, so
  forged signatures or a version prefix can no longer pass.

### Fixed
- Library cache migration: cache keys now carry a format version and use normalized absolute
  paths. On the first library prune after updating, legacy duration/junk entries are migrated
  and existing thumbnails/frames are renamed to the new digests instead of being pruned and
  regenerated, leaving no orphan cache entries.
- Windows signing: the `Firmar Windows` workflow now signs with the release version
  (`--app-version`) and re-verifies the signature before uploading the installer, the `.sig`
  and `latest.json`.
- Library: the junk scan poll now stops on mode changes and unmounts, with its own request
  sequence so stale responses cannot reopen an orphan interval.
- Keyboard: Escape in a confirmation dialog no longer reaches Player, LiveViewer or
  LibraryView, and the ModelView lightbox ignores already-handled events, IME composition and
  open confirm, palette or popup menus.
- Library and LiveViewer: compression tracking and viewer playback polls can no longer be
  recreated after unmount or `closeAll`, closing race conditions with interval leaks.
- Diagnostics: `/api/diagnostics` redacts path lists and dictionaries, `ConfigManager.reload()`
  publishes a new complete snapshot atomically, and config reload, model SQLite queries and
  library `exists`/`stat` checks run off the event loop.
- Frontend errors: palette commands `focus_clear` and `/api/recover-temp` show the engine-down
  notice on failure, and `retryEngine` catches restart rejections while a concurrent restart
  returns a translated `engine.restarting` error.
- Contrast: BarChart highlight opacity now affects only the background layer (bars and tooltip
  stay sharp), and the light-theme online pill uses `#0b704d`, reaching AA contrast
  (4.64:1-5.24:1).
- Library caches: cache keys normalize paths (relative, symlink/junction, `..`, case/unit),
  cache pruning is skipped when the library is unavailable, duration cache writes are atomic
  and keep the dirty flag on failure or concurrent updates, and the binaries cache is updated
  only after resolution completes.
- Posts and recording: `sync_model_posts` no longer saves state or updates `last_scan` when a
  scan is aborted by rate limits or cancellation, and pausing a model while its check is in
  flight no longer starts a recording.
- Recording: the EasyStream remux reap only stops a remux when ffmpeg has exited and the feed
  has finished, so replacing the ffmpeg process on a part change no longer cuts the live
  remux; normal remux shutdown still closes when ffmpeg dies.
- CI/packaging: Arch packages are also built for betas with the real release tag (`_tag`) and
  a dotted `pkgver`; `build_ref` is propagated to the test matrix and release notes checkout;
  Docker `latest` is only updated from `main`; signing workflows share the
  `checksums-<tag>` concurrency group.
- Release tooling/docs: `packaging/macos/build.sh` verifies `+x` in the `.app.tar.gz` updater
  archive, `preflight_release.py` checks that the English notes cover every CHANGELOG bullet
  (coverage thresholds 0.6 overall and 0.4 plus 50% of distinctive tokens), signing docs match
  the real SignPath and macOS workflows, and release tags use no `v` prefix in `build.yml`,
  preflight and docs.

## 0.15.0-beta.11 - 2026-12-30

### Fixed
- macOS: `StreamRecorderEngine` no longer loses its executable permission during packaging and updates. The Rust test placeholder was created with mode 644 and `cp` kept that mode when the real engine was copied over it, causing `No se pudo arrancar el motor: Permission denied (os error 13)` after installing 0.15.0-beta.10. The build now forces and verifies `+x` in the app bundle, the zip, the extracted zip and the updater archive; `make_updater_archive.py` and the `Firmar macOS` workflow reject any non-executable binary.
- Includes all changes from 0.15.0-beta.10.

## 0.15.0-beta.10 - 2026-12-30

### Security
- Hardened the local panel/API: loopback `Host` required for the automatic local cookie, Origin/Referer checks on mutating requests, `Secure` cookies over HTTPS, and explicit CSRF rejection for cookie-authenticated mutations without same-origin headers.
- Remote URL validation (SSRF) now covers initial `record-url` input, media fetches, profile/media/posts downloads and AmateurTV playlists; ffmpeg HLS commands restrict the protocol whitelist.
- Sensitive URLs are redacted in logs and webhook errors; `SR_ENGINE_TOKEN` must be at least 32 characters and the saved token file is created atomically with `0600` permissions; empty Telegram chat IDs no longer authorize commands.

### Added
- Temporary watching pause (30 minutes from Directo, the app bar or the command palette): new channel checks pause while active recordings continue, then watching resumes automatically.
- Export diagnostics from System: saves a redacted JSON with platform, engine state, paths, disks, settings without secrets and the latest log lines.
- Release preflight (`scripts/preflight_release.py`) validates app versions, CHANGELOG section, bilingual notes and the signed-updater requirement before a build.
- Cross-platform test matrix: GitHub Actions runs Linux (22.04/24.04/26.04) and Windows (2022/2025) across every supported Python (3.12–3.15) and Node (20–26) version, plus Rust checks; every release (including betas) is blocked if a single test fails. On the Mac the single `packaging/macos/build.sh` script runs the full local matrix first and only compiles if every test passes (`--dry-run` simulates tests and build).

### Fixed
- Frontend: destructive confirmation dialogs no longer accept a stray Enter, intervals/timers are cleaned up on unmount, stale Library loads and Player actions can no longer overwrite newer state, busy buttons recover after errors, `Cmd+K` and shortcuts respect modifiers, light theme contrast is improved and large logs are capped when rendered.
- Backend performance: cached watched-model scans, profile JSON and avatar listings, automatic tags, ffmpeg paths and free disk checks; posts state is saved once per model; library stats are computed in one pass; cached thumbnails/previews avoid unnecessary `ffprobe`; orphan library cache entries are pruned.
- macOS packaging: the zip no longer contains AppleDouble `._*` files that broke the code signature after extraction, stale updater archives from old versions are never uploaded, the extracted app signature is checked, and the updater signature is bound to its version (`requireSignedVersion`). The `Firmar macOS` workflow verifies the signature before updating `latest.json`.
- CI/packaging: Docker `latest` is only updated by stable releases (betas push the `beta` tag), `.dockerignore` excludes secrets/artifacts, Arch packages use valid versions for prereleases, checksum updates are serialized, and comment moderation skips trusted maintainers.
- Fixed a cross-platform cache bug where `time.monotonic()` below the TTL on freshly started runners/containers skipped the first viewer cache request.

## 0.15.0-beta.9 - 2026-12-29

### Fixed
- The initial `/api/state` no longer blocks checking `Path.exists()` on the recordings drive for
  pending merges and history entries, so the desktop app connects even while merges saturate that
  disk or it is slow/unavailable.
- Early video-playlist 404/403 failures (`link_expired`) now back off per model (5 s, then 30 s,
  60 s and up to 5 min) instead of creating a new capture session every 5-8 s while a Stripchat
  room keeps returning an expired playlist.
- Chaturbate API pacing now adapts after HTTP 429 rate limits: the 2.5 s minimum interval grows
  up to 3x and relaxes again after sustained valid responses, and the rate-limit notice reports
  how many seconds checks are paused.
- AmateurTV EasyStream captures recover when video returns after an audio-only stretch even if
  the stream format is unchanged, and if audio-only persists they reconnect within about 15 s
  instead of waiting for the 90 s stall watchdog and reporting a false stall.
- Release notes are now written into the GitHub release body and `latest.json` after a tag build,
  so the update dialog shows them instead of reporting that the patch notes are empty.

## 0.15.0-beta.8 - 2026-12-29

### Fixed
- Issue #25: the live viewer now shows the single available quality (or the actual recording
  resolution when the master has no variants), catches `ffprobe` timeouts, reads fMP4 init
  resolution without spawning `ffprobe`, and retries `.render_candidates.json` writes on Windows
  access errors.
- Stripchat recordings that start with a reduced master playlist refresh it briefly during
  startup; if a better variant appears, the capture restarts with it and inherits it for the next
  session. Master 404/410 responses now use exponential backoff instead of retrying every 5 s.
- Background posts state saves, download finalization and config reloads moved off the event loop
  to reduce continuity gaps during large watch lists.
- The active recording resolution is no longer cached before the first segment exists, so the
  panel and live viewer show the real quality as soon as the recording starts instead of staying
  empty for up to a minute.
- Post-processing merges now run in parallel up to the configured "Renders at once" limit instead
  of one at a time, and the Render view reports every active merge accurately.
- Private rooms, HTTP 429 rate limits and continuity-gap notices are now logged as information or
  warnings instead of errors, so the log counters reflect real failures.

## 0.15.0-beta.7 - 2026-12-28

### Fixed
- Model list storage moved from a single YAML file to an indexed SQLite database (`models.db`):
  model lookups are O(1), changes only touch one row, and lists with thousands of models no
  longer stall the engine or panel. Existing `models.yaml` is migrated automatically once and
  kept as `models.yaml.migrated`; YAML import/export remains available in the app.
- Live detection runs bounded concurrent checks per platform (Chaturbate keeps its 2.5 s API
  spacing), rechecks a model right after its recording ends, and gives priority/fairness to live
  polling so background profiles/avatars do not steal Chaturbate API slots. Expired playlist
  links renew silently and open merge gaps are logged as warnings.
- Recorder robustness under rate limits and flaky CDNs: shared host cooldowns for HTTP 429
  across Chaturbate, Stripchat, AmateurTV and CamSoda; transient 5xx/WAF/invalid responses no
  longer count as the model being offline; Chaturbate offline backoff adapts to the number of
  watched models and their priority budget; Stripchat/AmateurTV/CamSoda requests are throttled
  and their caches (encryption probe, viewers, posts pagination) are bounded.
- Playlist and segment handling: media redirects are validated hop by hop against local/private
  destinations (SSRF) with response size caps; HLS state and anonymous sequence maps are bounded;
  stale playlist refreshes are ignored; rotating tokens without `MEDIA-SEQUENCE` no longer
  duplicate segments; huge sequence jumps are handled in bulk; obsolete init downloads are
  cancelled; fMP4/TS classification uses the URL path; explicit `null` keys in `parts.json` are
  respected by live remux and segment lookups; metadata/HTML answers are rejected.
- Audio/video sessions bind each audio playlist to the selected video variant, stop cleanly when
  audio fails, and never render video-less sessions. EasyStream ignores empty/incomplete binary
  keepalives, queues fragments received while requesting a key, and preserves unrecordable reasons.
- Viewer: remux processes and proxy tokens are tied to the session generation, LRU-capped and
  awaited before cleanup; prefetched segments use canonical sequence keys with failed-segment
  cooldowns, actor deadlines and a dedicated pool; playlists are resolved once per request,
  require `#EXTM3U`, and diagnostics now report upstream statuses and client disconnects cleanly.
- Background work: config reloads are throttled in the poll loop; profile/gallery scans run in
  batches without O(N^2) scans; posts/profile downloads stay off the event loop with bounded
  pagination, size caps and explicit `RateLimited` handling; profile locks are cleaned up and
  avatar checks/listing are capped and thread-safe.

## 0.15.0-beta.5 - 2026-12-28

### Fixed
- Recording could stall the whole engine when many streams were active: media playlist and
  segment downloads ran their TLS/HTTP work inside the asyncio event loop, blocking it for
  3-11 s at a time. That made every HLS playlist refresh late and caused the massive burst of
  continuity gaps across recordings. Media downloads now use dedicated worker threads (one
  pool for playlists and one for segments, with per-thread curl_cffi sessions), so the event
  loop keeps serving playlists, timers and the API even under heavy load.
- Expired CDN links (HTTP 401/403/404/410) while recording now close the session after two
  failed polls and reopen it with a fresh link instead of waiting the full 40 s grace period.
  The live viewer also renews the stream link transparently and retries without showing an
  error for a token that simply expired mid-view.
- AmateurTV EasyStream: WebSocket keepalives/text messages no longer reset the media timeout,
  so a stopped stream reconnects cleanly instead of being killed by the stall watchdog.
  EasyStream fragments are now grouped into ~2 s `.m4s` files instead of writing ~30 files
  per second, drastically reducing temporary file counts and render/startup time.

## 0.15.0-beta.4 - 2026-12-28

### Added
- Live view viewers for AmateurTV: its public show cache API exposes `viewers.totalNumber`, so
  the Viewers column now shows it as it already did for Chaturbate. Stripchat does not expose the
  viewer count publicly without a logged-in session, so it keeps showing `—`.

## 0.15.0-beta.3 - 2026-12-28

### Fixed
- Live view thumbnails could be starved when many streams were active: the scheduler walked
  sessions alphabetically and the 30 s retry expired before the last sessions got a turn, so a
  few recordings stayed without a thumbnail or kept an old one forever. Missing thumbnails now
  go first and then the oldest ones (LRU), so every active recording gets and refreshes its
  thumbnail fairly.

## 0.15.0-beta.2 - 2026-12-28

### Fixed
- Engine state failed to build in 0.15.0-beta.1 because of a missing internal import, leaving the
  app stuck on "Connecting...". Fixed.

## 0.15.0-beta.1 - 2026-12-28

### Added
- Automatic download of public posts and profile pictures per model (issue #23). Enable it in
  Settings -> Posts and profile, or override it per model in Models -> model -> Settings. Free
  public photos and videos from Chaturbate and Stripchat are saved under
  `Recordings/<model>/Posts/Images` and `Posts/Videos`, and the profile picture under
  `Profile-Picture`, using the Final video name template (with the post date when the platform
  provides it). The app remembers what it already downloaded even if you delete the files;
  "Re-download deleted posts" downloads missing files again. Paused models and models outside
  focus mode are ignored.
- Live view table: click any column header to sort by model, platform, status, quality, viewers
  or priority; click again to reverse the order. Platform labels keep their colors and online
  models show a green "Online" status.
- Viewer counts: the Live view table shows current viewers when the platform publishes them
  (Chaturbate). A new "Show exact viewer counts" setting switches between `2.3K` and `2,286`;
  sorting always uses the real number.

## 0.14.8 - 2026-12-28

### Fixed
- Live view quality label for vertical streams: the resolution now uses the video height instead
  of the shorter side. A 720x960 vertical Stripchat stream is shown as `960p` instead of `720p`,
  matching the quality label shown by the platform, while horizontal Chaturbate streams such as
  960x540 still show `540p` (issue #21).
- Viewer model names: usernames whose characters are removed from session folder names, such as a
  leading underscore (`_NataliA`), now show the full username in the Viewer and other session
  views instead of the sanitized session name (issue #24).

## 0.14.7 - 2026-12-28

### Fixed
- Live view thumbnails: active recordings could stay without a thumbnail because thumbnails that
  were already fresh returned without marking the attempt, so the first sessions kept taking
  both thumbnail slots on every state update. Fresh thumbnails now release their slot so new
  sessions get theirs.
- Live view thumbnails on fMP4 streams (Chaturbate, Stripchat): the thumbnail merged the previous
  40-120 segments (~40-120 MB) and took the first frame, so it could be around a minute behind
  the live stream. It now extracts the last frame of the latest segment, falls back only if that
  segment is still incomplete, and refreshes every ~30 seconds.
- Active state performance: resolving the live resolution of every active session scanned all
  segment files (tens of thousands in AmateurTV sessions) every 10 seconds. With many recordings
  this made the engine take up to ~54 seconds to build the state, delaying state updates and
  thumbnail scheduling. Resolution now uses a single lightweight directory scan and is cached
  for 60 seconds.
- Model thumbnails in the API are now URL paths (`/thumb/...`) instead of filesystem paths, and
  `/api/state` always serializes safely instead of returning HTTP 500.
- Render settings detection no longer runs on the engine event loop.

## 0.14.6 - 2026-12-27

### Changed
- Live view: the page now shows only the active recordings ("Recording") and the live models that
  are not being recorded ("Online, not recording"). Disconnected and paused models are managed
  only in the Models section, with no duplicated cards or state chips in Live.

### Fixed
- Recording stability: some synchronous disk operations (scanning thousands of segments when
  finishing or rendering a session, checking free space and active sessions, resolving tools and
  reading thumbnails) ran on the engine's event loop and could block it for 3-4 seconds. During
  those stalls no segments were downloaded and many recordings lost segments at once. Those scans
  now run in worker threads, and the engine log uses buffered writes with a periodic flush.

## 0.14.5 - 2026-12-27

### Added
- Live view: the table now shows the actual recording quality of each live stream (`1080p`,
  `720p`, `480p`...) read from the video being recorded, and the recording cards show it too
  (issue #21).
- Live view: segment counters now use readable labels (`Video 167 · Audio 167`) instead of
  `167v / 167a`, with a tooltip explaining they are the downloaded video and audio segments
  (issue #21).
- Viewer: the "Live now" list can be sorted by name (A-Z) or by platform (then by name).

### Fixed
- Short discarded videos: moving them to the `Descartados` folder across different drives no
  longer fails with `WinError 17`; if the move fails, the video is kept instead of being deleted.
- Live viewer: cached audio playlist URLs are validated together with video before reuse, and
  expired URLs (HTTP 4xx) fail fast instead of retrying for 15 seconds, so the player gets a
  fresh link sooner and the log is not flooded.
- AmateurTV: fixed a crash during capture (`tr() got multiple values for argument 'text'`) caused
  by a translation placeholder name collision.

## 0.14.4 - 2026-12-27

### Added
- Model search by link (issue #20): paste a room link from Chaturbate, Stripchat, AmateurTV or
  CamSoda (with or without `https://`, trailing slash, language subdomain or `/es/...` path) into
  a model search field and it filters the exact model for that platform, even when the same
  username exists on another platform. It works in Live, Models, Viewer, Stats, Library and the
  Ctrl+K search palette. The search placeholders now mention pasting a link.

## 0.14.3 - 2026-12-27

### Added
- Multi-language infrastructure designed for adding languages without touching the code:
  - Engine: every `core/locales/<code>.json` is loaded automatically (Spanish is the source and
    English is the fallback), with per-language templates, HTML/JS translation and a documented
    format for placeholders. Adding a language only requires adding its JSON catalog.
  - Desktop UI: languages are registered in `app/src/lib/locales/index.ts` (catalog, label and
    regional format). Language detection, the settings selector, number/date formatting and the
    tray menu labels are driven by that registry. The tray menu texts are now translated by the
    UI and sent to Rust, so Rust does not need per-language code.
  - Tests now validate catalog key/placeholder parity, duplicate keys, every literal engine
    message, legacy panel output in English and frontend translation keys.

### Fixed
- Startup logs still in Spanish on the first run or right after an update: the engine now sets
  the language (saved by the app, or the system language if none is saved) before printing the
  engine header and startup lines, so lines such as "Model list", "Web panel", "Engine priority
  lowered" and "StreamRecorder started" are in English (issue #19).
- Remaining untranslated engine messages: legacy web panel generated HTML/JS strings, AmateurTV
  and EasyStream diagnostics/errors, live viewer conversion errors, disk warnings and the
  priority label embedded in logs are now translated to English (issue #19).
- The new-video filename example and proxy placeholder in Settings are localized too.

## 0.14.2 - 2026-12-27

### Fixed
- Live viewer: since Chromium 142 (Chrome, Edge and WebView2 on Windows),
  `canPlayType('application/vnd.apple.mpegurl')` returns `"maybe"` and the app was using the
  browser's native HLS player instead of hls.js. That player does not keep Chaturbate's separate
  audio and video playlists in sync reliably (the delay changed on every entry, up to a few
  seconds) and ignored the quality selector. The viewer now prefers hls.js whenever Media Source
  Extensions are available, keeping native HLS only on Safari (ManagedMediaSource) or when hls.js
  is unavailable (issue #18).
- Settings: the section menu now follows the same order as the page (Appearance first, then
  General), so the menu matches what is shown at the top (issue #18).
- System log: the engine now starts in the language saved by the app, or the system language on
  first run, so startup log lines are no longer always in Spanish when the interface is in
  English (issue #18).

## 0.14.1 - 2026-12-27

### Fixed
- Rendering / merge: session timestamps now honour the timezone offset stored in the filename
  (`+01_00`, etc.) instead of the computer's local timezone. On machines whose timezone differed
  from the app's filename offset, rendered videos looked like they had started in the future, so
  the "N videos waiting…" banner stayed visible for hours and merges only ran later while the app
  was idle (issue #19).
- Rendering / merge: when watching is stopped, pending chains are closed and merged immediately
  instead of waiting for the merge window (no more parts can arrive). Stopping watching now runs
  the postprocessor right away (issue #19).
- Rendering page: the waiting banner now lists the models/videos it refers to and how long each
  one has left in the merge window (issue #19).
- Rendering page: the Finished list now marks videos merged from several parts ("N parts merged"),
  updates their duration and size, and removes the rows of the parts that were merged into the
  final file (issue #19).
- Temporary files: orphan temporary folders left behind after a successful render are now removed
  instead of staying in the temp folder (issue #19).
- Language / logs: English logs and warnings now use `[warn]` instead of the Spanish `[aviso]`,
  and notifications are logged as information instead of warnings. The engine saves the chosen
  language and the app re-sends it on reconnect, so notifications and log lines stay in English
  after an engine restart or update (issue #19).

## 0.14.0 - 2026-12-27

### Added
- New **Ledger** interface: a graphite and amber look with three themes (OLED pure black, Dark and
  Light), an option to show the main tabs in a vertical sidebar or a horizontal bar, and a
  configurable corner for notifications (Settings → Appearance, saved on this device).
- New **Overview** section: recordings in progress, live streams with thumbnails, render queue,
  library totals, disks and recent renders at a glance.
- New **Viewer** section: the multi-camera live viewer moves here, with a camera picker, search and
  a close (×) button on each tile as well as on the tabs. Watch actions from Live, Models, Overview
  and profiles open the stream here.
- New **Models** section: compact cards grouped by platform (Chaturbate, Stripchat, AmateurTV,
  CamSoda; alphabetical inside each one, A–Z or Z–A), filters by state and platform, search,
  add model and YAML import/export to keep the list in sync across devices.
- New **Activity** section: live engine log feed with level filters and search, session summary and
  the list of finished renders.
- New **Schedule** section: enable the recording window, edit start/end times with a 24-hour
  timeline, see whether recording is allowed right now and when the next change happens.
- Live section: switch between **Thumbnails** and a compact **Table** view; the table shows state,
  recording details, last recorded video and quick actions, and supports multi-selection.
- Library keeps all its views and filters (Everything, Continue watching, Unseen, Favorites, Junk
  videos, playlists, models, sort, platform, duration, size, date, seen, tag) in the new interface.

### Fixed
- Live viewer: audio and video could drift out of sync on Chaturbate LL-HLS streams even when the
  final recorded files were aligned (issue #18). Chaturbate segments now get prefetched and cached
  by the engine proxy as soon as they appear in the playlist, so the player receives them before the
  CDN expires them (HTTP 410), and the player starts closer to the live edge (2 target durations
  instead of 3). This avoids the missing segments on one track that shifted audio relative to video
  while watching.

## 0.13.5 - 2026-12-26

### Added
- Update window: when a new version is detected on startup, or when you press "Update" in
  System, the app now opens a window with the rendered patch notes and an "Update now" button.
  You can close it with "Later", the close button, Esc or by clicking outside; a dismissed version
  is not reopened automatically on later launches (the update stays available in System and a
  small dot marks the System entry in the sidebar). While installing, the same window shows the
  download progress and cannot be closed until it finishes.
- Patch notes are shown in the app's selected language (English or Spanish) and rendered as
  Markdown (headings, lists, bold, code and issue links).

## 0.13.4 - 2026-12-26

### Fixed
- Recordings: audio and video could drift out of sync in the final merged and remuxed files. The
  engine now preserves the source's cross-track offset when muxing, so the audio stays aligned with
  the video (issue #18).
- Rendering page: the "N videos waiting to merge" banner counted every rendered candidate, even ones
  whose merge window had already passed while nothing was recording, so it could stay visible while
  the app was idle. It now counts only the videos that are actually still waiting (issue #19).
- Rendering page: a long copy of the final file to another drive (`.rendering.tmp.mp4`) showed no
  progress and could look like the render had already finished. The render now reports a "Saving
  file" stage until the file is fully written (issue #19).
- Notifications: long text could overflow the toast, and many toasts at once could stack up without
  limit. Toasts now wrap their text and are capped to a few at a time (issue #19).

## 0.13.3 - 2026-12-26

### Fixed
- Live viewer: a stream that stopped advancing (for example when Chaturbate LL-HLS segments expired
  and returned HTTP 410) could stay stuck on "The stream stopped" until the user retried manually.
  The viewer now reopens the stream automatically when playback freezes, and HLS playback stays
  close to the live edge without LL-HLS blocking mode so it does not fall behind the proxy (issue
  #18).
- System log: the in-memory log buffer kept only the last 800 lines, so older entries disappeared
  from the log page. The buffer and the log API now keep a much larger session history (issue #18).
- System log: "Copy log" now copies only the currently selected tab (All, Warnings and errors, or
  Errors) and the notification indicates which tab was copied (issue #18).
- Mixed-language log messages: live-viewer and HLS continuity/segment messages that were shown in
  Spanish are now translated when the interface language is English (issue #18).

## 0.13.2 - 2026-12-25

### Fixed
- Live and watch pages: the per-model menu (3-dots) is always available. Session names are
  sanitized by the engine (leading `_`, `.` or `-` characters are stripped), so the recordings were
  not matched exactly against the model list; users and platforms are now compared normalized and
  opening a model profile resolves to the canonical model entry (issue #14).
- Full English support: remaining UI counts and hints (library counters, filter/clear/sort labels,
  watch-later hints and profile titles), engine console/log messages, render/compress/post-process
  messages, platform retry/continuity messages, notifications and stored reasons are now translated
  when the interface language is English (issue #15).
- System log: error and warning counters are cumulative for the session so the sidebar badge no
  longer decreases when older lines leave the 800-line buffer; Copy log fetches and copies the
  complete engine buffer, and copying uses the Tauri clipboard plugin instead of triggering the
  WebView2 clipboard permission prompt (issue #16).
- System log noise: repeated continuity-gap and segment-retry notices are summarized instead of
  flooding the log, benign Windows asyncio `_ProactorBasePipeTransport._call_connection_lost`
  callback records are filtered, and avatar/profile/gallery/render-candidate filesystem checks run
  off the event loop to avoid engine stalls (issue #16).

## 0.13.1 - 2026-12-24

### Fixed
- Stripchat: public live rooms are detected again. The page now includes several JSON `status`
  fields (for example RTK query state `fulfilled`) before the real camera status, so the parser
  no longer mistakes them for the room status and skips live models.

## 0.13.0 - 2026-12-24

### Added
- Cross-vendor GPU encoding: the render pipeline and Library **Compress** now use NVIDIA NVENC,
  AMD AMF, Intel Quick Sync (QSV), Linux VA-API or macOS VideoToolbox, depending on the platform
  and available hardware. The engine detects usable encoders, falls back to the next hardware
  encoder and finally to CPU encoders (`libx264`, `libx265`, `libsvtav1`/`libaom-av1`).
- `render_mode: nvenc` keeps working for backward compatibility and now means "re-encode with the
  GPU or CPU". Settings, logs and documentation describe GPU encoding generically.

### Fixed
- Recording no longer waits for each HLS segment before refreshing the playlist: segments are
  downloaded in parallel (up to four at a time) and identified by their media sequence number, so
  a rotating CDN token does not duplicate or drop a segment. Failed segments are retried with
  backoff while they remain in the playlist window. Each file is validated (MPEG-TS packets or
  complete fMP4 boxes) and published atomically, and every unfilled sequence is logged with the
  session, track, sequence, approximate duration and reason (issue #13).
- The fMP4 merge detects forward timestamp gaps per track. When every observed track has the same
  gap, it closes it for all of them so the player does not freeze or stall on lost fragments; when
  the gap is not coherent it leaves the timestamps untouched to avoid desynchronising audio and
  video. Corrected resets, closed gaps and unfilled gaps are logged with the session and track in
  copy, GPU and CPU renders (issue #13).
- The live viewer proxy logs playlist, segment and remux failures with the model, session,
  segment name and reason (HTTP status, timeout, truncated stream or ffmpeg error), throttles
  repeated failures and reports when the source responds again (issue #13).

## 0.12.3 - 2026-12-23

### Fixed
- Short final videos are no longer deleted. When `min_recording_seconds` is set, they are moved to
  the `Descartados` folder (inside the temporary folder) and a notification says where they are, so
  nothing is lost. The default is now `0` (never discard): the library's junk scan already flags
  short videos for manual cleanup (issue #11).

## 0.12.2 - 2026-12-23

### Added
- English interface: the desktop app, engine messages and notifications, tray menu and the legacy
  web panel now follow the language selected in Settings (Spanish or English, saved as `sr_lang`,
  defaulting to the system language). The engine keeps Spanish as its default when no language is
  sent.
- System log: a "Copy log" button copies the whole log in chronological order.

### Fixed
- Render history is kept across engine restarts (`.render_history.json` in the data folder) and
  extra outputs from a session split by resolution changes are listed too, so the Rendering tab
  matches the files on disk (issue #11).
- The gallery media check no longer blocks the engine event loop while it reads cached images.
- The live-viewer remux cache (`.live`) is removed when the engine shuts down.

## 0.12.1 - 2026-12-23

### Fixed
- Rendering tab: background merges and queued merges are now shown as active work
  (`Merging N parts...`, `Queued to merge N parts`) instead of the tab appearing empty or
  finished while ffmpeg is still combining recordings in the background. Failed merges are queued
  again and stay visible (issue #11).
- AmateurTV: when `aiohttp` receives `403`, `429`, `503` or a network error, checks, viewer
  tokens, playlists and public profiles are retried with a Chrome TLS/HTTP2 fingerprint. This
  avoids false "HTTP 403" check results on networks where Cloudflare rejects script clients
  (issue #10).

## 0.12.0 - 2026-12-22

### Added
- Per-model settings on the model page: recording quality, render mode, video codec, watermark
  text, folder per model and filename template. They are stored in `models.yaml` under the model's
  `settings:`; empty fields keep the global setting, and the engine applies them when recording,
  rendering and naming.
- Automatic tags from the public profile (languages, country, interests, gender). They are stored
  in `auto_tags.json` and shown next to the profile without touching the tags you write yourself.
- Public profile galleries: free Chaturbate photo and video sets are downloaded for every model
  in the background, one model at a time, and can be browsed inside the app with previous/next
  buttons, arrow keys and video playback. Paid and fan-club sets are still skipped.
- The library player now marks where playback resumed and offers to start over.
- AmateurTV profiles are read from the public cached profile too, so offline rooms get their
  avatar, bio, languages, followers and tags. Private rooms, HTTP or network errors, missing stream
  links and unreadable playlists now show a reason on the model card and are logged once per change
  instead of appearing offline with no log entry.

### Changed
- Profiles use only data published by the platform. The online profile search (Bing queries,
  cross-platform name check) and the `profile_online_search` setting were removed; old cached
  online results are hidden.
- Profile caches are refreshed once to fill galleries and read offline AmateurTV profiles.
- Avatars are revalidated instead of cached for an hour, and missing or generic photos are retried
  with backoff.

### Fixed
- Gallery photos that were saved truncated are detected and downloaded again.
- Old or generic avatars are replaced as soon as the real photo is available.
- AmateurTV playlist fetch failures are no longer mistaken for encryption.
- Per-model settings stay in sync when the model page loads.

## 0.11.4 - 2026-12-20

### Added
- Model page: complete public profile extraction. Chaturbate adds body type, decorations, smoker
  and drinker fields, fan club, room status and public photo/video sets. Stripchat adds topic,
  tags, physical details, subculture, activities, ratings, rates and camera info. AmateurTV reads
  the public page metadata alongside its show API. The real name and birth date shown by the
  platform's public profile are also stored in the local profile cache; private or paid content
  is never accessed.
- Model page: online profile search (`profile_online_search`, on by default, switch it off in
  Network and alerts). Opening a profile searches Bing Images and Videos for public photos and
  video thumbnails with the username and platform, caches them locally and lists the source
  pages. The same username is also checked on the other supported platforms. Piracy/leak sites,
  private or paid sites and unrelated results are filtered out; search failures keep the previous
  results and never break the platform profile.
- Model page: photo and video gallery (`/api/profile/media`), real name and birth date when the
  platform publishes them, wish list, full list of profile fields with English/Spanish labels,
  online results with attribution, and links to profiles found on other platforms.
- Settings: `profile_online_search` toggle in the desktop app and the web panel.
- Final video name: `filename_template` (Settings → Final video → Name of the final video) with
  `{model_username}`, `{Platform}`, `{platform}`, `{DateTime}`, `{Date}` and `{Time}` placeholders
  (issue #9). Everything else is kept literally, only characters Windows does not allow are
  replaced and `.mp4` is added automatically. The settings show the placeholder list and a live
  preview, and the default reproduces the classic name. Model, platform and start time are stored
  in a hidden index next to the recordings, so custom names still work in the Library, search,
  cleanup, compression, trimming and the action run when a video finishes.

### Fixed
- The profile **Refresh** button now forces a real redownload even if the cached profile is only a
  few seconds old; parallel requests still share a single download.
- Recordings that were already running no longer disappear from the active list after changing
  the temporary folder while recording. They stay visible, with their thumbnails, until they
  finish and are rendered from their original folder.
- When the temporary folder is changed in Settings, pending merge entries move to the new folder,
  so pieces of the same session keep joining up across the change. Recordings left unfinished in a
  previous temporary folder are also picked up and rendered on the next start.

## 0.11.3 - 2026-12-16

### Added
- Focus mode can include new models automatically: with **Add new models to focus mode**
  (`focus_new_models`) on, a model you add while focus mode is active joins it right away.

### Fixed
- **Pause this model** now also stops a recording already in progress for that model. What was
  captured is kept, closed cleanly and queued for rendering, and the model moves to **Paused**.
  **Resume** starts watching it again immediately. This also gives a quick way to stop recording
  a single model without toggling watching for everyone.

## 0.11.2 - 2026-12-16

### Fixed
- macOS: the engine did not start (`código 255`). The app was signed with the hardened runtime, and
  that stops the engine (a PyInstaller executable) from loading its own Python libraries, so macOS
  killed it before it could write a log. macOS builds are now signed with the needed exceptions.
  The engine also gets the Homebrew folders in its `PATH`, because a Finder launch does not inherit
  the shell's `PATH` and ffmpeg was not found.
- Updates no longer depend on the engine: if the engine is down, the app asks GitHub directly for
  the new version instead of failing with "could not fetch a valid release JSON".
- If the engine stops, its last console lines are saved to `logs/engine-sidecar.log` and shown in
  the warning, so a crash that never reaches `logs/engine.log` is still diagnosable.

## 0.11.1 - 2026-12-15

### Changed
- GPU decoding: re-encoding (NVENC queue, watermark and Library **Compress**) now decodes on the
  GPU too, so it barely uses the processor while you game. Measured on a real 1080p stream, one
  minute of video goes from 63 s of CPU time to 0.4 s. New setting `hwaccel` (`auto` by default,
  `off` forces the CPU). If the GPU cannot decode a file, the engine logs it and retries that
  video on the processor. Merging without re-encoding decodes nothing, so it is unchanged.

## 0.11.0 - 2026-12-15

### Added
- Recording schedule: `record_schedule_enabled` with `record_schedule_from`/`record_schedule_to`
  records only inside the window (it can cross midnight). Outside it no new recordings start;
  ones already running continue.
- Post action: `post_action_command` runs your own command when a final video is ready, with
  `{path}`, `{dir}`, `{name}`, `{model}` and `{platform}` placeholders. Its output goes to
  `logs/post_action.log`.
- Library: select videos and press **Compress** to re-encode them to HEVC with NVENC. Each file is
  replaced only when the new one is smaller and keeps the same duration, and the progress shows
  the space saved.
- Live: **Record now** records a pasted URL once (a platform room or a direct HLS playlist)
  without adding it to the watch list.
- Telegram control: with `telegram_bot_token` set, `/estado`, `/grabar`, `/parar`, `/cola`,
  `/modelos` and `/ayuda` work from your phone; `telegram_chat_id` restricts who can use it.
- Live viewer: up to 9 streams at once (3-column grid, keys 1-9), and the current set of cameras
  can be saved and reopened later from the **Sets** picker.
- Model page: AmateurTV profiles are read too, it shows more published data (gender, hair, eyes,
  body, fan club) and the links the model writes in her description or wish list. When a model has
  no photo on one platform, the saved photo from another platform with the same name is used.
- Watermark: `watermark_text` burns a small text into the bottom-right corner of the final video
  (off by default). A watermarked video is re-encoded when it is merged - NVENC first, CPU
  (`libx264`) as a fallback - so the merge is no longer the instant, lossless one.
- Docs: a `record-live-streams` landing page for people arriving from social and video sites, with
  GoatCounter analytics.
- Packaging: winget, Scoop and Homebrew manifests in `packaging/`, ready to submit.

### Fixed
- AmateurTV: a part that only carries audio (the server sends an audio-only init when the camera
  is off for a while) is discarded instead of failing the whole session with
  `Stream map '' matches no streams`. Stuck sessions with those parts are rendered again and
  recovered.
- Engine state: with many recordings, `/api/state` took over a minute because it waited for a
  thumbnail of every session (one ffmpeg each) on every request. Thumbnails are now extracted in
  the background (two at a time, one try per session per minute) and the state returns the ones
  that already exist, so the app no longer looks frozen.
- AmateurTV: an init segment without a `moov` is ignored instead of being used as a part, which
  left ffmpeg with no video stream (`Stream map '' matches no streams`).
- AmateurTV: a resolution or layer change in the middle of a show no longer ends the recording and
  leaves a few-second file. The new init segment opens a part inside the same session; parts with
  the same resolution are joined into one video at the end, and a real resolution change is saved
  as one video per resolution. The live viewer also restarts its remux on the part change, so the
  tile keeps playing.
- AmateurTV: when the room is live but the stream is not offered (`stream_unavailable`, a break
  or a restart) the log says so as information instead of an error, retries back off 2-8 s, and
  the panel explains the reason.
- Polling: the watch sweep alternates platforms, so a model on a fast platform no longer waits
  behind Chaturbate's 2.5 s API pacing before being checked.
- Chaturbate: with many recordings at once, playlist and segment requests queued on the browser
  session (10 at a time) until they timed out and the log only said `Error HTTP 0`. The session now
  allows 64 parallel requests, and a network error is logged with its real reason once a minute.
- Chaturbate: when the system DNS is slow or failing (`Resolving timed out`), downloads now use
  the DNS servers set in `dns_servers` instead, so a broken DNS server in the network no longer
  leaves `Error HTTP 0` sessions.
- Panel: two state requests at the same time could delete each other's thumbnail temp file
  (`[WinError 32]`). Each extraction now uses its own temp names.

## 0.10.13 - 2026-12-13

### Fixed
- Chaturbate recording: the video CDN now answers `403 w3: Forbidden` to every script client
  (aiohttp, requests, curl, ffmpeg) even with browser headers and a fresh link, while accepting
  the same link from a real browser. Playlists, init segments and media segments are requested
  with a browser TLS/HTTP2 fingerprint again, so Chaturbate records and plays in the live viewer.
  This needs the new `curl_cffi` dependency (bundled in the engine and installed in Docker).

## 0.10.12 - 2026-12-09

### Added
- Server mode: `engine.py --host 0.0.0.0`, plus a `Dockerfile`, `docker-compose.yml` and a
  published image, runs the engine headless on a server and serves the whole panel in a browser.
  From another machine the panel asks for the engine token (`SR_ENGINE_TOKEN` or
  `/data/.engine_token`) before letting you in.
- Webhooks: the notices (model live, video ready, low disk, test) are also sent to a URL
  (Discord, ntfy, Telegram...) with a JSON template you can edit.
- Proxy: an HTTP/HTTPS proxy for every outgoing connection, including ffmpeg recordings.
- Recording quality setting: best resolution (default), highest bitrate, or a cap such as
  `1080p`/`720p`/`480p`.

### Fixed
- Chaturbate: fewer rate-limit (429) hits with a long watch list. Offline models are checked with
  a growing delay (up to 5 minutes), a rate-limited platform rests, and a model whose session
  ended without segments waits a couple of minutes before retrying. Banned rooms show the reason
  in the panel.
- Render view: the bar now fills while merging without re-encoding, not only with NVENC, because
  the copy step reports ffmpeg's progress too.
- HLS recording: the highest resolution variant is chosen instead of the highest advertised
  bandwidth, so a lower-resolution variant with a bigger bitrate can no longer win (issue #3).
  If the chosen variant sends no segments, the next one is tried in the same session, and the
  real resolution of fMP4 init segments is compared with the advertised one.
- AmateurTV: a show is no longer split into short files every few minutes. The server re-sends
  the stream init segment for late viewers and the recorder took it for a format change; now
  only a real change (layer, resolution or key) closes the session, and a model that just ended
  a session is checked first in the next sweep.
- Live viewer: dragging a tile to reorder the cameras now works in the desktop app. HTML5
  drag-and-drop is intercepted by the Windows webview, so the viewer uses pointer events and
  you can drag a tile from any point, not only the small handle.
- Live viewer: the tab row keeps the numbers and the cameras in the chosen order, with the
  keyboard hint at the end of the row instead of between the tabs.

## 0.10.11 - 2026-12-09

### Fixed
- In-app updates: the update manifest endpoint no longer asks for the engine token. Tauri's
  updater cannot send it, so "Check for updates" failed with "Could not fetch a valid release
  JSON from the remote". The manifest only exposes public release information.

## 0.10.10 - 2026-12-08

### Added
- Live viewer: drag the handle on a tile to swap two cameras and arrange the ones you are watching
  in the order you like. The tabs follow the same order and keep their 1-4 shortcut numbers, and
  the videos keep playing while they move.
- Live viewer: when a stream stops sending data (the model went private or disconnected) the tile
  now says so over the frozen image, with a Retry button, instead of showing a still frame forever.

## 0.10.9 - 2026-12-08

### Fixed
- Live viewer: the engine now sends CORS headers with the live segments. The desktop app loads
  the interface from `tauri.localhost`, a different origin, so Chromium rejected every segment
  (XHR status 0) and Chaturbate/Stripchat tiles ended with "The player could not open the live
  stream".
- Live viewer: a failed tile retries with a fresh link, follows the recording when it restarts
  with a new session name, and shows a Retry button instead of a dead frame.
- Live viewer: hls.js retries network errors and recovers media errors before the tile is
  given up on.
- Live viewer: quality variants are saved per session, so resolving another model on the same
  platform can no longer overwrite the list of an open tile.
- Live viewer: when the playlist cached by the recorder has expired, `/api/live` asks the
  platform for a new link instead of handing out a dead one.

## 0.10.8 - 2026-12-08

### Security
- The engine now requires a per-process token on every API and library request. The desktop app
  reads it from the data folder and the web panel receives it as an HttpOnly cookie, so other
  local programs and any website open in the browser can no longer control the recorder through
  `127.0.0.1`.
- Model names coming from a pasted URL, `models.yaml` or an import are validated and sanitised
  before they become file or folder names, so they cannot escape the recordings folder.
- Automatic cleanup re-checks every video just before deleting it: it must still be the same
  file, inside the library, unmodified and not a new favourite.
- The live HLS proxy only requests HTTP(S) destinations that resolve to public addresses and
  revalidates every redirect, blocking requests to the local network (SSRF).
- Shutdown is scheduled before notifying clients, and orphan temporary sessions are reserved
  before any awaited work, so a full queue or two concurrent passes can neither keep the engine
  running nor enqueue the same session twice.

### Changed
- Live state is built once per cycle for all connected clients instead of once per client, and
  the settings file is reloaded at most every 10 seconds.
- `config.yaml` is written atomically (temporary file, `fsync`, replace), so a crash while saving
  cannot leave a truncated configuration.

## 0.10.7 - 2026-12-08

### Fixed
- Library player: vertical videos are shown whole and letterboxed instead of being zoomed and
  cropped to the centre of the stage.

## 0.10.6 - 2026-12-07

### Fixed
- AmateurTV: when the WebSocket stops sending data, the recorder now reconnects and keeps
  writing into the same session instead of closing it every few minutes. It only starts a new
  session if the stream changes its init segment or its decryption key.

## 0.10.5 - 2026-12-07

### Added
- Live viewer: quality selector when the platform offers several HLS variants. Each tile
  remembers its choice, and "Auto" keeps the best variant.
- Automated test suite for the core (models, library metadata, HLS variants, config, URLs,
  profiles and fMP4 parsing) plus a `Checks` workflow that runs it and `svelte-check`.

### Fixed
- Rendering no longer gets stuck forever when the separate audio track cannot be read (for
  example, fragments saved without their init segment). It warns and renders with the video's
  own audio.
- A temporary session that failed to render can be retried without restarting the engine.

## 0.10.4 - 2026-12-07

### Added
- Library tags: label videos, filter by tag, and click a tag on a card to filter by it.
- Library search now matches the file name, date and size too, not only the model.
- Playlists can be exported as M3U.
- Models can be imported and exported from the Live view. An import never changes the models
  that already exist.
- Multiple models can be selected in the Live view to pause, re-prioritize, focus or remove
  them in one go.
- Profile photos are downloaded in the background for every model, so the Live list shows
  avatars instead of initials.
- The tray tooltip shows whether it is watching and how many recordings are active.
- In-app notices are clickable: they open the model, rendering or settings they refer to.

### Changed
- The Live list is grouped by platform by default.

### Fixed
- The model menu could be hidden behind other cards when the model was out of focus.

## 0.10.3 - 2026-12-07

### Fixed
- Render queue: a locked or missing file could kill a render worker for good, so with
  "renders at once" set to 4 only one kept working. Workers now survive per-session errors
  and are restarted if they crash.
- "Join without re-encoding" renders run in parallel: the concat is written to the session
  disk and only the final move to the destination is done one at a time.
- Post-processing no longer blocks render workers.

## 0.10.2 - 2026-12-07

### Fixed
- Updating from inside the app no longer fails with "Error abriendo archivo para escritura:
  StreamRecorderEngine.exe": the app stops the engine before installing, and the Windows
  installer closes it if it is still running.

## 0.10.1 - 2026-12-07

### Fixed
- Live viewer: AmateurTV streams could start playing and then fail. The remux now keeps a
  larger HLS window, never reuses segment names after an ffmpeg restart, keeps buffered
  segments available, reconnects on source hiccups and logs ffmpeg errors for diagnosis.

## 0.10.0 - 2026-12-07

### Added
- Live list: the order selector has a "platform" option that splits each list into sections
  with the platform name (Chaturbate, Stripchat, AmateurTV...) and sorts models alphabetically
  inside each section.
- Beta update channel (Settings → General) and `dev` branch for pre-releases (see
  0.10.0-beta.1).

### Fixed
- Live viewer: Chaturbate streams often failed to open because their master playlist URL is
  single-use and it was requested twice.
- Live viewer: AmateurTV streams could not be watched live (the web player cannot decrypt
  SAMPLE-AES/cbcs fMP4); the engine now decrypts with ffmpeg and serves clear HLS.
- Live viewer now reuses the playlist the recorder already resolved, so it keeps working under
  API rate limits or when a model's status changes.

## 0.10.0-beta.1 - 2026-12-06

### Added
- Beta update channel (Settings → General): the engine serves the update manifest and can offer
  the latest pre-release instead of the latest stable release.
- `dev` branch for ongoing work; hyphenated tags (e.g. `0.10.0-beta.1`) build pre-releases.

### Fixed
- Live viewer: Chaturbate streams often failed to open because their master playlist URL is
  single-use and it was requested twice.
- Live viewer: AmateurTV streams could not be watched live (the web player cannot decrypt
  SAMPLE-AES/cbcs fMP4); the engine now decrypts with ffmpeg and serves clear HLS.
- Live viewer now reuses the playlist the recorder already resolved, so it keeps working under
  API rate limits or when a model's status changes.

## 0.9.2 - 2026-12-06

### Fixed
- macOS app signature: the bundle is now signed after packaging, so macOS no longer reports it
  as damaged. Install notes for unsigned builds are in the README.

## 0.9.1 - 2026-12-06

### Added
- AmateurTV recording: HLS shows are captured with ffmpeg (SAMPLE-AES with a public key is
  decrypted on the fly) and EasyStream shows are captured over WebSocket with ClearKey.
- In-app updates: the app checks for a new version on startup, shows it in System and can
  download, install and relaunch by itself.
- Interface in Spanish or English, defaulting to the system language (Spanish only when the
  OS is in Spanish).
- Timeline hover thumbnails in the Library player, generated by the engine and cached.
- GitHub Actions workflow building the engine and the app for Windows (NSIS), macOS
  (app/dmg) and Linux (deb/rpm/AppImage).
- `models.yaml`: single model list with per-model settings, migrated automatically from
  `urls.txt`, `config.yaml` and `app_state.json`.

### Fixed
- Release workflow permissions on GitHub Actions (`contents: write`).

### Changed
- One web player for every platform (native HLS or hls.js); the native mpv integration is gone.
- Live viewing goes through an engine proxy so browser-unfriendly headers are handled server-side.
- `config.yaml` is no longer tracked; `config.example.yaml` is provided instead.
