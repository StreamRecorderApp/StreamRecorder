# StreamRecorder documentation

This folder contains the Docusaurus site published at
<https://streamrecorderapp.github.io/StreamRecorder/>.

## Local development

```bash
npm install
npm run start
```

The site opens at <http://localhost:3000/StreamRecorder/>.

## Build

```bash
npm run build
npm run serve
```

The static output is written to `build/`.

## Translations

English is the default locale and Spanish is available under `/es`. Translated pages and UI
strings live in `i18n/es/`. To edit or preview the Spanish site:

```bash
npm run write-translations -- --locale es
npm run start -- --locale es
```

New or changed English docs can be translated by copying them to
`i18n/es/docusaurus-plugin-content-docs/current/` with the same relative path; keep `slug`,
`sidebar_position`, code blocks, paths and link targets unchanged.

## Deploy

The `Docs` workflow (`.github/workflows/docs.yml`) builds and deploys the site to GitHub Pages on
every push to `main`.
