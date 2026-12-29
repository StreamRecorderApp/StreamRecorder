---
title: Privacidad
sidebar_position: 11
description: Qué recopilan (y qué no) StreamRecorder y este sitio web.
---

# Privacidad y flujo de datos

## Resumen

- **La aplicación no tiene telemetría, ni cuentas, ni servicio en la nube.** No envía datos de
  uso, analítica ni informes de errores a StreamRecorderApp.
- **Esta web de documentación usa GoatCounter sin cookies.** Es independiente de la aplicación de
  escritorio y se explica abajo.

## La aplicación

StreamRecorder se ejecuta en tu máquina. Qué sale de ella y por qué:

| Destino | Cuándo | Datos enviados |
| --- | --- | --- |
| Plataformas compatibles (Chaturbate, Stripchat, AmateurTV, CamSoda) | Con la vigilancia activada o al abrir un directo o perfil público | Peticiones HTTPS normales a páginas públicas, estado de la sala, listas, segmentos, fotos y campos públicos del perfil |
| Servidores de fotos y portadas públicas | Al ver un perfil público o una portada | Petición HTTPS normal de ese recurso público |
| GitHub Releases | Comprobación o instalación de actualizaciones | Una petición HTTPS normal; la aplicación no añade cuentas ni datos personales |
| URL de webhook o proxy que configures | Solo si lo activaste en Ajustes | El contenido configurado o el tráfico enrutado |

Todo lo demás se queda en tu carpeta de datos local:

- **Modelos y ajustes:** `models.db`, `config.yaml`, archivos JSON de metadatos de la biblioteca y
  estado de la aplicación.
- **Grabaciones:** archivos MP4 en la carpeta que elijas.
- **Registros:** líneas locales de Actividad y Sistema; revísalas antes de publicarlas en una
  incidencia.
- **Caché de perfiles públicos:** campos públicos del perfil (incluidos nombre real y fecha de
  nacimiento cuando la plataforma los publica), fotos y portadas públicas. Puedes borrarla desde
  la carpeta de datos o eliminando los archivos de caché.
- **Autenticación:** el token del motor local se guarda en local. La API local escucha en
  `127.0.0.1` y rechaza cabeceras `Origin` externas; si autoalojas con Docker y expones el panel,
  protégelo como se indica en [Open source y autoalojado](/docs/self-hosted).

La aplicación graba **solo salas públicas** y no ofrece proxy de salas privadas, saltos de pago ni
elusión de DRM. Las grabaciones pueden contener datos personales de terceros: eres responsable de
cómo las almacenas, compartes o publicas, y de cumplir los términos de la plataforma y la ley
local. Consulta [Grabación responsable](/docs/responsible-use).

## Esta web de documentación

El sitio está alojado en GitHub Pages. Utiliza [GoatCounter](https://www.goatcounter.com/), un
servicio de analítica respetuoso con la privacidad:

- sin cookies y sin huella digital del navegador;
- páginas vistas, referentes y eventos de descarga agregados, sin almacenar direcciones IP;
- los datos no se venden ni se comparten.

GitHub puede mantener registros técnicos (como direcciones IP) según se describe en
[la declaración de privacidad de GitHub](https://docs.github.com/site-policy/privacy-policies/github-general-privacy-statement).

La web también incluye un pequeño script que registra un evento de descarga al seguir un enlace a
GitHub Releases, atribuido a un parámetro de campaña UTM si existe. No lee ni guarda datos
personales.

## Contacto

¿Tienes preguntas o solicitudes sobre datos? Abre una incidencia en
[github.com/StreamRecorderApp/StreamRecorder](https://github.com/StreamRecorderApp/StreamRecorder/issues)
o consulta [Acerca de y contacto](/docs/about).
