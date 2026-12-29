---
title: "Huecos de continuidad en grabaciones: causas y solución"
sidebar_position: 5
slug: /guides/continuity-gaps
description: Entiende las líneas de hueco en los registros de StreamRecorder, por qué faltan fragmentos HLS y cómo cierra el render.
keywords:
  - hueco de continuidad en vídeo
  - segmento HLS perdido
  - hueco en StreamRecorder
  - grabación de directo congelada
  - fragmentos HLS perdidos
---

# Huecos de continuidad en las grabaciones: causas y cómo reducirlos

Un **hueco de continuidad** significa que uno o varios segmentos HLS no se pudieron descargar
antes de salir de la ventana de la lista de reproducción de la plataforma. La grabación continúa,
pero las piezas que faltan pueden aparecer como un salto breve o una pausa en el MP4 final.
StreamRecorder registra cada hueco con la sesión, la pista, el número de segmento, la duración
aproximada y el último error para que puedas saber qué ocurrió.

## Cómo leer la línea del registro

Busca en **Actividad** o **Sistema → Registro** `continuity gap` o su equivalente localizado (por
ejemplo, `hueco de continuidad` en un registro en español). Una línea completa indica:

- la sesión y la pista (`video` o `audio`);
- el número de secuencia del segmento que falta;
- la duración aproximada del hueco;
- el último error, como `HTTP 403`, `HTTP 404`, `HTTP 410`, un tiempo de espera agotado o un
  reinicio de conexión.

Líneas relacionadas:

- `segment N recovered after N attempt(s)` — el fragmento falló al principio, pero llegó en un
  reintento. No es un hueco en el archivo final.
- `continuity gap ... missing segment N` — el fragmento salió de la ventana antes de que se
  pudiera guardar.
- `fixed N stream time restart(s)` — la plataforma reinició su línea de tiempo y el renderizado
  volvió a colocarla en su sitio.
- `closed N time gap(s) ... to prevent the video from freezing` — todas las pistas observadas
  tenían el mismo hueco, así que el renderizado lo eliminó de todas ellas.
- `time gap ... left open` — el hueco afectaba solo a algunas pistas o el audio está separado; el
  renderizado lo dejó intacto para evitar desincronizar el audio y el vídeo.

Cada hueco es independiente: un fragmento perdido no corrompe el resto del archivo. Revisa el
vídeo en la zona de la hora registrada para ver hasta qué punto resulta perceptible.

## Por qué se pierden fragmentos

1. **Caídas de red o internet lento.** La ventana de segmentos es corta; una descarga que empieza
   tarde puede terminar cuando la lista de reproducción ya ha avanzado.
2. **Errores de la plataforma o de la CDN (403, 404, 410, tiempos de espera agotados).** Los
   tokens rotan, los nodos perimetrales fallan o la emisión del modelo se reinicia. Consulta
   [Errores HTTP 403 y 410](/docs/guides/http-403-410).
3. **Demasiadas grabaciones simultáneas.** Si el ancho de banda, la CPU o el disco temporal no
   dan abasto, cada sesión tarda más en descargar sus fragmentos y caducan más.
4. **Disco temporal lento u ocupado.** Los discos HDD, las unidades de red o un disco que también
   hace renderizados o copias pesadas pueden retrasar las escrituras y el bucle de eventos. Mantén
   la carpeta de temporales en un SSD o NVMe y deja algo de espacio libre.
5. **Versiones antiguas con trabajo bloqueante en el bucle de eventos.** StreamRecorder **0.14.6**
   sacó los escaneos síncronos de disco del bucle del motor y almacenó en búfer el registro del
   motor para evitar paradas de varios segundos que provocaban huecos masivos. Actualiza si tienes
   una compilación anterior.
6. **Emisiones atascadas y reinicios del vigilante.** Una emisión que deja de enviar datos durante
   `stall_seconds` (90 s de forma predeterminada) se cierra y se vuelve a abrir; el hueco entre la
   sesión antigua y la nueva puede quedar en el archivo final a menos que la unión lo cierre.

## Cómo reducir los huecos

- **Actualiza a 0.14.6 o posterior** si aún no lo has hecho.
- **Baja la calidad de grabación** si tu conexión es el cuello de botella: en **Ajustes →
  Grabación → Calidad de grabación**, elige un límite de altura como `720p` en lugar de
  **Mejor resolución disponible**. Los segmentos más pequeños llegan antes. El motor también prueba
  la siguiente variante si falla la elegida.
- **Limita las grabaciones simultáneas** a lo que tu conexión y tu disco puedan sostener. Usa
  **Máximo de grabaciones simultáneas** y las prioridades alta y baja para que los modelos
  importantes vayan primero.
- **Usa un disco temporal rápido** (SSD o NVMe), separado del disco de grabaciones si es posible,
  y no renderices muchas sesiones grandes mientras se capturan muchos directos.
- **Prefiere una conexión por cable**, evita VPN y proxies que añadan latencia o provoquen
  bloqueos de la CDN, y mantén algo de espacio libre por encima del margen de protección
  (`min_free_gb`, 20 GB de forma predeterminada).
- **Revisa el intervalo.** Con muchos modelos, 30–60 segundos evita los límites de tasa; con una
  lista pequeña, un intervalo más corto puede iniciar sesiones antes.
- **No ejecutes dos motores** con los mismos modelos; compiten por los mismos enlaces y el mismo
  ancho de banda.

## Qué hace el renderizado con los huecos

Cuando termina una grabación, el modo predeterminado **Unir sin recodificar** une los fragmentos:

- Si la plataforma reinició la emisión y las marcas de tiempo volvieron a cero, el modo copia
  desplaza los fragmentos siguientes para que la reproducción continúe en lugar de atascarse.
- Si el vídeo y el audio tienen el mismo hueco en el mismo punto, el renderizado lo cierra para
  ambos y el vídeo se salta el tiempo vacío sin congelarse.
- Si solo una pista tiene el hueco, o el audio se graba por separado, el renderizado lo deja
  abierto y lo registra, porque cerrarlo en un solo lado desplazaría el audio respecto al vídeo.
  El resultado puede mostrar una pausa breve o un salto de audio.
- Los fragmentos perdidos no se pueden descargar más tarde una vez que han salido de la ventana
  de la lista de reproducción de la plataforma. Conservar la grabación de origen y la sesión
  temporal te permite inspeccionar o recortar manualmente el resultado si un solo hueco importa.

## Cuándo informar del problema

Abre una [incidencia](https://github.com/StreamRecorderApp/StreamRecorder/issues/new/choose) si
ves muchos huecos de continuidad entre sesiones con una conexión estable, sobre todo si el
registro muestra bloqueos largos del motor (`Motor bloqueado` / `Engine blocked`) o errores
repetidos de la CDN. Adjunta:

- la versión de StreamRecorder, el sistema operativo, la plataforma y el tipo de conexión;
- las líneas `continuity gap` con las marcas de tiempo y los nombres de sesión;
- cuántos modelos se estaban grabando al mismo tiempo;
- fragmentos de **Actividad** o de `engine.log` (elimina las URL de emisión y los tokens).

## Relacionado

- [Comportamiento de la grabación](/docs/recording)
- [Renderizado y huecos de la línea de tiempo](/docs/rendering#timestamp-gaps-and-stream-restarts)
- [Errores HTTP 403 y 410](/docs/guides/http-403-410)
- [Audio y vídeo desincronizados](/docs/guides/audio-video-desync)
- [Solución de problemas](/docs/troubleshooting)
- [Registro de cambios](https://github.com/StreamRecorderApp/StreamRecorder/blob/main/CHANGELOG.md)
