# Engine locale catalogs

Spanish (`es`) is the source language: strings in the engine code are written in
Spanish and translated at runtime.

Each other language is a JSON file in this folder named after its language code
(`en.json`, `fr.json`, ...). Every file maps the same Spanish source keys to
translations:

- Keep exactly the same keys as `en.json` (the English catalog is the fallback).
- Keep the same `{placeholders}` in the translation; you can reorder them.
- Warning messages whose Spanish key starts with `[aviso]` must start with
  `[warn]` in other languages so the log level stays correct.
- Values containing formatted templates (`{name}`, `{min_free:.0f}`, ...) are
  matched against already-formatted messages too, so keep the placeholders.

The engine loads every `*.json` file in this folder automatically, so adding a
language only requires adding the file. The tests check key/placeholder parity
between all catalogs.

The desktop UI has its own catalogs in `app/src/lib/locales/` (see the README
there); add a language in both places if the engine and UI should support it.
