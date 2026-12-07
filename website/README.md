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

## Deploy

The `Docs` workflow (`.github/workflows/docs.yml`) builds and deploys the site to GitHub Pages on
every push to `main` that touches `website/`.
