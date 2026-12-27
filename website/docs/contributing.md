---
title: Contributing
sidebar_position: 16
description: How to report bugs, propose changes and contribute code or docs.
---

# Contributing

StreamRecorder is GPL-3.0 and developed in the open. Bug reports, platform fixes, translations
and documentation improvements are welcome.

## Before you start

- Search [existing issues](https://github.com/StreamRecorderApp/StreamRecorder/issues) to avoid
  duplicates.
- For a large change, open an issue first so the approach can be discussed.
- Do not include stream URLs with tokens, cookies or private data in issues or logs.

## Branch model

- `main` is stable.
- `dev` is where changes land first.
- Create a topic branch from `dev`:

```bash
git checkout dev
git pull
git checkout -b fix/live-viewer-audio
```

Open the pull request against `dev`. `main` is updated from `dev` for releases.

## Reporting a bug

Include:

- StreamRecorder version (System view);
- operating system and version;
- steps to reproduce;
- expected and actual behaviour;
- relevant log lines from **Activity** or **System → Log**;
- whether the problem is install, recording, rendering, live viewer or library.

A screenshot or a short screen recording helps for UI problems.

## Code style

### Python

- Python 3.12+, type hints where they clarify.
- Keep blocking I/O out of the event loop; use `asyncio.to_thread` for disk and subprocess work.
- Prefer small functions and explicit names.
- The engine source keeps Spanish user-facing strings and translates them through
  `core/locales/en.json`. New strings need a matching key in the English catalog; prefer keys with
  named placeholders and keep the surrounding style.
- Do not add a dependency unless it is necessary.

### Svelte / TypeScript

- Svelte 5 runes and the existing component patterns.
- Keep strings in `app/src/lib/locales/en.ts` and `es.ts`; do not hard-code UI text.
- Match the app's design tokens in `app/src/app.css` (`--bg`, `--panel`, `--accent`, etc.).
- Run `npm run check` before opening the pull request.

### Docs

- This site is in `website/` and uses Docusaurus.
- Write in English, like the README and release notes.
- Use fenced code blocks with a language.
- Keep instructions testable: name the menu, the setting and the default.
- Run `npm run build` in `website/` to catch broken links.

## Checks

```bash
pip install -r requirements-dev.txt
python -m pytest
cd app && npm run check
cd website && npm run build
```

The `Checks` workflow runs the tests and the app check on every push and pull request. For changes
to recording or rendering, also run a real recording and a render before opening the pull request.
Mention what you tested and on which platform.

## Commits

- Keep commits focused.
- Use a short imperative subject, for example `Fix live viewer audio on Chaturbate`.
- Explain the why in the body when it is not obvious.
- Do not commit `config.yaml`, `models.yaml`, logs, recordings or personal data.

## Platform adapters

Platform changes are the most common source of breakage. When fixing an adapter:

- log the HTTP status and the platform response when it is safe to do so;
- handle offline, private, rate-limited and changed-format cases separately;
- avoid retry loops that make rate limits worse;
- test the live viewer and the recorder, because they may use different URLs.

## Translations

The app has English and Spanish UI locales:

```text
app/src/lib/locales/en.ts
app/src/lib/locales/es.ts
app/src/lib/locales/index.ts   # language registry and formatting
```

Add the key to both TS files, keep placeholders such as `{n}` intact, and check the layout with
long strings. The engine has its own catalogs in `core/locales/`: `en.json` is loaded next to the
Spanish source, and adding a new engine language is just adding `<code>.json` with the same keys
and placeholders. Tests validate key parity, placeholders and literal messages.

## Documentation site

```bash
cd website
npm install
npm run start
```

The site is deployed by `.github/workflows/docs.yml` on every push to `main`. Pull requests can
build it locally with `npm run build`.

## License

By contributing, you agree that your contribution is licensed under GPL-3.0. See `LICENSE`.
