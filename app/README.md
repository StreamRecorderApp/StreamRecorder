# Desktop app (Tauri + SvelteKit)

StreamRecorder's interface. It talks to the engine over HTTP on `127.0.0.1:8085` and starts it as
a companion process.

```bash
npm install
npm run tauri dev      # development
npm run tauri build    # installer for the current platform
```

- `src/` is the interface (Svelte 5).
- `src-tauri/` is the Rust code and the packaging configuration.
- `src-tauri/tauri.windows.conf.json` only applies on Windows (NSIS installer and bundled ffmpeg).

Installers for all three platforms are built by `.github/workflows/build.yml`.
