---
title: Renderizado
sidebar_position: 6
description: Convierte los segmentos grabados en archivos MP4 con el modo copia o recodificación por GPU.
---

# Renderizado

Cuando termina una grabación, el motor pone la sesión en cola para renderizarla. El renderizado une los segmentos
en un único MP4, aplica las reglas de nombres y carpetas e informa del resultado en la vista **Renderizado**
y en la **Biblioteca**.

## Dos modos de renderizado

### Unir sin recodificar (predeterminado)

`render_mode: copy`

- Une los segmentos sin decodificar ni recodificar.
- Casi instantáneo y sin pérdida.
- Conserva el códec y la calidad de la emisión original.
- Funciona en cualquier máquina, con o sin GPU.
- Solo puede unir fragmentos con el mismo códec y parámetros compatibles.

Es la mejor opción para la mayoría de la gente. La salida es la emisión tal como llegó.

### Huecos de marcas de tiempo y reinicios de emisión {#timestamp-gaps-and-stream-restarts}

Cuando la plataforma reinicia una emisión, las marcas de tiempo de los fragmentos pueden volver a cero. El modo copia
lo detecta por pista y desplaza los fragmentos siguientes para que la grabación continúe donde
se quedó en lugar de atascarse.

Si faltan fragmentos, las marcas de tiempo saltan hacia delante. Cuando todas las pistas observadas (por ejemplo,
vídeo y audio) tienen el mismo hueco en el mismo punto, el motor lo cierra para todas ellas de modo que el
reproductor no se congele con una imagen fija mientras la línea de tiempo avanza. Cuando el hueco difiere
entre pistas no se modifica, para evitar desincronizar audio y vídeo.

Ambos casos se registran con la sesión y la pista:

- `corregidos N reinicio(s) de tiempo de la emisión` para los reinicios corregidos.
- `cerrado(s) N hueco(s) de tiempo ... para evitar que el vídeo se congele` para los huecos cerrados.
- `hueco de tiempo de X s en la pista ... sin cerrar` para los huecos que se dejaron intactos.

Durante la grabación, un segmento que no se puede descargar y sale de la ventana de la lista de reproducción se registra como
`hueco de continuidad en ...: falta el segmento N`, con la sesión, la pista, la duración aproximada
y el último error. Esas entradas señalan la grabación y el fragmento exactos si un vídeo todavía
muestra una pausa o fotogramas perdidos. Consulta [Huecos de continuidad](/docs/guides/continuity-gaps)
y [Audio y vídeo desincronizados](/docs/guides/audio-video-desync) para ver listas de comprobación prácticas.

### Recodificar con la GPU

`render_mode: nvenc` (se mantiene por compatibilidad con versiones anteriores)

- Decodifica los segmentos y codifica un nuevo vídeo H.264, HEVC o AV1 con la GPU.
- Puede producir archivos mucho más pequeños, especialmente con HEVC o AV1.
- Usa NVIDIA NVENC, AMD AMF, Intel Quick Sync (QSV), Linux VA-API o macOS
  VideoToolbox, según la plataforma y el hardware disponible.
- Tarda más que el modo copia y consume recursos de GPU.
- Los fragmentos con un códec distinto no se unen.

El motor detecta los codificadores de GPU utilizables la primera vez que los necesita (se almacenan en caché para el resto
del proceso) y los prueba por orden de preferencia. En Windows son NVENC, luego AMF, luego
Quick Sync; en Linux NVENC, VA-API, Quick Sync y AMF; en macOS VideoToolbox. Si el codificador de GPU
seleccionado no existe o falla, se prueba el siguiente codificador de hardware y, como último recurso, el
codificador de CPU del códec elegido (`libx264`, `libx265`, `libsvtav1`/`libaom-av1`). El registro muestra
qué codificador se usó.

Con `hwaccel: auto` (el valor predeterminado), la *decodificación* también se ejecuta en la GPU cuando es posible, por lo que
recodificar apenas toca el procesador. Medido en una emisión real de 1080p con NVENC, un minuto
de vídeo:

| Decodificación | Codificación | Tiempo de CPU de ffmpeg |
| --- | --- | --- |
| CPU | `libx264` (CPU) | 63 s |
| GPU (CUDA) | `libx264` (CPU) | 53 s |
| GPU (CUDA) | `h264_nvenc` | 0,4 s |

Úsalo cuando quieras ahorrar espacio o uniformizar el códec. En una máquina sin un codificador de GPU
utilizable, el renderizado termina igualmente con la CPU, pero es mucho más lento.

Si la GPU no puede decodificar un archivo en concreto, el motor lo registra, reintenta ese vídeo en
el procesador y sigue usando la ruta solo de CPU hasta que se reinicia.

El modo copia tiene una red de seguridad: si una reemuxación falla porque los fragmentos son incompatibles, el motor
reintenta esa sesión con el proceso de recodificación (primero GPU, luego CPU). Si todos los codificadores
fallan, el registro muestra el error de reemuxación original. En ese caso, conserva la carpeta de temporales.

## Códecs y codificadores de GPU

| Ajuste | Codificadores de GPU | Notas |
| --- | --- | --- |
| `h264` | `h264_nvenc`, `h264_amf`, `h264_qsv`, `h264_vaapi`, `h264_videotoolbox` | Mejor compatibilidad. |
| `hevc` | `hevc_nvenc`, `hevc_amf`, `hevc_qsv`, `hevc_vaapi`, `hevc_videotoolbox` | Entre un 30 y un 50 % menos que H.264. Etiquetado `hvc1` para reproductores de Windows y Apple. |
| `av1` | `av1_nvenc`, `av1_amf`, `av1_qsv`, `av1_vaapi`, `av1_videotoolbox` | Archivos más pequeños. Requiere una GPU o controlador con codificación AV1. |

La codificación AV1 no está disponible en todas las generaciones de GPU; si falta, el motor prueba el
siguiente codificador de hardware y después los codificadores AV1 de CPU. Los codificadores alternativos de CPU son `libx264`
(H.264), `libx265` (HEVC) y `libsvtav1`/`libaom-av1` (AV1).

El códec se aplica a los siguientes renderizados. Cambiarlo no recodifica los vídeos que ya están
terminados.

## Marca de agua

`watermark_text` (vacío de forma predeterminada) graba un pequeño texto en la esquina inferior derecha del vídeo final,
en blanco semitransparente con una sombra suave, por ejemplo `StreamRecorder`. El tamaño y el margen se escalan
con la altura del vídeo, por lo que se ve igual en 720p y 1080p.

Una marca de agua obliga a recodificar, así que un renderizado con ella ya no es la unión instantánea y sin pérdida ni siquiera en
modo copia. El motor prueba primero los codificadores de hardware detectados para el códec elegido y recurre
al codificador de CPU (`libx264` o el codificador de CPU del códec elegido) si la GPU no existe o
falla; si fallan todos los codificadores, une sin la marca de agua en lugar de perder la grabación, y
el registro lo indica.

La fuente procede del sistema: Arial/Segoe UI en Windows, Arial/Helvetica en macOS, DejaVu Sans o
Liberation Sans en Linux. La imagen de Docker instala `fonts-dejavu-core`.

## Renderizados simultáneos

`max_concurrent_renders` (valor predeterminado `2`) controla cuántas sesiones se renderizan a la vez. Más
ranuras vacían la cola antes, pero usan más GPU y disco. El ajuste se aplica de inmediato; no
necesitas reiniciar la aplicación.

La cola se procesa en orden. Una sesión que espera otro fragmento de la misma emisión
aún no se renderiza; consulta **Margen de unión** más abajo.

## Margen de unión

`merge_gap_minutes` (valor predeterminado `10`) une clips del mismo modelo separados por menos
de esos minutos. Esto gestiona emisiones que se reconectan o se desconectan brevemente.

- `0` desactiva la unión.
- La unión solo se hace cuando el códec y la resolución coinciden.
- Una sesión puede esperar en la cola mientras el motor comprueba si llegará otro fragmento.
- La vista **Renderizado** muestra cuántos vídeos esperan una posible unión.

La unión se hace sin recodificar.

## Descartar vídeos cortos

`min_recording_seconds` (valor predeterminado `0`) mueve los vídeos finales más cortos que ese valor, tras la unión, a la carpeta `Descartados` dentro de la carpeta de temporales (avisa y nunca los elimina).

- `0` desactiva el descarte.
- La comprobación se hace después de la unión, por lo que un clip corto que se une a uno más largo se conserva.
- Los archivos descartados se eliminan de la carpeta de salida.

Resulta útil para grabaciones accidentales que duran pocos segundos.

## Una carpeta por modelo

`folder_per_model` (valor predeterminado `true`) guarda los vídeos de cada modelo en una subcarpeta con el nombre del
modelo:

```text
<output_dir>/example_model/example_model-Chaturbate-2026-12-07T21_14_08+01_00.mp4
```

Desactívalo para guardar todos los vídeos directamente en la carpeta de grabaciones.

## La sección Renderizado

La sección **Renderizado** tiene cuatro áreas útiles:

- **Ahora** — sesiones que se están capturando o renderizando, con su progreso.
- **En cola** — sesiones que esperan una ranura de renderizado.
- **Terminados** — renderizados completados con duración, tamaño, códec y tiempo transcurrido. Usa **Reproducir** o
  **Ver** para abrir el resultado. Los vídeos unidos a partir de varias partes se marcan con el número de
  partes unidas, y las filas de las partes desaparecen una vez unidas. Un aviso indica los vídeos
  que esperan la ventana de unión y cuánto queda.
- **Buscar temporales** — explora la carpeta de temporales en busca de sesiones dejadas por un cierre inesperado,
  un corte de luz o una aplicación cerrada, y las pone en cola.

El renderizado sigue funcionando aunque la vigilancia esté detenida.

## Nombre de salida

El nombre del archivo final procede de `filename_template` (valor predeterminado: el nombre clásico):

```text
{model_username}-{platform}-{DateTime}   ->   <user>-<Platform>-<YYYY-MM-DD>T<HH_MM_SS><tz>.mp4
```

Marcadores: `{model_username}`, `{Platform}` (en mayúsculas), `{platform}` (tal cual),
`{DateTime}`, `{Date}` y `{Time}`. Cualquier otra cosa se conserva literalmente; solo se sustituyen por `_` los caracteres que Windows
no permite, y `.mp4` se añade automáticamente. Consulta
[Ajustes → Nombre del vídeo final](/docs/settings#file-name).

La zona horaria de `{DateTime}` procede de `timezone_offset_hours` y `timezone_label` en
`config.yaml`. El modelo, la plataforma y la hora de inicio se guardan en un índice oculto junto a las
grabaciones, para que los nombres personalizados sigan funcionando en la Biblioteca, la búsqueda, la limpieza y el resto de la aplicación.

## Recuperar un renderizado fallido

Si un renderizado falla:

1. Abre **Renderizado** y lee el error en la lista de terminados o en el registro del sistema.
2. Asegúrate de que la carpeta de temporales todavía tiene la sesión.
3. Comprueba que ffmpeg puede leer los segmentos y que el disco de salida tiene espacio libre.
4. Pulsa **Buscar temporales** para poner la sesión en cola de nuevo.

Causas habituales:

- el disco de salida está lleno o es de solo lectura;
- falta ffmpeg o la ruta es incorrecta;
- la GPU no admite el códec elegido (el motor entonces prueba otro codificador de GPU o la CPU);
- la sesión contiene fragmentos incompatibles y el modo copia no puede unirlos.

Si el modo copia falla porque los fragmentos son incompatibles, prueba a recodificar con un códec compatible.
Si el codificador de GPU que esperabas no está disponible, conserva la carpeta de temporales y pide ayuda
con el registro.

## Consejos de rendimiento

- Usa el modo copia salvo que necesites archivos más pequeños.
- Mantén la carpeta de temporales en un disco rápido.
- Si es posible, renderiza en un disco físico distinto del que se está grabando.
- Reduce los renderizados simultáneos si la GPU se comparte con juegos u otro trabajo.
- HEVC y AV1 ahorran espacio, pero tardan más y son menos compatibles con reproductores antiguos.
