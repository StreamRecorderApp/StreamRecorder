---
title: Cómo grabar un directo desde el primer segmento
sidebar_position: 2
slug: /guides/record-from-first-segment
description: Haz que StreamRecorder empiece a capturar en cuanto el modelo se pone en directo, entiende cómo se guarda el primer segmento HLS y arregla grabaciones que empiezan tarde o no empiezan.
keywords:
  - grabar directo desde el principio
  - grabar HLS desde el primer segmento
  - StreamRecorder primer segmento
  - empezar a grabar cuando el modelo se pone en directo
  - grabador automático de directos
---

# Cómo grabar un directo desde el primer segmento

StreamRecorder captura la propia emisión, no la pantalla. Descarga los fragmentos HLS que publica
la plataforma a medida que aparecen, así que el primer fragmento de una sesión se escribe en la
carpeta temporal a los pocos segundos de que el motor inicie la captura. Esta guía muestra cómo
conseguir que el inicio sea lo más temprano posible y cómo comprobar que ha funcionado.

## Qué significa «desde el primer segmento»

Cuando un modelo que sigues se pone en directo, el motor lo detecta en su siguiente ciclo de
vigilancia. Resuelve el enlace de la emisión, abre una sesión y empieza a guardar los segmentos
multimedia de la plataforma de inmediato:

```text
<temp_dir>/<user>-<Platform>-<date>T<time><tz>/video/000001.m4s
<temp_dir>/<user>-<Platform>-<date>T<time><tz>/audio/000001.m4s
```

- El motor no graba tu pantalla ni recodifica durante la captura.
- Los segmentos se escriben de forma continua en disco, no se acumulan en memoria. Si la app o el
  ordenador se detienen, se pierden como mucho los últimos segundos y la sesión se puede recuperar
  en el siguiente arranque.
- StreamRecorder no puede capturar vídeo anterior al inicio de la sesión. Si la emisión llevaba
  diez minutos en marcha cuando la app la detectó, esos diez minutos no están disponibles en la
  lista HLS en directo. El primer segmento capturado es el primero que la plataforma sirve después
  de abrir la sesión.

## Conseguir que la captura empiece antes

1. **Añade el modelo una vez y mantén la vigilancia activada.** La píldora de la barra superior
   debe decir **Vigilando**. Si dice **Vigilancia detenida**, no se inician grabaciones nuevas.
   Consulta el [Inicio rápido](/docs/quickstart).
2. **Usa un intervalo de comprobación suficientemente corto.** El valor predeterminado es 30
   segundos (`check_interval_seconds`). Con una lista pequeña puedes bajarlo a 15–20 segundos para
   detectar antes las emisiones. En Chaturbate, intervalos muy cortos con muchos modelos provocan
   límites HTTP 429; con una lista larga mantén 30–60 segundos y deja margen.
3. **Deja sitio para las grabaciones.** Si **Máximo de grabaciones simultáneas** está configurado y
   lleno, un modelo nuevo espera o interrumpe a otro de menor prioridad. Sube el límite o da al
   modelo prioridad **alta** para que empiece primero.
4. **Que no lo oculte el modo solo.** El modo solo graba únicamente los modelos seleccionados hasta
   que pulsas **Volver a todos**. **Horario** también bloquea nuevas grabaciones fuera de su
   franja horaria.
5. **Revisa la protección de espacio en disco.** No se inician grabaciones nuevas cuando al disco
   temporal le quedan menos de `min_free_gb` (20 GB de forma predeterminada) libres.
6. **Mantén la carpeta temporal en un disco rápido.** Usa un SSD/NVMe y evita renderizar sesiones
   pesadas en el mismo disco lento mientras estás capturando.

## Grabar un solo directo ahora

Si no quieres añadir el modelo a la lista de vigilancia, abre **Directo** y usa **Grabar ahora**
junto a **Añadir**. Pega una URL de sala (o una lista HLS directa que termine en `.m3u8`) y pulsa
**Grabar ahora**. Graba esa URL una sola vez por el proceso normal de segmentos, unión y biblioteca.
La vigilancia debe estar activada, porque el motor reutiliza sus conectores.

## Comprobar que la grabación ha empezado

- **Directo** cambia la fila a **Grabando** y muestra los contadores de segmentos de vídeo y audio.
- **Resumen** lista las grabaciones activas; **Renderizado → Ahora** muestra la sesión en detalle.
- **Actividad** y **Sistema → Registro** muestran el inicio de la sesión y cualquier aviso de la
  emisión o HTTP.
- La carpeta temporal contiene las carpetas `video/` y `audio/` con archivos de segmentos que van
  creciendo.

Cuando termina la emisión o el vigilante la reinicia, la sesión pasa a la cola de renderizado. Con
el modo predeterminado **Unir sin recodificar**, el MP4 tarda segundos en estar listo y aparece en
**Biblioteca**.

## Qué ocurre durante las interrupciones

- **Periodo de gracia** (40 s de forma predeterminada): si no llegan segmentos nuevos, el motor
  espera este tiempo antes de considerar terminada la emisión.
- **Vigilante de atascos** (90 s de forma predeterminada): si la emisión se atasca mientras debería
  seguir en directo, el motor cierra la sesión y la reabre de inmediato sin esperar a la siguiente
  comprobación.
- **Separación para unir** (10 min de forma predeterminada): los clips del mismo modelo separados
  por una pausa corta se pueden unir en un único MP4 final si el códec y la resolución coinciden.
- **Recuperación tras un cierre inesperado**: las sesiones que quedan en la carpeta temporal se
  detectan al arrancar y cada 45 segundos, y se ponen en cola. También puedes pulsar **Buscar
  temporales** en **Renderizado**.

## Solución de problemas {#troubleshooting}

### La grabación empieza tarde

Suele ser el intervalo de vigilancia: con un intervalo de 30 segundos, el motor puede tardar hasta
medio minuto en detectar una emisión nueva, más un momento para resolver el enlace multimedia. Baja
`check_interval_seconds` solo si tu lista de modelos es pequeña y revisa **Sistema → Registro** por
si hay errores HTTP o límites en ese momento.

### No empieza nada

1. Confirma que **Vigilando** está activo y que el modelo está habilitado y es público.
2. Revisa el estado del modelo: las salas privadas, con contraseña, desconectadas o bloqueadas por
   región no se pueden grabar.
3. Comprueba el límite de grabaciones, el modo solo, el horario y la protección de espacio libre.
4. Busca mensajes HTTP 403/410/429 en **Actividad** o **Sistema → Registro**; consulta
   [Errores HTTP 403 y 410](/docs/guides/http-403-410).
5. Asegúrate de que ffmpeg está disponible:
   [Solución de problemas](/docs/troubleshooting#ffmpeg-is-not-found).

### Aparece un hueco en la grabación

Un fragmento HLS perdido se registra como hueco de continuidad. Consulta
[Huecos de continuidad en las grabaciones](/docs/guides/continuity-gaps) para entender cada línea
y cómo reducirlos.

## Relacionado

- [Comportamiento de la grabación](/docs/recording)
- [Renderizado](/docs/rendering)
- [Inicio rápido](/docs/quickstart)
- [Cómo se organiza el espacio de trabajo](/docs/workspace)
