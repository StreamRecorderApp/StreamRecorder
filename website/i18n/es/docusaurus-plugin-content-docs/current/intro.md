---
title: "Documentación de StreamRecorder: instalación y guías"
sidebar_label: Descripción general
sidebar_position: 1
slug: /
description: Qué graba StreamRecorderApp, cómo encajan el motor y la app de escritorio y dónde encontrar guías de instalación y plataformas.
---

# Documentación de StreamRecorder

StreamRecorder es un grabador de streams en directo para **Chaturbate**, **Stripchat**, **AmateurTV** y
**CamSoda**. Vigila los modelos que elijas, graba cuando están en directo y en público, une los
fragmentos en archivos MP4 y te ofrece una biblioteca para reproducirlos, organizarlos y limpiarlos.

Tiene dos partes:

- un **motor en Python** que se encarga de vigilar, grabar, renderizar y servir;
- una **aplicación de escritorio** creada con Tauri y Svelte para Windows, macOS y Linux, con el
  espacio de trabajo Ledger.

Puedes usar la aplicación de escritorio, ejecutar el motor sin interfaz o ambas cosas.

:::note
**Que sea público no significa permiso para grabar.** Usa StreamRecorder solo con contenido que
tengas permiso para grabar, respeta los términos de las plataformas y la ley de tu país, y lee la
[guía de grabación responsable](/docs/responsible-use). 18+.
:::

## Qué hace

- Vigila los modelos de `models.yaml` y graba cuando están en directo y en público.
- Guarda el stream en segmentos, de modo que una interrupción, un cierre inesperado o un corte de
  luz no suponga perderlo todo.
- Une los fragmentos en un MP4, ya sea remuxeando sin recodificar o recodificando con la GPU cuando
  esté disponible (NVENC, AMD AMF, Intel Quick Sync, VA-API o VideoToolbox) y con la CPU como
  alternativa (H.264, HEVC o AV1).
- Mantiene una biblioteca con miniaturas, un reproductor integrado, puntos de reanudación,
  favoritos, listas de reproducción, etiquetas, estadísticas, una vista de no vistos y limpieza
  automática.
- Abre hasta nueve streams en directo en una cuadrícula desde la sección **Visor**, con conjuntos
  de cámaras guardados y un selector de calidad mientras las grabaciones continúan en segundo plano.
- Organiza la aplicación en el espacio de trabajo **Ledger**: Vista general, En directo, Visor,
  Modelos, Biblioteca, Renderizado, Actividad, Programación, Estadísticas, Sistema y Ajustes, con
  temas OLED, Oscuro y Claro y navegación lateral o superior.
- Encuentra un modelo exacto pegando un enlace de sala en un cuadro de búsqueda, incluso cuando el
  mismo nombre de usuario existe en otra plataforma.
- Descifra streams que usan una clave pública (AmateurTV HLS SAMPLE-AES y EasyStream ClearKey).
- Se actualiza desde la propia aplicación en el canal estable o beta, con las notas de versión
  renderizadas en el idioma seleccionado.
- Habla español e inglés; la interfaz, los registros, las notificaciones, el menú de la bandeja y
  las notas de actualización siguen el idioma de la aplicación, que por defecto sigue el idioma del
  sistema.

## Plataformas compatibles

| Plataforma | Grabación | Visor en directo | Notas |
| --- | --- | --- | --- |
| [Chaturbate](/docs/record-chaturbate) | Sí | Sí, con audio | Los enlaces de stream de un solo uso se solicitan de nuevo para el visor. |
| [Stripchat](/docs/record-stripchat) | Sí | Sí | Se aceptan URL de sala con prefijo de idioma, como `/es/user`. |
| [AmateurTV](/docs/record-amateurtv) | Sí | Sí | El motor descifra los streams HLS públicos. |
| [CamSoda](/docs/record-camsoda) | Sí | Sí | La grabación usa la API de streams de la plataforma. |

El comportamiento exacto depende de la plataforma. Una sala privada, protegida con contraseña,
bloqueada por geolocalización o eliminada no se puede grabar.

## Cómo funciona

1. **Vigilar.** El motor comprueba tus modelos habilitados cada `check_interval_seconds`.
2. **Grabar.** Cuando un modelo está en directo, el adaptador de la plataforma resuelve el stream.
   Las salas HLS estándar se descargan en hilos de trabajo y cada segmento se valida y escribe en
   la carpeta temporal; la captura HLS de AmateurTV usa ffmpeg.
3. **Renderizar.** Cuando termina el stream (o se detiene el grabador), los segmentos se unen en un
   MP4 en la carpeta de grabaciones.
4. **Organizar.** La biblioteca analiza esa carpeta, crea miniaturas y te permite reproducir,
   marcar como favorito, añadir a listas de reproducción, consultar estadísticas y limpiar.

## Dos formas de ejecutarlo

### Aplicación de escritorio

La aplicación inicia el motor como sidecar, muestra la interfaz y gestiona el icono de la bandeja,
las notificaciones y las actualizaciones. Es la opción habitual para la mayoría de la gente.

[Instalar la aplicación de escritorio →](/docs/install)

### Solo el motor

El motor expone una API HTTP local y puede ejecutarse sin la aplicación de escritorio. Resulta útil
en un servidor, en un contenedor o durante el desarrollo.

[Ejecutar el motor →](/docs/cli)

## Requisitos

Para los instaladores precompilados, solo necesitas un sistema operativo compatible:

- Windows 10 o posterior
- macOS 11 o posterior
- Una distribución moderna de Linux con WebKitGTK

Para ejecutarlo desde el código fuente necesitas Python 3.12 o posterior, Node 20 o posterior, Rust
estable y ffmpeg/ffprobe. La compilación para Windows incluye ffmpeg; macOS y Linux usan el ffmpeg
del sistema.

[Compilar desde el código fuente →](/docs/build)

## Dónde continuar

- [Instala StreamRecorder](/docs/install) y ejecútalo por primera vez.
- [Recorre el espacio de trabajo Ledger](/docs/workspace): secciones, temas, búsqueda e idiomas.
- [Añade tu primer modelo](/docs/quickstart) y empieza a vigilar.
- [Entiende los ajustes](/docs/settings) antes de dejarlo funcionando durante días.
- [Sigue las guías prácticas](/docs/guides/install-streamrecorder): instalar, primer segmento,
  visor, errores HTTP 403/410, huecos de continuidad y sincronización de audio y vídeo.
- [Soluciona un problema](/docs/troubleshooting) si una grabación o un renderizado no se comporta
  como esperas.
