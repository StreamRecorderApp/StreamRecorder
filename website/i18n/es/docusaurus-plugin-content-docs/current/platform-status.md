---
title: Estado de soporte de plataformas
sidebar_position: 6
slug: /platform-status
description: Matriz de soporte y fecha de revisión de Chaturbate, Stripchat, AmateurTV y CamSoda en StreamRecorderApp.
---

# Estado de soporte de plataformas

Esta tabla recoge lo que los adaptadores de StreamRecorderApp documentan y prueban como soporte,
revisado frente al repositorio y las páginas públicas de las plataformas el **1 de enero de
2027**. Las plataformas cambian sus API sin avisar: esto es un registro de transparencia, no una
garantía de que cada sala se grabe en todo momento.

| Plataforma | Grabación pública | Visor en directo | Límites conocidos | Guía |
| --- | --- | --- | --- | --- |
| Chaturbate | Sí | Sí, con audio separado | Límites de peticiones (HTTP 429), enlaces de un solo uso, comprobación estricta de TLS | [Guía de Chaturbate](/docs/record-chaturbate) |
| Stripchat | Sí | Sí | URL localizadas; algunas salas usan tokens que caducan y reconectan | [Guía de Stripchat](/docs/record-stripchat) |
| AmateurTV | Sí | Sí | Salas públicas SAMPLE-AES y EasyStream; ffmpeg captura y descifra el HLS | [Guía de AmateurTV](/docs/record-amateurtv) |
| CamSoda | Sí | Sí | Comprobación estricta de huella TLS; la página de la sala puede responder 403 o desafío | [Guía de CamSoda](/docs/record-camsoda) |

## Lo que nunca se admite

Las salas privadas, con contraseña, de pago por ticket, spy, bloqueadas geográficamente,
eliminadas o de pago quedan fuera de alcance. La aplicación no elude DRM, cuentas ni pagos y no
ofrece proxy de salas privadas.

## Última verificación

- Contenido web y enlaces a términos de plataformas revisados: **29 de diciembre de 2026**.
- Guías de HTTP 403/410 y huecos de continuidad revisadas: **29 de diciembre de 2026**.
- Si una plataforma cambia, consulta [Solución de problemas](/docs/troubleshooting),
  [Errores HTTP 403 y 410](/docs/guides/http-403-410) y
  [GitHub Issues](https://github.com/StreamRecorderApp/StreamRecorder/issues) antes de dar por
  hecho un error nuevo.

## Uso responsable

Que sea público no significa permiso para grabar. Consulta
[Grabación responsable](/docs/responsible-use) para el aviso 18+, los derechos de las creadoras
y los enlaces a los términos oficiales de las plataformas.
