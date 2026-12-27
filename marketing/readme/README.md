# README mockups

Source files for the illustrations used in the root `README.md`.

- `mockups/base.css` and `mockups/*.html`: HTML/CSS mockups using the real Ledger tokens, icon and IBM Plex Sans font from the repository.
- `?theme=dark` and `?theme=light` on any mockup URL switch the palette; the README wraps each pair in a `<picture>` with `prefers-color-scheme`.
- Output files live in `assets/readme/` at 1600 px wide: `hero` is 1600×620; `workspace`, `viewer`, `link` and `library` are 1600×900.

To regenerate, serve the repository root over HTTP and capture each `mockups/<name>.html?theme=<dark|light>` page at its output size with Chromium or Chrome. All sample model names, recordings and counts in the mockups are illustrative.
