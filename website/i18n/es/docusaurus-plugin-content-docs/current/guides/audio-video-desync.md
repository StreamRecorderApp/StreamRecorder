---
title: "Audio y vídeo desincronizados: causas y soluciones"
sidebar_position: 6
slug: /guides/audio-video-desync
description: Por qué un directo grabado puede desincronizar audio y vídeo, cómo alinea StreamRecorder las pistas y qué comprobar.
keywords:
  - audio y vídeo desincronizados grabación
  - desincronización StreamRecorder
  - sincronización labial grabación directo
  - pistas de audio y vídeo separadas
  - sincronización de audio Chaturbate
  - retraso de audio en MP4
---

# Audio y vídeo desincronizados en las grabaciones: causas y soluciones

Una grabación puede mostrar el audio adelantado o retrasado respecto a la imagen cuando la
plataforma envía el vídeo y el audio como listas de reproducción separadas, cuando las marcas de
tiempo saltan tras un reinicio de la emisión o cuando faltan fragmentos. StreamRecorder gestiona
los casos habituales durante la unión, pero el resultado también depende de la emisión de origen,
del modo de renderizado y del reproductor. Esta guía explica qué ocurre por debajo y qué hacer si
un vídeo terminado sigue desincronizado.

## Por qué los directos pierden la sincronización

- **Pistas separadas.** Chaturbate envía el vídeo y el audio como dos listas de reproducción HLS.
  Cada una tiene su propia secuencia y sus propias marcas de tiempo; los primeros fragmentos de
  vídeo y de audio pueden no empezar exactamente en el mismo momento.
- **Reinicios de la plataforma.** Cuando el modelo se reconecta, la plataforma puede reiniciar las
  marcas de tiempo a cero o cambiar a una URL nueva. Sin corrección, la unión saltaría hacia atrás
  o se congelaría.
- **Fragmentos perdidos.** Un segmento perdido crea un hueco en una pista. Cerrarlo solo en un lado
  desplazaría el audio respecto al vídeo; por eso el motor solo cierra los huecos que coinciden en
  todas las pistas observadas.
- **Reconexiones y uniones.** Una sesión dividida en partes puede unirse con el siguiente clip
  cuando el modelo vuelve dentro del margen de unión.
- **Comportamiento del reproductor.** Algunos reproductores almacenan en caché o buscan de forma
  distinta en archivos MP4 en modo copia. Comprueba el mismo archivo en mpv o VLC antes de dar por
  hecho que el archivo está mal.

## Qué hace StreamRecorder automáticamente

- **Mantiene el desplazamiento de cada pista de origen.** Desde la **0.14.5**, la unión final
  conserva el desplazamiento de origen con `-itsoffset` para que el tiempo relativo de vídeo y
  audio no se reinicie a cero.
- **Corrige los reinicios de tiempo de la emisión.** El modo copia detecta las marcas de tiempo
  que vuelven a cero en cada pista y desplaza los fragmentos siguientes para que la grabación
  continúe en orden.
- **Solo cierra los huecos compartidos.** Cuando el vídeo y el audio tienen el mismo hueco en el
  mismo punto, se cierra para ambos. Cuando el hueco difiere entre pistas, se deja abierto para
  evitar desplazar el audio respecto al vídeo; el registro lo indica.
- **Registra las decisiones** en `Sistema → Registro` y **Actividad**:
  - `fixed N stream time restart(s)` / `corregidos N reinicio(s) de tiempo de la emisión`;
  - `closed N time gap(s) ...` / `cerrado(s) N hueco(s) de tiempo ...`;
  - `time gap ... left open` / `hueco de tiempo ... sin cerrar`.

## Qué comprobar si un vídeo está desincronizado

1. **Actualiza a 0.14.6 o posterior** (incluye la corrección del desplazamiento A/V de la 0.14.5 y
   las correcciones de estabilidad de la 0.14.6). Consulta [Actualizaciones](/docs/updates).
2. **Reproduce el archivo en un segundo reproductor.** Prueba VLC o mpv y busca cerca del inicio,
   en la mitad y cerca del final. Si solo falla un reproductor, es un problema del reproductor.
3. **Quédate en Unir sin recodificar.** Es el valor predeterminado `render_mode: copy` y el modo
   que conserva las marcas de tiempo originales y aplica las correcciones de desplazamiento y de
   huecos. Recodificar con la GPU cambia el códec y el tamaño; no es una herramienta para reparar
   la sincronización.
4. **Revisa el registro de esa sesión.** Busca el nombre de la sesión y las líneas de hueco de
   tiempo de la sección anterior. Una línea `time gap ... left open` indica un hueco que solo
   afectó a una pista o una grabación de audio separada, lo que puede aparecer como una pausa en
   ese clip.
5. **Comprueba la emisión de origen.** Si la emisión del modelo ya está desincronizada en un
   navegador (algunas cámaras o configuraciones de OBS empiezan mal alineadas), la grabación
   conserva ese comportamiento.
6. **Evita mover o editar la sesión mientras se renderiza.** Deja que termine el renderizado y
   después reproduce el MP4 en **Renderizado → Terminados** o en **Biblioteca**.

## Cuándo informar de una desincronización

Si una grabación nueva en la **0.14.6 o posterior** tiene el audio y el vídeo claramente
desincronizados tanto en VLC como en mpv, abre una
[incidencia](https://github.com/StreamRecorderApp/StreamRecorder/issues/new/choose) e incluye:

- la versión de StreamRecorder, el sistema operativo, la plataforma y el ajuste de calidad de
  grabación;
- el nombre de la sesión o del archivo (la marca de tiempo del nombre identifica las líneas del
  registro);
- si ocurre desde el principio o después de un momento concreto (un hueco, una reconexión, un
  salto en la reproducción);
- las líneas del registro que mencionan `time gap`, `continuity gap`, `restart` u `offset` para
  esa sesión;
- el reproductor o reproductores probados y si volver a renderizar cambia algo.

Elimina las URL de emisión, los tokens y las cookies del registro antes de compartirlo. Conserva
la carpeta temporal de la sesión si todavía existe: es la mejor evidencia para reproducir la línea
de tiempo.

## Relacionado

- [Renderizado](/docs/rendering#timestamp-gaps-and-stream-restarts)
- [Comportamiento de la grabación](/docs/recording)
- [Huecos de continuidad en las grabaciones](/docs/guides/continuity-gaps)
- [Solución de problemas](/docs/troubleshooting)
- [Registro de cambios](https://github.com/StreamRecorderApp/StreamRecorder/blob/main/CHANGELOG.md)
