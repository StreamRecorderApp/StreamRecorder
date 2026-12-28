---
title: Models and platforms
sidebar_position: 4
description: Add, pause, prioritize and organize the models StreamRecorder watches.
---

# Models and platforms

A model is one room on one platform. StreamRecorder stores the list in a `models.db` SQLite
database, indexed for fast lookups and per-model writes, so it scales to thousands of models.
An existing legacy `models.yaml` is migrated automatically on first start and kept as
`models.yaml.migrated`.

## Add a model

In the desktop app:

1. Open **Live** or **Models**.
2. Press **Add model**.
3. Paste a room URL or type a username.
4. If you typed only a username, choose the platform in the selector.

You can also import a YAML/JSON backup from the import/export button next to **Add model** in
Live, keep a YAML backup, or edit the exported YAML and import it again. The YAML format is:

```yaml
models:
  - platform: chaturbate
    username: example_model
    enabled: true
    notify: false
    priority: normal
    tags: [favorites]
    notes: ""
```

The app exports and accepts this same structure. Imported models are added to `models.db`
immediately.

## Import and export the list

In **Live**, press the **Import or export models** button next to **Add model**:

- **Fill with current list** puts the whole list as YAML (with pauses, notifications,
  priorities, tags and notes) in the text box. Copy it as a backup or to another machine.
- Paste YAML in the text box and press **Import** to add models. Existing models are never
  changed; entries that already exist are skipped, so an import cannot undo your pauses or
  priorities.

The import accepts the same shape as a backup YAML, or a plain list of entries. It also accepts
JSON, since YAML is a superset of JSON.

## Fields

| Field | Type | Default | Meaning |
| --- | --- | --- | --- |
| `platform` | string | — | `chaturbate`, `stripchat`, `amateurtv` or `camsoda`. |
| `username` | string | — | The room name, without the URL. |
| `enabled` | boolean | `true` | `false` pauses the model. Paused models are not checked or recorded. |
| `notify` | boolean | `false` | Send a system notification when this model goes live. |
| `priority` | string or number | `normal` | `alta`/`high`, `normal`, `baja`/`low`, or `2`, `1`, `0`. |
| `tags` | list | `[]` | Free-form labels. They do not change recording behaviour. |
| `notes` | string | `""` | Free-form notes shown with the model. |
| `settings` | mapping | `{}` | Overrides for this model only (see below). |

`username` is case-insensitive for matching, but the original spelling is kept in the file and in
the output name.

### Per-model settings

The model page has a **Settings for this model** section. These keys can differ from the global
settings for one model:

| Key | Values |
| --- | --- |
| `recording_quality` | `best`, `bitrate`, `1080p`, `720p`, `480p`... |
| `render_mode` | `copy` or `nvenc`. |
| `video_codec` | `h264`, `hevc` or `av1`. |
| `watermark_text` | Text, or empty to use the global one. |
| `folder_per_model` | `true` or `false`. |
| `filename_template` | Final video name template. |

Empty or absent means "use the global setting". They are stored in `models.db` under the
model's `settings:`. Other keys are ignored.

## URLs the app understands

| Platform | Accepted examples |
| --- | --- |
| Chaturbate | `https://chaturbate.com/user/`, `https://www.chaturbate.com/user/` |
| Stripchat | `https://stripchat.com/user`, `https://stripchat.com/es/user` |
| AmateurTV | `https://www.amateur.tv/user`, `https://www.amateur.tv/es/user` |
| CamSoda | `https://www.camsoda.com/user` |

A bare username is also accepted if you choose the platform. The app strips `@`, trailing
slashes and language prefixes before saving.

### Search by link

Paste any of those room links into the search box of **Live**, **Models**, **Viewer**, **Stats**,
**Library** or the `Ctrl+K` command palette. StreamRecorder detects the platform and username and
filters that exact model on that platform, even if the same username exists on another platform.
It accepts links with or without `https://`, with a trailing slash, with a language subdomain such
as `es.stripchat.com/user` and with a language path such as `/es/user`.

## Priorities

Priorities matter when **Maximum simultaneous recordings** is set to a number greater than zero.

- **High** models are checked first and can take a slot.
- If the limit is full, a high-priority model can preempt the newest recording of a lower
  priority. What was already recorded is kept and rendered.
- **Normal** is the default.
- **Low** models are the first to wait when there is no room.

If the limit is `0`, there is no limit and priority only affects checking order.

## Focus mode

Focus mode watches only the selected models. Everything else is skipped until you leave focus
mode. It is useful when you want to record one stream without pausing the rest of the list.

Open a model's menu and choose **Add to focus mode**. The banner shows **Focus mode: n of total**
and offers **Back to all**. Focus mode is stored in `app_state.json`, so it survives a restart.

With **Settings → Recording → Add new models to focus mode** (`focus_new_models`) on, any model
you add while focus mode is active joins it automatically. If focus mode is not active, nothing
changes.

## Notifications

Notifications are per model. Turn on **Notify me** in the model menu and make sure
**Settings → Notifications & window → Notify when a model with a bell goes live** is enabled.

The engine sends the notification through the desktop app. If the app is closed, there is no
system notification, but the recording still happens when the engine is running.

## Live and Models views

The **Live** section has a search box, status filters, an order selector and two layouts:
**Thumbnails** and a compact **Table** with state, recording details, last recorded video and
quick actions. The default order is **platform**: the list is grouped by platform with a heading
for each platform, and models are sorted alphabetically inside each group. **Order: priority** puts
higher-priority models first; **Order: name** sorts the whole list by name.

The **Models** section shows compact cards grouped by platform, sorted A–Z or Z–A inside each
group, with filters by state and platform, search, link search, add model and YAML import/export.

In either view you can:

- search by model name or paste a room link to find that exact model on its platform;
- filter **All**, **Recording**, **Online**, **Offline**, **Paused** (and the other states);
- order by priority, name or platform in Live, or A–Z/Z–A in Models;
- choose **All platforms** or a single platform;
- select several models in Live with the check button to pause, resume, reprioritize, focus or
  remove them in one go;
- pause, prioritize, watch live or open a model's profile.

A model can be:

| State | Meaning |
| --- | --- |
| **Offline** | Not live right now. |
| **Online, not recording** | Live, but waiting for a slot or not recordable. |
| **Recording** | The engine is capturing the stream. |
| **Paused** | Disabled in `models.db`. |
| **Waiting** | Live, but the recording limit is full and there is no lower-priority recording to preempt. |
| **Cannot record** | Live but private, password-protected, geo-blocked or otherwise unavailable. |

## Remove or pause

- **Pause** keeps the model in the list but stops checking it. If the model is recording at that
  moment, the recording is closed cleanly and queued for rendering, and the model moves to
  **Paused**. **Resume** makes it watched again right away.
- **Remove** deletes it from `models.db`. Existing videos are not deleted.
- Deleting a video from the library does not remove the model.

## Migration from `urls.txt`

Older versions kept the list in `urls.txt`. The first time the new engine starts, it creates
`models.db` from `urls.txt`, `config.yaml` and `app_state.json`, and keeps the original as
`urls.txt.bak`.

The migration is one-way. After it, `models.db` is the only source of truth; legacy `models.yaml` is imported once and kept as `models.yaml.migrated`.

## Public profile data

The model page shows the public profile information the platform publishes: display name, real
name and birth date when the platform shows them in the public profile, followers, age (only if
the model does not hide it), location, languages, interests/services, status, last stream, wish
list and the links written in the description. It also lists the fields in her public profile:
gender, hair, eyes, body, ethnicity, subculture, tags, height and weight when available, private
and group rates on Stripchat, fan club and activity lists. This data is cached locally and
refreshed on demand. If the platform does not answer, the cached copy is shown with a warning.

AmateurTV rooms are included: their show API already publishes the photo, the topic and the
services offered.

Free public photo and video sets from the platform gallery are downloaded too. Chaturbate sets
marked as free (no tokens, not fan-club) are resolved through its public gallery API: photos are
stored in the local media cache and public videos play inside the app. Paid or fan-club sets are
never downloaded.

If a model is in your list on another platform with the same name and this one has no photo, the
saved photo from the other platform is used instead.

The profile photo is also downloaded in the background for every model in the list, one at a
time, so the Live view shows real avatars instead of initials. It can take a while with a long
list because the engine spaces the requests to avoid platform rate limits.

The model page also shows automatic tags derived from the public profile (languages, country,
interests, gender). They are kept in `auto_tags.json` in the data folder and never overwrite the
tags you write yourself.

Profile data is optional. Recording works without it; profiles always stay limited to the
platform's own public data.
