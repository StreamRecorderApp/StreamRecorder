---
title: Settings
sidebar_position: 9
description: Every setting in the desktop app, with its config key and default.
---

# Settings

Settings are stored in `config.yaml` in the data folder. The app writes them when you press
**Save**; the engine reloads the file before each render and on its next check.

Some changes apply immediately, some to the next recording, and some only after a restart. The
table below says which.

The settings page has these sections in order: **Appearance**, **General**, **Recording**,
**Final video**, **Notifications & window**, **Network and alerts**, **Automatic cleanup** and
**Paths**. Use the section menu to jump between them.

## Appearance

These options are saved on this device (webview local storage) and apply immediately:

| Setting | Options | Default |
| --- | --- | --- |
| Theme | **OLED** (pure black), **Dark** (graphite) or **Light** | Dark |
| Tab position | **Vertical sidebar** on the left or **Horizontal tabs** across the top | Vertical sidebar |
| Notification corner | Top left, top right, bottom left or bottom right | Bottom right |

The theme buttons in the top bar switch between OLED, Dark and Light without opening Settings.

## General

| Setting | Config key | Default | Applies |
| --- | --- | --- | --- |
| Language | `sr_lang` in local storage | System language | Immediately |
| Update channel | `update_channel` | `stable` | Next update check |
| When the app opens, watching | `recording_on_launch` | `off` | Next app start |
| Check channels every | `check_interval_seconds` | `30` s | Next check |
| Refresh viewer counts every | `viewers_refresh_seconds` | `30` s | Next check |
| Maximum simultaneous recordings | `max_concurrent_recordings` | `0` (no limit) | Immediately |
| Recording quality | `recording_quality` | `best` | Next recording |
| Restart a recording with no new segments after | `stall_seconds` | `90` s | Immediately |
| Pause recording when less than this is free | `min_free_gb` | `20` GB | Before the next recording |
| Low engine priority | `low_priority` | `true` | Engine restart |
| Add new models to focus mode | `focus_new_models` | `false` | Immediately |
| Decode on the GPU when re-encoding | `hwaccel` | `auto` | Next render or compression |
| Record only within a schedule | `record_schedule_enabled` | `false` | Immediately |
| Schedule window | `record_schedule_from` / `record_schedule_to` | `00:00` – `08:00` | Immediately |
| Action when a video finishes | `post_action_command` | Empty (off) | Next finished video |
| Telegram bot token | `telegram_bot_token` | Empty (off) | Engine restart |
| Allowed Telegram chat | `telegram_chat_id` | Empty (any chat) | Engine restart |

### Language

The app follows the system language: Spanish if the system is in Spanish, English otherwise. The
choice is stored in the webview's local storage, not in `config.yaml`, so it is per installation.

### Update channel

- **Stable** — only final releases.
- **Beta** — pre-releases tagged with a hyphen, such as `0.10.0-beta.1`.

See [Updates](/docs/updates).

### When the app opens

- **Starts stopped** — watching is off until you press the button.
- **Starts active** — watching starts with the app.
- **As it was when closed** — remembers the last state.

### Check interval

Shorter intervals detect live streams sooner but increase platform requests. Chaturbate can
answer with HTTP 429 if you check too often, especially with many models. 30 seconds is a good
default; 60 seconds is safer for large lists.

The interval is a minimum: a model that stays offline is checked less and less often (up to every
5 minutes), a platform that answers 429 rests for a bit, and a model whose session ended without
segments waits a couple of minutes. That keeps a long list from hammering the APIs.

### Viewer refresh

`viewers_refresh_seconds` limits how often the viewer count shown on Live is updated, independently
of `check_interval_seconds`. `0` refreshes on every check cycle. While a recording is active, its
viewer count is refreshed at this interval (or at the check interval when it is `0`). Refreshing
viewers more often increases platform requests and the chance of HTTP 429.

### Maximum simultaneous recordings

`0` means no limit. When the limit is reached, a higher-priority model can preempt the newest
lower-priority recording. The preempted recording is kept and rendered. See
[Recording](/docs/recording#recording-limits).

### Recording quality

- **Best available resolution** (default): the highest `RESOLUTION` in the HLS master playlist.
- **Highest advertised bitrate**: the variant with the highest `BANDWIDTH`.
- **At most 1080p / 720p / 480p**: the highest resolution that does not exceed the cap (if every
  variant does, the smallest is used).

If the chosen variant sends no segments (403, CDN down…), the next one is tried in the same
session and the log says so. When the stream init segment is fMP4, the engine also compares the
real resolution with the advertised one and warns if the platform is serving something lower.

### Stall watchdog

If no new segments arrive for this many seconds, the recording is closed and reopened
immediately. `0` disables it. See [Recording](/docs/recording#stall-watchdog).

### Free space guard

New recordings are not started when the temporary disk has less than this much free space. `0`
disables the check.

### Recording schedule

With `record_schedule_enabled` on, recordings only start inside the window (for example
`record_schedule_from: "23:00"` and `record_schedule_to: "08:00"` records at night). The window
can cross midnight. Outside it, no new recordings start; ones already running continue until the
stream ends. The **Schedule** section has a 24-hour timeline, shows whether recording is allowed
now and when the next change happens; a notice also appears on Live.

### Action when a video finishes

`post_action_command` runs your own command once a final video is ready, for example to move it to
another folder or upload it. Placeholders: `{path}` (file), `{dir}` (folder), `{name}` (name without
extension), `{model}` and `{platform}`. It runs in the background and its output is appended to
`post_action.log` in the `logs` folder inside the temporary folder.

## Final video

| Setting | Config key | Default | Applies |
| --- | --- | --- | --- |
| How the final video is made | `render_mode` | `copy` | Next render |
| Simultaneous renders | `max_concurrent_renders` | `2` | Immediately |
| Codec (GPU) | `video_codec` | `h264` | Next render |
| One folder per model | `folder_per_model` | `true` | Next render |
| Merge clips less than | `merge_gap_minutes` | `10` min | Next render |
| Discard final videos shorter than | `min_recording_seconds` | `0` s (off) | Next render |
| Watermark text | `watermark_text` | Empty (none) | Next render |
| Final video name | `filename_template` | Classic name | Next render |

### Render mode

- **Merge without re-encoding** (`copy`) — fast, lossless, no GPU required.
- **Re-encode with the GPU** (`nvenc`) — smaller files; uses NVENC, AMF, Quick Sync, VA-API or
  VideoToolbox when available and falls back to the CPU.

See [Rendering](/docs/rendering).

### Codec

`h264`, `hevc` or `av1`. Only used when re-encoding. Chunks with a different codec are not merged.

### Merge gap

Clips of the same model less than this many minutes apart are merged into one video. `0` disables
merging.

### Discard short videos

Final videos shorter than this are deleted after merging. `0` disables the check.

### Watermark

Set `watermark_text` to burn a small text into the bottom-right corner of the final video, for
example `StreamRecorder`. Empty means no watermark. A watermarked video has to be re-encoded when it
is merged, so the render is no longer the instant, lossless merge: the engine tries the available
GPU encoders first, then the CPU (for example `libx264`), and if none is available it merges the
fragments without the watermark rather than losing the recording. The font is taken from the
system; the Docker image installs `fonts-dejavu-core` for it.

### File name

`filename_template` decides the name of the final video. The default reproduces the classic name:

```text
{model_username}-{platform}-{DateTime}   ->   example_model-Chaturbate-2026-12-07T21_14_08+01_00.mp4
```

Available placeholders:

| Placeholder | Example | Meaning |
| --- | --- | --- |
| `{model_username}` | `model1294` | Model username. |
| `{Platform}` | `STRIPCHAT` | Platform in uppercase. |
| `{platform}` | `Stripchat` | Platform as written. |
| `{DateTime}` | `2026-12-16T16_11_03+01_00` | Date, time and timezone label. |
| `{Date}` | `2026-12-16` | Date only. |
| `{Time}` | `16_11_03` | Time only. |

Everything that is not a placeholder is kept literally, including `_`, `[`, `]`, `-` and spaces.
Only characters Windows does not allow in a file name (`<>:"/\\|?*` and control characters) are
replaced by `_`, and `.mp4` is added automatically (it is not duplicated if you write it yourself).
An empty template means the classic name.

For example, `{Platform}_[{model_username}]_[{DateTime}]` produces
`STRIPCHAT_[model1294]_[2026-12-16T16_11_03+01_00].mp4`.

The settings page shows the placeholder list and a live preview. The model, platform and start
time are also stored in a hidden index next to the recordings, so a custom name never hides a
video from the Library, search, cleanup, compression, trimming or the action run when a video
finishes.

## Notifications and window

| Setting | Config key | Default | Applies |
| --- | --- | --- | --- |
| Notify when a model with a bell goes live | `notify_on_live` | `true` | Immediately |
| Notify when a final video is ready | `notify_on_render` | `false` | Immediately |
| The X minimizes to the tray | `close_to_tray` | `true` | Immediately |
| Open at login | OS autostart | Off | Immediately |

**Test notification** sends a sample notification so you can check that the operating system
allows it.

In-app toasts are clickable: when the notice refers to something, clicking it opens the model's
page, the Rendering section or the settings. Appearance → Notification corner chooses where they
appear.

On Windows, notifications require the app to have permission in Windows Settings. On macOS, check
System Settings → Notifications → StreamRecorder. On Linux, the desktop environment must provide
a notification daemon.

## Network and alerts

| Setting | Config key | Default | Applies |
| --- | --- | --- | --- |
| Proxy | `proxy_url` | Empty (direct) | After the engine restarts |
| DNS servers for downloads | `dns_servers` | Empty (system) | After the engine restarts |
| Webhook | `webhook_url` | Empty (off) | Immediately |
| Webhook JSON body | `webhook_template` | Discord format | Immediately |

### Proxy

`proxy_url` sends every outgoing connection through an HTTP or HTTPS proxy
(`http://user:pass@host:port`): platform requests, the live viewer, public profile and media
downloads and ffmpeg recording. Useful when your IP is blocked or you want to route traffic
through another country.

### DNS servers

`dns_servers` (for example `"1.1.1.1 9.9.9.9"`) makes the browser-fingerprint downloads
(Chaturbate) resolve names with those DNS servers instead of the system ones. Use it when your
network DNS is slow or failing: the symptom is `Error HTTP 0` and `Resolving timed out` in the
log. Empty uses the system DNS. It applies after the engine restarts.

### Webhook

With `webhook_url` set, every notice the app shows is also POSTed to that URL: model live, final
video ready, low disk space and the test notice. The body is `webhook_template` with these
placeholders:

| Placeholder | Value |
| --- | --- |
| `{title}` | Notice title, for example `En directo`. |
| `{message}` | Notice text. |
| `{target}` | What it refers to: `model:Chaturbate::user`, `view:render`… |
| `{model}` / `{platform}` | Model and platform, when the notice is about one. |
| `{time}` | Local date and time. |

The default is Discord's format (`{"content": "{title}: {message}"}`). For ntfy use
`{"title": "{title}", "message": "{message}"}`; for Telegram,
`{"chat_id": 123, "text": "{title}: {message}"}` with
`webhook_url: "https://api.telegram.org/bot<TOKEN>/sendMessage"`. See
[Configuration](/docs/configuration#webhooks) for examples.

### Telegram control

With `telegram_bot_token` set (create a bot with [@BotFather](https://t.me/BotFather)), the engine
long-polls the bot and answers commands from your phone:

| Command | What it does |
| --- | --- |
| `/estado` | Watching on or off, active recordings, schedule note. |
| `/grabar` | Starts watching and recording. |
| `/parar` | Stops watching (running captures close and are queued). |
| `/cola` | Videos waiting in the render queue. |
| `/modelos` | How many channels are being watched. |
| `/ayuda` | The command list. |

Set `telegram_chat_id` to the chat that may control the app. Leave it empty at first, send
`/start` to the bot, and it replies with the chat id when the message comes from an unknown chat;
then paste that id in Settings. The token and chat id are read when the engine starts, so restart
the engine after changing them.

## Automatic cleanup

| Setting | Config key | Default | Applies |
| --- | --- | --- | --- |
| Delete videos older than | `cleanup_max_age_days` | `0` (never) | Every 10 min |
| Max per model | `cleanup_max_gb_per_model` | `0` (no limit) | Every 10 min |

Cleanup only deletes final videos in the recordings folder that belong to the app: classic session
names and custom-named videos listed in the hidden index. Favorites are never deleted. The settings
page shows a preview of what would be deleted.

See [Library and stats](/docs/library#automatic-cleanup).

## Paths

| Setting | Config key | Default |
| --- | --- | --- |
| Recordings folder | `paths.output_dir` | Per-system Videos folder |
| Temporary folder | `paths.temp_dir` | Per-system cache folder |
| ffmpeg path | `paths.ffmpeg_path` | Bundled (Windows) or `ffmpeg` in `PATH` |

New paths apply to the next recordings and renders. Existing files are not moved.

The **Data folder** line shows where `config.yaml` and `models.db` live. It is not editable from
the app; use `STREAMRECORDER_DATA` or portable mode to change it. See [Install](/docs/install#data-folders).

## Saving and discarding

The app tracks unsaved changes. **Save** writes `config.yaml`; **Discard** reloads the last saved
values. Unsaved changes are lost if you leave the Settings view or close the app, so press
**Save** first.

Settings changed by hand in `config.yaml` while the app is open are picked up when the file is
reloaded. If the app shows stale values, reopen the Settings view or restart the app.

## Advanced keys

These keys are available in `config.yaml` but are not exposed in the app:

| Key | Default | Meaning |
| --- | --- | --- |
| `grace_period_seconds` | `40` | Seconds without new segments before a stream is considered finished. |
| `segment_poll_seconds` | `2.0` | How often the recorder checks for new segments. |
| `nvenc_preset` | `p4` | GPU encoder preset. The `p1`–`p7` scale is mapped to the equivalent speed/quality preset of the chosen GPU family. |
| `nvenc_cq` | `23` | Quality level for GPU re-encoding. Lower is better quality and larger files. |
| `audio_bitrate` | `128k` | Audio bitrate for re-encoded renders. |
| `timezone_offset_hours` | `1` | Timezone used in session names. |
| `timezone_label` | `+01_00` | Label appended to session names. |
| `filename_template` | `{model_username}-{platform}-{DateTime}` | Name template of the final video (`.mp4` is added automatically). |

See [Configuration](/docs/configuration) for the full file.
