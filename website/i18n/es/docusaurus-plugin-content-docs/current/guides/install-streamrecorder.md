---
title: Cómo instalar StreamRecorder en Windows, macOS y Linux
sidebar_position: 1
slug: /guides/install-streamrecorder
description: Guía paso a paso para instalar StreamRecorder en Windows, macOS y Linux, desde la descarga hasta la primera grabación.
keywords:
  - instalar StreamRecorder
  - StreamRecorder Windows
  - StreamRecorder macOS
  - StreamRecorder Linux
  - descargar StreamRecorder
  - instalar grabador de directos
---

# Cómo instalar StreamRecorder en Windows, macOS y Linux

StreamRecorder es una aplicación de escritorio gratuita y open source que graba directos públicos
de Chaturbate, Stripchat, AmateurTV y CamSoda en archivos MP4 locales. Todo funciona en tu
ordenador: no hay cuenta, ni nube, ni telemetría en la aplicación (la web de documentación usa
GoatCounter sin cookies). Esta guía explica la instalación en cada sistema y termina con la primera
grabación.

Si prefieres la referencia completa (gestores de paquetes, modo portátil, carpetas de datos y
desinstalación), consulta la [Guía de instalación](/docs/install).

## Antes de empezar

- Un sistema Windows, macOS (Apple Silicon) o Linux de 64 bits.
- Espacio libre para las grabaciones y, a ser posible, un segundo disco rápido para los fragmentos
  temporales.
- `ffmpeg` y `ffprobe`. El instalador de Windows los incluye. En macOS y Linux, instálalos con tu
  gestor de paquetes o indica en **Ajustes → Rutas → Ruta de ffmpeg** dónde está el binario.
- Solo se pueden grabar emisiones públicas. Las salas privadas, con contraseña o bloqueadas por
  región no son compatibles a propósito.

## Descargar el instalador

Abre [GitHub Releases](https://github.com/StreamRecorderApp/StreamRecorder/releases/latest) y elige
el archivo de tu sistema en la última versión:

| Sistema | Archivo | Notas |
| --- | --- | --- |
| Windows | `StreamRecorder_<version>_x64-setup.exe` | Incluye ffmpeg y ffprobe. |
| macOS | `StreamRecorder-<version>-macos-arm64.zip` | Compilación para Apple Silicon; usa el ffmpeg del sistema. |
| Linux | `.deb`, `.rpm`, `.AppImage` o paquete de Arch | Usa el ffmpeg del sistema. El AppImage se actualiza solo. |

Si la versión publica `SHA256SUMS` y su firma, comprueba el archivo antes de ejecutarlo. Consulta
[Verificar descargas](/docs/verify) para los comandos.

## Windows

1. Ejecuta el instalador `.exe` y sigue el asistente. Si SmartScreen muestra *"Windows protegió tu
   PC"*, elige **Más información → Ejecutar de todas formas**. El instalador está firmado
   digitalmente por SignPath Foundation.
2. Abre StreamRecorder desde el menú Inicio. El motor arranca en segundo plano y se abre la
   sección **Resumen**.
3. No hace falta instalar ffmpeg por separado: la compilación de Windows incluye su propia copia.

Más detalles y alternativas: [Guía de instalación → Windows](/docs/install#windows).

## macOS

1. Descarga `StreamRecorder-<version>-macos-arm64.zip`, descomprímelo y arrastra
   `StreamRecorder.app` a **Aplicaciones**.
2. La compilación de macOS no está notarizada con un certificado de desarrollador de pago. Si
   macOS dice que la app está dañada o no se puede verificar, elimina una vez el atributo de
   cuarentena en Terminal:

   ```bash
   xattr -dr com.apple.quarantine /Applications/StreamRecorder.app
   ```

3. Instala ffmpeg si no lo tienes:

   ```bash
   brew install ffmpeg
   ```

4. Abre la app con normalidad. Si usas un ffmpeg del sistema en una ubicación personalizada,
   indícalo en **Ajustes → Rutas → Ruta de ffmpeg**.

Más detalles: [Guía de instalación → macOS](/docs/install#macos).

## Linux

1. Instala ffmpeg si aún no está:

   ```bash
   # Debian / Ubuntu
   sudo apt install ffmpeg

   # Fedora
   sudo dnf install ffmpeg

   # Arch
   sudo pacman -S ffmpeg
   ```

2. Instala el paquete de tu distribución:
   - Debian / Ubuntu: `sudo apt install ./StreamRecorder_<version>_amd64.deb`
   - Fedora: `sudo dnf install ./StreamRecorder-<version>-1.x86_64.rpm`
   - Arch: `sudo pacman -U streamrecorder-bin-<version>-1-x86_64.pkg.tar.zst`
   - Cualquier distribución: haz ejecutable el AppImage y lánzalo:

     ```bash
     chmod +x StreamRecorder_*.AppImage
     ./StreamRecorder_*.AppImage
     ```

3. Si la app no arranca, instala el entorno WebKitGTK (en Debian/Ubuntu suele ser
   `libwebkit2gtk-4.1-0`).

Más detalles: [Guía de instalación → Linux](/docs/install#linux).

## Primer arranque y primera grabación

1. Abre **Ajustes → Rutas** y revisa la carpeta de grabaciones y la carpeta temporal. Pon la
   carpeta temporal en un disco rápido (SSD/NVMe) y la de grabaciones en un disco con espacio
   libre suficiente.
2. Abre **Directo** (o **Modelos**) y pulsa **Añadir modelo**. Pega la URL de la sala, por ejemplo
   `https://chaturbate.com/example_model/`, o escribe el usuario y elige la plataforma.
3. Pulsa **Vigilancia detenida** en la barra superior para que cambie a **Vigilando**. El motor
   empieza a comprobar tus modelos. Cuando uno está en directo y es público, la fila cambia a
   **Grabando**.
4. Cuando termina la emisión, la sesión se renderiza a un MP4 con **Unir sin recodificar** de forma
   predeterminada. Aparece en **Renderizado → Terminados** y en **Biblioteca**.

Sigue el [Inicio rápido](/docs/quickstart) para elegir prioridad, modo solo y avisos.

## Actualizar y desinstalar

- Las actualizaciones se comprueban en **Ajustes → General**. En Linux, solo el AppImage se
  actualiza solo; los paquetes `.deb` y `.rpm` se reinstalan desde la nueva versión.
- La app guarda la configuración, los modelos y el estado en su carpeta de datos
  (`%APPDATA%\StreamRecorder` en Windows, `~/Library/Application Support/StreamRecorder` en macOS,
  `~/.local/share/StreamRecorder` en Linux), así que actualizar o desinstalar no borra tu
  configuración ni tus grabaciones.

## Problemas habituales de instalación

- **La aplicación no se abre:** revisa el puerto, el entorno WebKitGTK o las notas del Visor de
  eventos en [Solución de problemas](/docs/troubleshooting#the-app-does-not-open).
- **No se encuentra ffmpeg:** instálalo o indica su ruta en Ajustes. Consulta
  [Solución de problemas](/docs/troubleshooting#ffmpeg-is-not-found).
- **No se graba nada:** comprueba que la vigilancia está activada, que el modelo está habilitado y
  es público y que el límite de grabaciones o la protección de espacio libre no lo impiden.
  Consulta [Por qué no empieza una grabación](/docs/guides/record-from-first-segment#troubleshooting).
- **Errores HTTP en el registro:** consulta
  [Errores HTTP 403 y 410](/docs/guides/http-403-410).

## Relacionado

- [Guía de instalación](/docs/install)
- [Inicio rápido](/docs/quickstart)
- [Verificar descargas](/docs/verify)
- [Actualizaciones](/docs/updates)
