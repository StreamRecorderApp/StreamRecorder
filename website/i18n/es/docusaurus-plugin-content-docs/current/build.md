---
title: Compilar desde el código
sidebar_position: 14
description: Compila el motor, la aplicación de escritorio y esta web de documentación.
---

# Compilar desde el código

## Requisitos

| Herramienta | Versión | Para qué se usa |
| --- | --- | --- |
| Python | 3.12+ | Motor y sidecar de PyInstaller. |
| Node.js | 20+ | App Svelte y web de documentación. |
| Rust | Estable | Aplicación de escritorio Tauri. |
| ffmpeg / ffprobe | Reciente | Grabación, renderizado y miniaturas. |

Las dependencias de compilación de Tauri son las habituales:

- **Windows:** WebView2 (incluido en Windows actual) y las herramientas de compilación de C++.
- **macOS:** Xcode Command Line Tools.
- **Linux:** `libwebkit2gtk-4.1-dev`, `libappindicator3-dev`, `librsvg2-dev`, `patchelf` y las
  herramientas de compilación habituales.

## Clonar

```bash
git clone https://github.com/StreamRecorderApp/StreamRecorder.git
cd StreamRecorder
```

## Ejecutar el motor

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp config.example.yaml config.yaml
cp models.example.yaml models.yaml  # importación heredada opcional al primer arranque
python engine.py --data-dir . --port 8085
```

`config.yaml` y `models.db` están ignorados por git, así que tu configuración local no entra en el
repositorio.

## Ejecutar la aplicación de escritorio

En otra terminal:

```bash
cd app
npm install
npm run tauri dev
```

## Instalador de macOS desde un Mac

GitHub Actions compila solo Windows y Linux: el instalador de macOS se compila en un Mac con Apple
Silicon. Desde la raíz del repositorio:

```bash
git checkout 0.14.8           # la versión que vas a publicar
bash packaging/macos/build.sh
```

El script comprueba las herramientas (Xcode Command Line Tools, Node, Rust, Python), compila el
motor con PyInstaller, lo coloca junto a la app y ejecuta `npm run tauri build`. Todo se copia a
`dist-macos/`: la `.app`, un `.zip` y, si `TAURI_SIGNING_PRIVATE_KEY` está exportada, el
`.app.tar.gz` del actualizador con su `.sig`. Después adjúntalo al borrador de la versión:

```bash
gh release upload 0.14.8 dist-macos/* --repo StreamRecorderApp/StreamRecorder
```

La aplicación arranca el motor como sidecar. Para desarrollo puedes ejecutar el motor Python:

```powershell
$env:STREAMRECORDER_ENGINE_PY = "C:\path\to\StreamRecorder\engine.py"
$env:STREAMRECORDER_DATA = "C:\path\to\StreamRecorder"
$env:STREAMRECORDER_PORT = "8085"
npm run tauri dev
```

```bash
export STREAMRECORDER_ENGINE_PY="$PWD/../engine.py"
export STREAMRECORDER_DATA="$PWD/.."
export STREAMRECORDER_PORT=8085
npm run tauri dev
```

## Compilar el sidecar del motor

La aplicación de escritorio espera un binario llamado `StreamRecorderEngine` en
`app/src-tauri/binaries/`, con el triple de destino añadido:

```bash
pip install pyinstaller
pyinstaller --noconfirm --distpath dist StreamRecorderEngine.spec
mkdir -p app/src-tauri/binaries
cp "dist/StreamRecorderEngine" "app/src-tauri/binaries/StreamRecorderEngine-$(rustc -vV | sed -n 's/^host: //p')"
```

En Windows el binario es `StreamRecorderEngine.exe`. El flujo de GitHub lo hace para cada
plataforma.

## Compilar los instaladores de escritorio

```bash
cd app
npm run tauri build
```

La salida está en `app/src-tauri/target/release/bundle/`:

- Windows: `.exe` (NSIS) y `.msi` según la configuración;
- macOS: `.app` y `.dmg`;
- Linux: `.deb`, `.rpm` y `.AppImage`.

La compilación de Windows copia `ffmpeg.exe` y `ffprobe.exe` a
`app/src-tauri/resources/ffmpeg/`. La app define `SR_FFMPEG_DIR` para que el motor los use. En macOS
y Linux se usa el ffmpeg del sistema.

## Compilar esta web de documentación

```bash
cd website
npm ci
npm run build
npm run serve
```

El sitio estático se escribe en `website/build/`. El flujo de GitHub Actions `Docs` lo compila y
despliega en GitHub Pages en cada push a `main`.

Para previsualizar con recarga en caliente:

```bash
npm run start
```

## Versionado

Mantén la versión sincronizada antes de publicar:

- `app/package.json`
- `app/package-lock.json` (dos sitios)
- `app/src-tauri/tauri.conf.json`

Etiqueta el commit con la misma versión. Una etiqueta con guion es una preversión:

```bash
git tag 0.10.0-beta.1
git push origin 0.10.0-beta.1
```

Una etiqueta sin guion es una versión estable:

```bash
git tag 0.10.0
git push origin 0.10.0
```

El flujo de compilación crea un borrador de versión con los instaladores y el manifiesto de
actualización.

## Ramas

- `main` es estable.
- `dev` es donde aterrizan primero los cambios.
- Cada push a cualquiera de las dos ramas compila los instaladores como artefactos del flujo.
- La documentación se despliega desde `main`.

## Comprobaciones

Instala las dependencias de pruebas y ejecuta la suite:

```bash
pip install -r requirements-dev.txt
python -m pytest
```

El flujo `Checks` ejecuta las pruebas en Python 3.12 y `svelte-check` para la app en cada push a
`main` o `dev` y en pull requests.

Otras comprobaciones útiles:

```bash
python -m compileall -q main.py engine.py web_panel.py api.py record_url.py core platforms scripts tests
cd app && npm run check
cd website && npm run build
```

Ejecuta el motor y prueba una grabación antes de abrir un pull request que cambie la grabación o el
renderizado.
