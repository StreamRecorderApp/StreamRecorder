---
title: Models and platforms
sidebar_position: 4
description: Add, pause, prioritize and organize the models StreamRecorder watches.
---

# Models and platforms

A model is one room on one platform. StreamRecorder stores the list in `models.yaml` and reloads
it automatically when the file changes, so you can edit it by hand while the engine is running.

## Add a model

In the desktop app:

1. Open **Live**.
2. Press **Add model**.
3. Paste a room URL or type a username.
4. If you typed only a username, choose the platform in the selector.

You can also edit `models.yaml` directly:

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

The app writes the file with the same structure. Save it and the engine will pick up the change
on its next check.

## Import and export the list

In **Live**, press the download button next to **Add model**:

- **Fill with current list** puts the whole `models.yaml` (with pauses, notifications,
  priorities, tags and notes) in the text box. Copy it as a backup or to another machine.
- Paste YAML in the text box and press **Import** to add models. Existing models are never
  changed; entries that already exist are skipped, so an import cannot undo your pauses or
  priorities.

The import accepts the same shape as `models.yaml`, or a plain list of entries. It also accepts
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

`username` is case-insensitive for matching, but the original spelling is kept in the file and in
the output name.

## URLs the app understands

| Platform | Accepted examples |
| --- | --- |
| Chaturbate | `https://chaturbate.com/user/`, `https://www.chaturbate.com/user/` |
| Stripchat | `https://stripchat.com/user`, `https://stripchat.com/es/user` |
| AmateurTV | `https://www.amateur.tv/user`, `https://www.amateur.tv/es/user` |
| CamSoda | `https://www.camsoda.com/user` |

A bare username is also accepted if you choose the platform. The app strips `@`, trailing
slashes and language prefixes before saving.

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
**Settings → Notifications → Notify when a model with a bell goes live** is enabled.

The engine sends the notification through the desktop app. If the app is closed, there is no
system notification, but the recording still happens when the engine is running.

## The Live list

The Live view has a search box, status filters and an order selector. The default order is
**platform**: the list is grouped by platform with a heading for each platform, and models are
sorted alphabetically inside each group. **Order: priority** puts higher-priority models first;
**Order: name** sorts the whole list by name.

You can:

- search by model name;
- filter **All**, **Recording** or **Online, not recording** (and the other states);
- order by priority, name or platform;
- choose **All platforms** or a single platform;
- select several models with the check button to pause, resume, reprioritize, focus or remove
  them in one go;
- pause, prioritize or open a model's profile.

A model can be:

| State | Meaning |
| --- | --- |
| **Offline** | Not live right now. |
| **Online, not recording** | Live, but waiting for a slot or not recordable. |
| **Recording** | The engine is capturing the stream. |
| **Paused** | Disabled in `models.yaml`. |
| **Waiting** | Live, but the recording limit is full and there is no lower-priority recording to preempt. |
| **Cannot record** | Live but private, password-protected, geo-blocked or otherwise unavailable. |

## Remove or pause

- **Pause** keeps the model in the list but stops checking it. If the model is recording at that
  moment, the recording is closed cleanly and queued for rendering, and the model moves to
  **Paused**. **Resume** makes it watched again right away.
- **Remove** deletes it from `models.yaml`. Existing videos are not deleted.
- Deleting a video from the library does not remove the model.

## Migration from `urls.txt`

Older versions kept the list in `urls.txt`. The first time the new engine starts, it creates
`models.yaml` from `urls.txt`, `config.yaml` and `app_state.json`, and keeps the original as
`urls.txt.bak`.

The migration is one-way. After it, `models.yaml` is the only source of truth.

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

### Photos, videos and profiles found online

With **Network and alerts → Search photos, videos and public profiles online**
(`profile_online_search`, on by default) active, opening a model page also searches Bing Images
and Bing Videos for the username together with the platform. Public photos and video thumbnails
found are stored in the local data folder (`profiles/media/`) and shown in a gallery; each item
and each source link keeps the page it came from and opens in your browser. The same username is
also checked on the other supported platforms (Chaturbate, Stripchat and AmateurTV), and any
public profile found is listed with a link to it.

The search only respects public data: results from piracy/leak sites and private or paid sites
(OnlyFans, Fansly, ManyVids, Clips4Sale and similar) are dropped, as are results without the
username and adult context. No private show, fan-club content or credential is ever accessed.
Search requests are spaced out and cached for 3 days; the search only uses the username and
platform (and display name if different), never the real name or birth date. If Bing rate-limits
or fails, the previous saved results are kept and the platform profile keeps working.

If a model is in your list on another platform with the same name and this one has no photo, the
saved photo from the other platform is used instead.

The profile photo is also downloaded in the background for every model in the list, one at a
time, so the Live view shows real avatars instead of initials. It can take a while with a long
list because the engine spaces the requests to avoid platform rate limits.

Profile data is optional. Recording works without it. Turn `profile_online_search` off to keep the
profile limited to the platform's own public data.
