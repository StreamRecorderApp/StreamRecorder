---
title: 'StreamRecorder 0.10.12: ordena el visor en directo'
description: Arrastra los recuadros para elegir el orden de tus cámaras, comprueba cuándo se detiene un directo en lugar de ver una imagen congelada y varias mejoras de seguridad en el motor.
date: 2026-12-09T15:00:00+01:00
slug: streamrecorder-0-10-12
authors:
  - streamrecorder
tags: [release, live viewer, security]
---

El visor en directo ya te permite decidir dónde va cada cámara. Arrastra un recuadro sobre otro y
se intercambian las posiciones; las pestañas de abajo siguen el mismo orden y conservan su
numeración del 1 al 4, de modo que los atajos de teclado siempre coinciden con la cuadrícula. Se
puede arrastrar desde cualquier punto del recuadro, y los vídeos siguen reproduciéndose mientras se
mueven porque solo cambia su posición visual.

<!-- truncate -->

## Cuando se detiene un directo

Antes, un recuadro seguía mostrando el último fotograma cuando la modelo pasaba a privado, se
desconectaba o fallaba la red. Ahora indica lo que ha ocurrido sobre esa imagen congelada y ofrece
**Reintentar**. El recuadro también reintenta por su cuenta con un enlace nuevo y, si la grabación
se reinicia con otro nombre de sesión, sigue la nueva sesión en lugar de quedarse en la antigua.

También se incluye la corrección de la `0.10.11`: el actualizador integrado en la aplicación puede
volver a leer el manifiesto de versiones, así que **Buscar actualizaciones** ya no falla con
«Could not fetch a valid release JSON».

## Un motor más protegido

Desde la `0.10.8` el motor exige un token por proceso en cada solicitud a la API y a la biblioteca,
de modo que otros programas y sitios web locales no pueden controlar el grabador a través de
`127.0.0.1`. Los nombres de los modelos se validan antes de convertirse en nombres de archivo o
carpeta, la limpieza automática vuelve a comprobar cada vídeo antes de borrarlo, el proxy en
directo rechaza destinos de la red local y el archivo de configuración se escribe de forma atómica.

## Consíguelo

Descarga la `0.10.12` desde [GitHub Releases](https://github.com/StreamRecorderApp/StreamRecorder/releases/latest)
para Windows, macOS (Apple Silicon) o Linux, o consulta la [guía de instalación](/docs/install). En
Arch Linux la versión también incluye un paquete `streamrecorder-bin` listo para `sudo pacman -U`.
La [documentación del visor en directo](/docs/live-viewer) explica la nueva organización y el
comportamiento de reintento.
