---
title: Library and stats
sidebar_position: 8
description: Play, filter, favorite and organize your recordings, and see when models are usually live.
---

# Library and stats

The **Library** scans the recordings folder and turns it into a browsable collection. It does not
move or rename your files; it reads them and stores metadata separately.

## Views

The Library has these views:

| View | What it shows |
| --- | --- |
| **Everything** | Every video in the recordings folder. |
| **Continue watching** | Videos you started but did not finish. |
| **Unseen** | Videos you have not watched yet. |
| **Favorites** | Videos marked with the heart. |
| **Junk videos** | Short, silent, black or damaged videos found by the check. |
| **Playlists** | Your custom lists, played in order. |
| **Models** | Videos grouped by model. |

## Filters and sorting

Above the grid you can filter by:

- platform;
- duration (under 5 min, 5–30 min, 30–60 min, over 1 hour);
- size (under 100 MB, 100 MB–1 GB, 1–5 GB, over 5 GB);
- date (last 24 hours, 7 days, 30 days);
- seen/unseen.

Sort by newest, oldest, longest, shortest, largest, smallest, name, model or random. The random
order has a **Shuffle** button to draw another one.

Search matches the model name, the file name, the date or the size. You can also paste a room
link to filter that exact model on its platform. Filters combine, and **Clear filters** resets
them.

## Playing a video

The built-in player supports:

- play/pause, seek, volume and mute;
- playback speed (0.5× to 2×);
- fullscreen;
- resume where you left off;
- saving a clip without re-encoding.

| Key | Action |
| --- | --- |
| `Space` | Play or pause. |
| `←` / `→` | Seek back or forward 10 seconds. |
| `↑` / `↓` | Volume up or down. |
| `M` | Mute or unmute. |
| `F` | Enter or leave full screen. |
| `N` / `P` | Next or previous video in the current list. |
| `I` / `O` | Set the clip start or end while trimming. |
| `Esc` | Leave full screen, or close the player. |

A video is marked **seen** after you watch a reasonable part of it. You can also mark videos as
seen or unseen manually from the selection bar.

**Continue watching** uses the saved position. If you finish a video, it leaves the list. Use
**Remove from Continue watching** to forget the position without marking it seen.

## Clips

To keep only part of a video:

1. Open the video and press the scissors button (**Trim a clip**).
2. Set the start and end with **I** and **O**, or with the trim controls.
3. Press **Preview** to check the range.
4. Press **Save clip**.

The clip is written as a new MP4 next to the original, without re-encoding, so it is fast and
lossless. The original is untouched. The new file appears in the Library; its name ends in
`-recorte` and keeps the real time of the clip's start so sorting stays correct.

Trimming needs a video whose name follows StreamRecorder's session pattern. If you renamed a file by
hand, the trim action can reject it.

## Selecting videos

Press **Select** to enter selection mode. Then you can:

- select all visible videos (or Ctrl+click to pick individual ones);
- add the selection to a playlist;
- mark as seen or unseen;
- compress the files (re-encode them to HEVC to save space);
- delete the files;
- show the file in the system folder;
- open it in the system player.

Deleting a video removes the file from disk. It does not delete the model or the playlist entry
metadata beyond removing the item.

### Compress

**Compress** re-encodes the selected videos with the available GPU encoder (NVENC, AMF, Quick
Sync, VA-API or VideoToolbox) or the CPU fallback, usually to HEVC so files take half or less of
the space. Each video is replaced only when the new file is smaller and keeps the same duration
(checked with ffprobe); otherwise the original stays. It runs one video at a time and the
progress bar shows how much has been saved. Videos waiting to be merged and files changed in the
last minutes are skipped.

## Favorites

The heart marks a favorite. Favorites are stored in `favorites.json` in the data folder, as paths
relative to the recordings folder.

Favorites are protected from:

- automatic cleanup;
- the junk-video check.

They are not protected from manual deletion.

## Playlists

Playlists are ordered lists of videos, stored in `playlists.json` in the data folder.

- Select videos and choose **Add to playlist**.
- Create a new playlist or add to an existing one.
- Reorder items with **Move up** and **Move down**.
- Rename or delete the playlist. Deleting a playlist does not delete the videos.
- **Play the playlist** starts at the first item and continues in order.
- **Export as M3U** writes an `.m3u8` file next to your recordings with the same name as the
  playlist. Open it in VLC or another player.

If a video is deleted outside the app, the playlist keeps the entry but cannot play it. Remove it
from the playlist to clean up.

## Tags

Tags are free labels for your videos, for example a performer, a topic or a quality.

- Open a video and type a tag under its title. Press Enter to add it.
- Press the × on a tag to remove it.
- In the Library, the tag selector filters by tag, and clicking a tag on a card filters by it too.

Tags are stored in `tags.json` in the data folder, as paths relative to the recordings folder. They
survive moving the recordings folder as long as the relative structure is kept.

## Junk videos

The junk check looks for videos that are likely unusable:

- under 1 minute;
- no audio;
- almost black frames;
- damaged or unreadable.

Favorites are skipped. The check runs on demand and caches results, so later runs are faster.
You can delete the found videos from the selection bar.

## Stats

The **Stats** section is computed from the library videos (it has its own model search, which
also accepts a pasted room link):

- total recorded time;
- number of videos;
- disk usage;
- models with videos;
- time recorded per hour of day;
- time recorded per weekday;
- models with the most hours.

The first calculation measures every video with ffprobe, so it can take a while. Later refreshes
use the cached durations. Use **Refresh** after adding or deleting files outside the app.

Stats are a good way to see when a model is usually live. The per-model page also shows a
summary and the model's videos.

## Automatic cleanup

Cleanup is configured in **Settings → Automatic cleanup**:

- **Delete videos older than N days** (`cleanup_max_age_days`, `0` = never).
- **Max per model** (`cleanup_max_gb_per_model`, `0` = no limit). When a model exceeds the limit,
  its oldest videos are deleted first.

Cleanup runs every 10 minutes. It only deletes final videos in the recordings folder that belong
to the app: classic session names and custom-named videos listed in the hidden index. Favorites
are never deleted.

The settings page previews how many videos and how much space would be deleted before you save.

## Metadata files

The library stores metadata in the data folder, not next to the videos:

| File | Contents |
| --- | --- |
| `favorites.json` | Relative paths of favorite videos. |
| `playlists.json` | Playlist names and ordered relative paths. |
| `watched.json` | Relative paths marked as seen. |
| `tags.json` | Tags for each video, by relative path. |

Back up these files if you want to keep your organization when moving to another machine. The
video paths are relative to the recordings folder, so keep the same folder structure.

The recordings folder also keeps a hidden `.streamrecorder_index.json` with the model, platform and
start time of each final video. That index is what keeps custom file names working across the
Library, search, cleanup and compression: do not delete it. A video renamed or moved by hand falls
back to the classic name pattern.

## Library is empty

If the Library shows no videos:

1. Check **Settings → Paths → Recordings folder**.
2. Confirm the folder contains `.mp4` files.
3. Press **Refresh** in the Library.
4. Check **Activity** or **System → Log** for permission errors.
5. Remember that only files recorded by the app (classic names or custom names in the hidden
   index) are treated as recordings for cleanup; the Library itself lists videos in the folder.

If you moved the recordings folder, update the path in Settings and refresh.
