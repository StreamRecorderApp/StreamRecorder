---
title: Configuration
sidebar_position: 11
description: Full reference for config.yaml and the data folder.
---

# Configuration

StreamRecorder keeps its configuration in `config.yaml` in the data folder. The desktop app
creates a default file on first launch; you can also copy `config.example.yaml` from the
repository.

```yaml
paths:
  temp_dir: ""
  output_dir: ""
  ffmpeg_path: "ffmpeg"

settings:
  check_interval_seconds: 30
  max_concurrent_renders: 2
  max_concurrent_recordings: 0
  recording_quality: "best"
  render_mode: "copy"
  grace_period_seconds: 40
  segment_poll_seconds: 2.0
  nvenc_preset: "p4"
  nvenc_cq: 23
  audio_bitrate: "128k"
  timezone_offset_hours: 1
  timezone_label: "+01_00"
  filename_template: "{model_username}-{platform}-{DateTime}"
  merge_gap_minutes: 10
  min_recording_seconds: 0
  min_free_gb: 20
  recording_on_launch: "off"
  notify_on_live: true
  notify_on_render: false
  close_to_tray: true
  focus_new_models: false
  stall_seconds: 90
  video_codec: "h264"
  folder_per_model: true
  cleanup_max_age_days: 0
  cleanup_max_gb_per_model: 0
  update_channel: "stable"
  proxy_url: ""
  dns_servers: ""
  webhook_url: ""
  webhook_template: '{"content": "{title}: {message}"}'
  record_schedule_enabled: false
  record_schedule_from: "00:00"
  record_schedule_to: "08:00"
  post_action_command: ""
  telegram_bot_token: ""
  telegram_chat_id: ""
  low_priority: true
  hwaccel: "auto"

models: []
```

`models` is a legacy key. The model list lives in `models.yaml`; see
[Models and platforms](/docs/models).

## Paths

| Key | Default | Meaning |
| --- | --- | --- |
| `temp_dir` | Per-system cache folder | Where segments are written while recording and while rendering. |
| `output_dir` | Per-system Videos folder | Where final MP4 files are saved. |
| `ffmpeg_path` | `ffmpeg` or bundled | ffmpeg binary. Leave empty to use the bundled Windows build. |

### Default paths

| System | `temp_dir` | `output_dir` |
| --- | --- | --- |
| Windows | `%LOCALAPPDATA%\StreamRecorder\temp` | `%USERPROFILE%\Videos\StreamRecorder` |
| macOS | `~/Library/Caches/StreamRecorder/temp` | `~/Movies/StreamRecorder` |
| Linux | `~/.cache/StreamRecorder/temp` | `~/Videos/StreamRecorder` |

If a path is empty or belongs to another operating system, the engine replaces it with the default
for the current system. A path copied from Windows to macOS (or the reverse) does not break the
app.

The data folder itself is chosen by the desktop app, not by `config.yaml`:

| System | Data folder |
| --- | --- |
| Windows | `%APPDATA%\StreamRecorder` |
| macOS | `~/Library/Application Support/StreamRecorder` |
| Linux | `~/.local/share/StreamRecorder` |

Override it with `STREAMRECORDER_DATA`, or use portable mode by putting `config.yaml` next to the
executable.

## Settings reference

| Key | Type | Default | Meaning |
| --- | --- | --- | --- |
| `check_interval_seconds` | number | `30` | Seconds between model checks. |
| `max_concurrent_renders` | number | `2` | Renders running at the same time. |
| `max_concurrent_recordings` | number | `0` | Recordings at the same time. `0` = no limit. |
| `recording_quality` | string | `best` | `best` (highest resolution), `bitrate` (highest advertised), or a height cap such as `720p`. |
| `render_mode` | string | `copy` | `copy` (remux) or `nvenc` (re-encode with the GPU, falling back to the CPU). |
| `hwaccel` | string | `auto` | Decode on the GPU when re-encoding (`auto`) or on the CPU (`off`). |
| `grace_period_seconds` | number | `40` | Seconds without new segments before the stream is considered finished. |
| `segment_poll_seconds` | number | `2.0` | How often the recorder checks for new segments. |
| `nvenc_preset` | string | `p4` | GPU encoder preset (`p1` fastest to `p7` slowest/best quality; mapped to each GPU family). |
| `nvenc_cq` | number | `23` | GPU encoder quality. Lower = better and larger. |
| `audio_bitrate` | string | `128k` | Audio bitrate for re-encoded renders. |
| `timezone_offset_hours` | number | `1` | Offset used in session names. |
| `timezone_label` | string | `+01_00` | Label appended to session names. |
| `filename_template` | string | `{model_username}-{platform}-{DateTime}` | Name template of the final video. Placeholders: `{model_username}`, `{Platform}`, `{platform}`, `{DateTime}`, `{Date}`, `{Time}`. `.mp4` is added automatically. |
| `merge_gap_minutes` | number | `10` | Merge clips of the same model less than this apart. `0` = never. |
| `min_recording_seconds` | number | `0` | Move final videos shorter than this (after merging) to the `Descartados` folder inside the temporary folder. `0` = never. |
| `min_free_gb` | number | `20` | Pause new recordings below this free space. `0` = disabled. |
| `recording_on_launch` | string | `off` | `off`, `on` or `last`. |
| `low_priority` | boolean | `true` | Run the engine and ffmpeg at below-normal priority. Applies after restart. |
| `record_schedule_enabled` | boolean | `false` | Only start new recordings inside the daily window. |
| `record_schedule_from` / `record_schedule_to` | string | `00:00` / `08:00` | Daily window in `HH:MM`; it can cross midnight. |
| `post_action_command` | string | `""` | Command to run when a final video is ready. Empty = off. |
| `notify_on_live` | boolean | `true` | Notify when a model with a bell goes live. |
| `focus_new_models` | boolean | `false` | Adding a model while focus mode is active also adds it to focus mode. |
| `notify_on_render` | boolean | `false` | Notify when a render finishes. |
| `close_to_tray` | boolean | `true` | The window's X minimizes to the tray. |
| `stall_seconds` | number | `90` | Restart a recording after this many seconds without new segments. `0` = disabled. |
| `video_codec` | string | `h264` | `h264`, `hevc` or `av1` for GPU/CPU re-encoding. |
| `folder_per_model` | boolean | `true` | Save each model's videos in its own folder. |
| `cleanup_max_age_days` | number | `0` | Delete videos older than this. `0` = never. |
| `cleanup_max_gb_per_model` | number | `0` | Max GB per model. `0` = no limit. |
| `update_channel` | string | `stable` | `stable` or `beta`. |
| `proxy_url` | string | `""` | HTTP/HTTPS proxy for outgoing connections. Empty = direct. Applies after the engine restarts. |
| `dns_servers` | string | `""` | Custom DNS servers for browser-fingerprint downloads, separated by spaces or commas. Empty = system. |
| `telegram_bot_token` | string | `""` | Telegram bot token for remote control. Empty = off. Applies after the engine restarts. |
| `telegram_chat_id` | string | `""` | Only this Telegram chat may control the bot. Empty = any chat. |
| `webhook_url` | string | `""` | URL that receives the app notices as JSON. Empty = disabled. |
| `webhook_template` | string | Discord format | JSON body with `{title}`, `{message}`, `{target}`, `{model}`, `{platform}`, `{time}` placeholders. |

### Proxy

`proxy_url` is used by every outgoing connection: the platform requests, the live viewer,
public profile and media downloads and ffmpeg recording. ffmpeg gets it as `-http_proxy`, so
recording also goes through it. Only HTTP and HTTPS proxies are supported
(`http://user:pass@host:port`).

### Webhooks

Every notice the app shows (model live, video ready, low disk, the test notice) is also sent to
`webhook_url` with a POST of `webhook_template` rendered as JSON:

```yaml
webhook_url: "https://discord.com/api/webhooks/123/abc"
webhook_template: '{"content": "{title}: {message}"}'   # Discord (default)

webhook_url: "https://ntfy.sh/mi-tema"
webhook_template: '{"title": "{title}", "message": "{message}"}'   # ntfy

webhook_url: "https://api.telegram.org/bot<TOKEN>/sendMessage"
webhook_template: '{"chat_id": 123456, "text": "{title}: {message}"}'   # Telegram
```

Values are escaped as JSON before replacing the placeholders, so quotes and line breaks in the
message do not break the body.

## Environment variables

| Variable | Used by | Meaning |
| --- | --- | --- |
| `STREAMRECORDER_DATA` | Desktop app | Data folder with `config.yaml`, `models.yaml` and state files. |
| `STREAMRECORDER_PORT` | Desktop app | Engine port. Default `8085`. |
| `STREAMRECORDER_ENGINE_PY` | Desktop app | Run `engine.py` directly instead of the packaged sidecar (development). |
| `SR_FFMPEG_DIR` | Engine | Folder containing the bundled `ffmpeg`/`ffprobe`. Set by the app. |
| `SR_ENGINE_TOKEN` | Engine | Fixed engine token instead of the generated `.engine_token` (Docker/server). |

## How reloading works

- The engine reloads `config.yaml` before each render and before each watch cycle.
- `models.yaml` is reloaded when its modification time changes.
- Settings changed in the app are written to disk immediately after **Save**.
- Settings changed by hand are picked up on the next reload; the app may show stale values until
  you reopen the view.

## YAML notes

- Use spaces, not tabs.
- Quote usernames that YAML could read as booleans or numbers, such as `"no"`, `"on"` or `"123"`.
  The app quotes them automatically when it writes the file.
- Paths with backslashes on Windows can use forward slashes (`C:/Users/me/Videos`) to avoid
  escaping issues.
- Keep `models.yaml` as the only model list. Do not put models in `config.yaml`.

## Backups

Back up the whole data folder to keep:

- settings;
- models;
- favorites;
- playlists;
- watched state;
- video tags;
- the old `urls.txt.bak` migration copy.

The recordings folder is separate and can be backed up independently. Favorites and playlists
store paths relative to the recordings folder, so keep the same structure when restoring.
