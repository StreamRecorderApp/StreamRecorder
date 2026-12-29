---
title: Guía de instalación
sidebar_label: Instalar
sidebar_position: 2
description: Descarga e instala StreamRecorder en Windows, macOS o Linux, incluido el primer arranque, los gestores de paquetes y las carpetas de datos.
keywords:
  - instalar StreamRecorder
  - descargar StreamRecorder
  - StreamRecorder Windows
  - StreamRecorder macOS
  - StreamRecorder Linux
---

# Instalar StreamRecorder

Para una guía paso a paso que termina con la primera grabación, consulta
[Cómo instalar StreamRecorder en Windows, macOS y Linux](/docs/guides/install-streamrecorder).

## Instaladores precompilados

Descarga la última versión desde
[GitHub Releases](https://github.com/StreamRecorderApp/StreamRecorder/releases/latest).

| Sistema | Archivo | Notas |
| --- | --- | --- |
| Windows | Instalador `.exe` | Incluye ffmpeg y ffprobe. |
| macOS | `.zip` (`.dmg` cuando está disponible) | Compilación para Apple Silicon, creada en un Mac; descomprime y arrastra la app a Aplicaciones. Usa el ffmpeg del sistema. |
| Linux | `.deb`, `.rpm`, `.AppImage` o AUR | Usa el ffmpeg del sistema. El AppImage puede actualizarse a sí mismo. |
| Servidor | Docker (`Dockerfile` + `docker-compose.yml`) | Motor sin interfaz con todo el panel en el navegador. Consulta [Ejecutar en un servidor (Docker)](/docs/server). |

Las compilaciones para macOS y Linux no están notarizadas con un certificado de desarrollador de pago, por lo que el sistema
operativo puede mostrar una advertencia la primera vez. El instalador de Windows está firmado con la firma de código
gratuita para código abierto que ofrece [SignPath Foundation](https://signpath.org/).

Si una versión incluye `SHA256SUMS` y su firma OpenPGP, consulta
[Verificar descargas](/docs/verify) para comprobar un archivo antes de ejecutarlo.

### Windows

SmartScreen puede mostrar **«Windows protegió tu PC»**. Elige **Más información → Ejecutar de todas formas**.

### macOS {#macos}

Si macOS indica que la aplicación está dañada o no se puede verificar, elimina el indicador de cuarentena:

```bash
xattr -dr com.apple.quarantine /Applications/StreamRecorder.app
```

Después, abre la aplicación con normalidad.

### Linux

Instala ffmpeg primero si aún no lo tienes:

```bash
# Debian / Ubuntu
sudo apt install ffmpeg

# Fedora
sudo dnf install ffmpeg

# Arch
sudo pacman -S ffmpeg
```

Para el AppImage, hazlo ejecutable:

```bash
chmod +x StreamRecorder_*.AppImage
./StreamRecorder_*.AppImage
```

Si la aplicación no se inicia, instala el entorno de ejecución WebKitGTK de tu distribución. En Debian y
Ubuntu, el paquete suele ser `libwebkit2gtk-4.1-0`.

En Arch Linux, cada versión incluye un paquete ya preparado:

```bash
sudo pacman -U streamrecorder-bin-<version>-1-x86_64.pkg.tar.zst
```

Pacman descarga las dependencias (`ffmpeg`, `gtk3`, `webkit2gtk-4.1`, `libayatana-appindicator`).

El paquete de AUR (`streamrecorder-bin`) está preparado en `packaging/aur/`, pero aún no se ha publicado:
el registro de cuentas de AUR está cerrado temporalmente. Cuando vuelva a abrirse, `yay -S streamrecorder-bin`
funcionará. El nombre lleva el sufijo `-bin` porque el nombre simple `streamrecorder` en AUR
pertenece a un proyecto no relacionado.

### Gestores de paquetes

Los manifiestos de los gestores de paquetes habituales están en el repositorio, dentro de `packaging/`, creados a partir
de los archivos y hashes de cada versión:

| Gestor | Manifiesto | Instalar desde un clon |
| --- | --- | --- |
| winget (Windows) | `packaging/winget/` | `winget install --manifest packaging/winget/manifests/s/StreamRecorderApp/StreamRecorder/0.14.8` |
| Scoop (Windows) | `packaging/scoop/streamrecorder.json` | `scoop install packaging/scoop/streamrecorder.json` |
| Homebrew (macOS) | `packaging/homebrew/Casks/streamrecorder.rb` | `brew install --cask packaging/homebrew/Casks/streamrecorder.rb` |

Todavía no están en los repositorios oficiales de winget, Scoop ni Homebrew; cuando se acepten,
`winget install StreamRecorderApp.StreamRecorder`, `scoop install streamrecorder` y
`brew install --cask streamrecorder` funcionarán sin un clon. No se ofrece Flatpak: el
AppImage de Linux ya se ejecuta sin instalar nada y la aplicación necesita el ffmpeg del sistema.

## Primer arranque

Al abrirse por primera vez, la aplicación crea su carpeta de datos y un `config.yaml` predeterminado.
El motor se inicia en segundo plano y se muestra la sección **Resumen**.

1. Abre **Ajustes → Rutas** y confirma las carpetas de grabaciones y temporales.
2. Añade un modelo en **Directo → Añadir modelo** (o **Modelos**).
3. Empieza a vigilar con la píldora **Vigilancia detenida** de la barra superior.

Consulta [Inicio rápido](/docs/quickstart) para ver el flujo completo del primer uso.

## Carpetas de datos {#data-folders}

La aplicación guarda la configuración y los modelos por separado de los archivos del programa, de modo que actualizar o
desinstalar la aplicación no elimina tu configuración.

| Sistema | Carpeta de datos |
| --- | --- |
| Windows | `%APPDATA%\StreamRecorder` |
| macOS | `~/Library/Application Support/StreamRecorder` |
| Linux | `~/.local/share/StreamRecorder` |

La carpeta de datos contiene:

- `config.yaml` — rutas y ajustes.
- `models.yaml` — los modelos que sigues.
- `app_state.json` — estado de vigilancia, modo solo y otros datos de ejecución similares.
- `urls.txt.bak` — una copia de seguridad creada al migrar un antiguo `urls.txt`.

### Carpetas multimedia predeterminadas

| Sistema | Temporales | Grabaciones |
| --- | --- | --- |
| Windows | `%LOCALAPPDATA%\StreamRecorder\temp` | `%USERPROFILE%\Videos\StreamRecorder` |
| macOS | `~/Library/Caches/StreamRecorder/temp` | `~/Movies/StreamRecorder` |
| Linux | `~/.cache/StreamRecorder/temp` | `~/Videos/StreamRecorder` |

Puedes cambiar ambas en **Ajustes → Rutas**. Las rutas nuevas se aplican a las siguientes grabaciones y renderizados.

## Modo portátil

Si existe un `config.yaml` junto al ejecutable, la aplicación usa esa carpeta como su carpeta de datos.
Resulta útil para una instalación portátil en una unidad USB.

También puedes forzar una carpeta de datos con una variable de entorno:

```powershell
$env:STREAMRECORDER_DATA = "D:\StreamRecorderData"
```

```bash
export STREAMRECORDER_DATA="$HOME/streamrecorder-data"
```

## ffmpeg

El instalador de Windows incluye `ffmpeg.exe` y `ffprobe.exe` en su carpeta de recursos. La aplicación
pasa esa carpeta al motor, por lo que no hace falta instalar ffmpeg por separado.

En macOS y Linux, instala ffmpeg con tu gestor de paquetes o Homebrew. Si lo tienes en una
ubicación personalizada, indica la ruta completa en **Ajustes → Rutas → Ruta de ffmpeg**. Deja el campo vacío
para usar el ffmpeg integrado (Windows) o el `ffmpeg` que se encuentre en `PATH`.

Comprueba que el motor lo detecta en **Sistema**. Si falta ffmpeg, las grabaciones no se inician y
el registro muestra el error de ffmpeg.

## Desinstalación

- **Windows:** desinstala desde Configuración → Aplicaciones. La carpeta de datos en `%APPDATA%` se conserva.
- **macOS:** mueve la aplicación a la Papelera. La carpeta de datos en Application Support se conserva.
- **Linux:** elimina el paquete o el AppImage. La carpeta de datos en `~/.local/share` se conserva.

Para eliminar todo, borra también la carpeta de datos y tu carpeta de grabaciones.
