---
title: "StreamRecorderApp frente a Streamlink, yt-dlp y OBS"
sidebar_position: 4
slug: /compare/streamrecorder-vs-streamlink-yt-dlp-obs
description: Streamlink, yt-dlp y OBS son excelentes herramientas. Descubre cuándo usarlas y cuándo conviene un grabador local con lista de modelos.
---

# StreamRecorderApp frente a Streamlink, yt-dlp y OBS

[Streamlink](https://github.com/streamlink/streamlink), [yt-dlp](https://github.com/yt-dlp/yt-dlp) y
[OBS Studio](https://obsproject.com/) son herramientas maduras y capaces. StreamRecorderApp no
sustituye su alcance completo: empaqueta el flujo de trabajo siempre encendido para una tarea
concreta.

| | **StreamRecorderApp** | **Streamlink** | **yt-dlp** | **OBS Studio** |
| --- | --- | --- | --- | --- |
| Tarea principal | Vigilar una lista y grabar directos cam públicos | Extraer, reproducir o grabar una URL | Descargar y extraer de sitios | Producción y grabación en directo |
| Empieza solo cuando un modelo entra en directo | Sí | Con scripts (`--retry-streams`, cron) | Con scripts (`--wait-for-video`) | No |
| Lista de seguimiento y prioridades integradas | Sí | No | No | No |
| Varios modelos en una sola app de escritorio | Sí | Por proceso o script | Por proceso o script | Por escena, manual |
| Visor en cuadrícula | Nueve cámaras | No | No | Sí, escenas |
| Renderizado y biblioteca | Sí (MP4, copia o GPU/CPU) | Solo salida de grabación | Solo salida de descarga | Grabación, sin biblioteca |
| Licencia | GPL-3.0 | BSD-2-Clause | Unlicense/binarios GPL | GPL-2.0-or-later |
| Plataformas incluidas | Chaturbate, Stripchat, AmateurTV, CamSoda | Muchas mediante plugins | Más de 1600 extractores | Captura RTMP/HLS/WebRTC |

## Cuándo encaja cada uno

- **StreamRecorderApp:** quieres una app de escritorio con lista de modelos, grabación automática
  en cuatro plataformas cam, biblioteca local de MP4 y sin programar.
- **Streamlink:** sobre todo ves o programas un directo cada vez y quieres su amplio ecosistema
  de plugins.
- **yt-dlp:** necesitas su enorme catálogo de extractores para descargas y alguna captura de
  directos.
- **OBS Studio:** quieres escenas, superposiciones, producción manual y grabación en un estudio.

La cobertura de plataformas de StreamRecorderApp es intencionadamente reducida. No elude DRM ni
salas privadas y su salida son archivos MP4 estándar que puedes mover donde quieras. Consulta
[Grabación responsable](/docs/responsible-use) y
[Open source y autoalojado](/docs/self-hosted).
