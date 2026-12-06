# StreamRecorder

Grabador de directos de Chaturbate, Stripchat, AmateurTV y CamSoda, con motor en Python y una
app de escritorio (Tauri + Svelte) para Windows, macOS y Linux.

## Qué hace

- Vigila los modelos de `models.yaml` y graba cuando están en directo y en público.
- Une los fragmentos y renderiza a MP4, sin recodificar o con NVENC (H.264, HEVC o AV1).
- Biblioteca con reproductor integrado, miniaturas, recortes, favoritos y listas.
- Visor de hasta 4 directos a la vez.
- Descifra emisiones con clave pública (SAMPLE-AES de AmateurTV HLS y ClearKey de EasyStream).
- Se actualiza desde la propia app cuando hay una versión nueva publicada.

## Requisitos

- Python 3.12 o posterior y `ffmpeg`/`ffprobe` en el PATH (o configurados en `config.yaml`).
- Para compilar la app: Node 20 o posterior y Rust estable.

## Uso rápido

```bash
pip install -r requirements.txt
cp config.example.yaml config.yaml     # ajusta las rutas a tu equipo
cp models.example.yaml models.yaml     # lista de modelos (también se edita desde la app)
python engine.py --data-dir . --port 8085
```

`models.yaml` es el único sitio donde viven los modelos y sus ajustes (pausado, avisos,
prioridad, etiquetas y notas). Si vienes de una versión con `urls.txt`, la primera vez se
migra solo y el original queda como `urls.txt.bak`.

Para la interfaz de escritorio:

```bash
cd app
npm install
npm run tauri dev
```

## Compilar

Los instaladores (`.exe`, `.app`/`.dmg`, `.deb`/`.rpm`/`.AppImage`) los genera
`.github/workflows/build.yml` en GitHub Actions para las tres plataformas, o localmente:

```bash
cd app && npm run tauri build
```

El motor se empaqueta antes con PyInstaller (`StreamRecorderEngine.spec`) y la app lo usa como
sidecar. En Windows, `resources/ffmpeg` lleva ffmpeg y ffprobe; en macOS y Linux se usa el
ffmpeg del sistema.

## Actualizaciones

La app consulta el último release publicado y muestra en «Sistema» si hay una versión nueva,
con un botón para descargarla e instalarla. El manifiesto (`latest.json`) y las firmas las
genera el workflow de compilación; la clave privada de firma va como secreto
`TAURI_SIGNING_PRIVATE_KEY` en GitHub. En Linux solo se actualiza sola la AppImage; las
versiones `.deb` y `.rpm` se reinstalan.

Antes de publicar una versión: sube el número en `app/src-tauri/tauri.conf.json` y en
`app/package.json`, y crea la etiqueta `vX.Y.Z`. El release sale en borrador para revisarlo.

## Licencia

GPL-3.0. Ver `LICENSE`.
