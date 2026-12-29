---
title: Open source y autoalojado
sidebar_position: 4
slug: /self-hosted
description: StreamRecorderApp es open source GPL-3.0, se ejecuta en local y puede autoalojarse con Docker o con el motor sin interfaz.
---

# Open source y autoalojado

StreamRecorderApp es software libre bajo **GPL-3.0**. Puedes auditar el código, compilarlo tú
mismo, usar la aplicación de escritorio en Windows, macOS o Linux, o ejecutar el mismo motor sin
interfaz en un equipo o servidor que controles.

## Qué significa «autoalojado» aquí

- **Tu máquina ejecuta toda la aplicación.** La grabación, el visor de nueve cámaras, la
  biblioteca local y la cola de renderizado se ejecutan en el motor Python local; la app de
  escritorio es un cliente Tauri.
- **Tú eliges las carpetas.** Los modelos, ajustes, registros y archivos MP4 se quedan donde
  los pongas.
- **Sin cuenta ni servicio en la nube.** No hay suscripción, panel remoto ni archivo alojado de
  StreamRecorderApp. La aplicación no envía telemetría.
- **Docker es opcional.** El repositorio incluye un `Dockerfile` y un `docker-compose.yml`, y el
  motor sirve el panel web en el puerto `8085`.

## Formas de ejecutarlo

| Opción | Para qué sirve | Empieza aquí |
| --- | --- | --- |
| App de escritorio | Uso diario con icono de bandeja, notificaciones y actualizaciones automáticas | [Instalar](/docs/install) |
| Docker | Un servidor doméstico con panel en el navegador | [Ejecutar en un servidor](/docs/server) |
| Motor sin interfaz | Automatización y API HTTP local | [CLI y API](/docs/cli) |
| Desde el código | Desarrollo y auditoría de la compilación | [Compilar desde el código](/docs/build) |

## Notas de seguridad y privacidad

- La API local escucha en `127.0.0.1` y rechaza cabeceras `Origin` externas. Si expones el panel
  de Docker en una red, usa el token del motor y colócalo detrás de una red de confianza o un
  proxy inverso con TLS.
- Las descargas y versiones se publican con `SHA256SUMS` y firma OpenPGP. Consulta
  [Verificar descargas](/docs/verify).
- La aplicación no tiene telemetría. Esta web de documentación usa GoatCounter sin cookies;
  consulta [Privacidad](/docs/privacy) para el flujo de datos completo.
- La aplicación graba solo salas públicas y no elude DRM, salas privadas ni acceso de pago.
  Consulta [Grabación responsable](/docs/responsible-use).

## Comparativas factuales

- [StreamRecorderApp frente a StreamRecorder.io](/docs/compare/streamrecorder-vs-streamrecorder-io)
- [StreamRecorderApp frente a CaptureGem](/docs/compare/streamrecorder-vs-capturegem)
- [StreamRecorderApp frente a VodLabs Recorder](/docs/compare/streamrecorder-vs-vodlabs)
- [StreamRecorderApp frente a Streamlink, yt-dlp y OBS](/docs/compare/streamrecorder-vs-streamlink-yt-dlp-obs)

Código y licencia: [github.com/StreamRecorderApp/StreamRecorder](https://github.com/StreamRecorderApp/StreamRecorder).
