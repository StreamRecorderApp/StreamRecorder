---
title: Verificar descargas
sidebar_position: 10
description: Comprueba que un archivo publicado de StreamRecorder es auténtico cuando se proporcionan archivos de suma de comprobación o firma.
---

# Verificar descargas

Las versiones que incluyen los archivos de suma de comprobación y firma publican dos archivos
adicionales:

| Archivo | Qué es |
| --- | --- |
| `SHA256SUMS` | El SHA-256 de cada archivo descargable, uno por línea |
| `SHA256SUMS.asc` | La firma OpenPGP separada de `SHA256SUMS` |

Cuando esos archivos están presentes en la página de la versión, verifícalos como se describe a
continuación. Si una versión no los incluye, compara el SHA-256 que se muestra en la página de la
versión o calcúlalo localmente con `sha256sum` / `shasum -a 256`. El actualizador integrado en la
aplicación siempre verifica automáticamente su propia firma minisign antes de instalar.

La clave de firma pertenece a `StreamRecorderApp <StreamRecorderApp@users.noreply.github.com>`:

```
FA5A 8BD2 4A6B 9F2B 53B2 31E6 4BF6 BA45 E719 8081
```

Su clave pública está en el repositorio en `packaging/keys/StreamRecorderApp.asc`, y también puedes
obtenerla de GitHub:

```bash
curl -LO https://raw.githubusercontent.com/StreamRecorderApp/StreamRecorder/main/packaging/keys/StreamRecorderApp.asc
```

## Comprobar un archivo

Descarga el archivo que quieras, junto con `SHA256SUMS` y `SHA256SUMS.asc` de la misma versión, en
una misma carpeta y ejecuta:

```bash
gpg --import StreamRecorderApp.asc
gpg --verify SHA256SUMS.asc SHA256SUMS
```

Un buen resultado dice `Good signature from "StreamRecorderApp ..."`. Después compara la suma de
comprobación:

```bash
# Linux
sha256sum -c SHA256SUMS --ignore-missing

# macOS
shasum -a 256 -c SHA256SUMS --ignore-missing
```

`OK` junto al archivo significa que llegó intacto. Si la firma falla o la suma de comprobación no
coincide, no ejecutes el archivo: bórralo y descárgalo de nuevo.

## Qué no cubre esto

La firma demuestra que el archivo procede del proyecto, no que el sistema operativo vaya a confiar
en él:

- Las compilaciones de **Windows** están firmadas como código a través de SignPath Foundation, pero
  SmartScreen puede seguir avisando en versiones nuevas. Elige *Más información → Ejecutar de todos
  modos* si es necesario.
- **macOS** puede indicar que la aplicación es de un desarrollador no identificado (Gatekeeper)
  porque no está notarizada con un certificado de Apple Developer. Haz clic derecho en la aplicación
  → *Abrir* la primera vez, o elimina el indicador de cuarentena como se explica en la
  [guía de instalación](/docs/install#macos).
- El actualizador integrado en la aplicación usa su propia firma independiente (minisign), que la
  aplicación verifica automáticamente antes de instalar una actualización.
