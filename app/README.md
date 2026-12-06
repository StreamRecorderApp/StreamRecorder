# App de escritorio (Tauri + SvelteKit)

Interfaz de StreamRecorder. Habla con el motor por HTTP en `127.0.0.1:8085` y lo arranca como
proceso acompañante.

```bash
npm install
npm run tauri dev      # desarrollo
npm run tauri build    # instalador de la plataforma
```

- `src/` es la interfaz (Svelte 5).
- `src-tauri/` es el código Rust y la configuración de empaquetado.
- `src-tauri/tauri.windows.conf.json` aplica solo en Windows (instalador NSIS y ffmpeg incluido).

Los instaladores de las tres plataformas los compila `.github/workflows/build.yml`.
