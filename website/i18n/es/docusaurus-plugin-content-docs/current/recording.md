---
title: Grabación
sidebar_position: 5
description: Cómo vigila, captura y supera interrupciones StreamRecorder.
---

# Grabación

La grabación tiene tres etapas: **vigilancia**, **captura** y **entrega al renderizado**. Esta página cubre
las dos primeras. Consulta [Renderizado](/docs/rendering) para saber qué ocurre cuando termina la emisión.

## El ciclo de vigilancia

Cada `check_interval_seconds` (30 de forma predeterminada), el motor:

1. carga `models.yaml` si ha cambiado;
2. omite los modelos pausados y los que quedan fuera del modo solo;
3. pregunta a la plataforma si el modelo está en directo y es público;
4. inicia una grabación si hay hueco y el modelo se puede grabar;
5. espera al siguiente ciclo o se despierta antes cuando termina una grabación.

Los modelos de prioridad alta se comprueban primero. Un intervalo más corto detecta las emisiones antes, pero aumenta
la probabilidad de límites de peticiones, especialmente en Chaturbate (HTTP 429). Si sigues muchos modelos, mantén
el intervalo en 30 segundos o más. Para capturar una emisión lo antes posible, consulta
[Cómo grabar un directo desde el primer segmento](/docs/guides/record-from-first-segment).

## Iniciar y detener

La píldora **Vigilando / Vigilancia detenida** de la barra superior activa o desactiva la vigilancia:

- **Vigilando** significa que el motor está comprobando modelos y puede iniciar grabaciones.
- **Vigilancia detenida** significa que no se inician grabaciones nuevas.

Detener la vigilancia **no** detiene:

- las grabaciones que ya se están capturando (se cierran limpiamente y se ponen en cola);
- la cola de renderizado;
- las sesiones existentes del visor en directo hasta que terminan;
- la biblioteca ni los ajustes.

Usa **Ajustes → Grabación → Al abrir la app, la vigilancia** para elegir si la vigilancia empieza
detenida, activa o como estaba al cerrar la aplicación. La sección **Horario** (o
**Ajustes → Grabación**) puede restringir las grabaciones nuevas a una franja horaria diaria.

### Grabar una URL una vez

El formulario de añadir de la página Directo tiene un botón **Grabar ahora** junto a **Añadir**: pega una URL de sala (o una
lista de reproducción HLS directa como `https://cdn.example.com/live/stream.m3u8`) y la graba una vez
sin añadirla a la lista de vigilancia. La grabación pasa por el mismo proceso que cualquier otra
sesión: segmentos, unión, biblioteca. Requiere que la vigilancia esté activa, porque reutiliza los
conectores del motor.

## Captura

Cuando un modelo está en directo, el adaptador de la plataforma resuelve la URL de la emisión y el
motor escribe segmentos en la carpeta de temporales. En salas HLS estándar, hilos de trabajo
descargan listas y segmentos con una sesión HTTP con huella de navegador (`curl_cffi` cuando hace
falta), validan cada segmento y lo escriben en disco. La captura HLS de AmateurTV usa ffmpeg.

```text
<temp_dir>/<user>-<Platform>-<date>T<time><tz>/
```

El contenedor exacto depende de la plataforma (`.ts`, `.mp4` fragmentado o `.m4s`). El motor
vigila la carpeta en busca de segmentos nuevos y mantiene la sesión activa hasta que termina la emisión, se
detiene la grabadora o se activa el vigilante de atascos.

Los segmentos se escriben de forma continua, no se almacenan en memoria. Un cierre inesperado o un corte de luz pierde como mucho los
últimos segundos, y el resto se puede recuperar.

## Límites de grabación {#recording-limits}

### Grabaciones simultáneas máximas

`max_concurrent_recordings` (valor predeterminado `0`, sin límite) limita cuántas emisiones se capturan a la vez.
Cuando se alcanza el límite:

- un modelo de mayor prioridad puede interrumpir la grabación más reciente de una prioridad menor;
- la grabación interrumpida se cierra y se renderiza con lo que se capturó;
- un modelo sin prioridad mayor espera en el estado **En espera**.

Resulta útil cuando el ancho de banda, el disco o la CPU son limitados.

### Protección de espacio en disco

`min_free_gb` (valor predeterminado `20`) pausa las grabaciones nuevas cuando el disco de temporales tiene menos espacio libre.
Las grabaciones existentes terminan con normalidad. La comprobación se hace antes de iniciar una nueva captura.

Establece `0` para desactivar la comprobación. No la desactives en un disco pequeño.

### Vigilante de atascos {#stall-watchdog}

`stall_seconds` (valor predeterminado `90`) reinicia una grabación cuando no llegan segmentos nuevos durante ese tiempo.
El motor conserva lo grabado y vuelve a abrir la emisión de inmediato, sin esperar al
siguiente intervalo de comprobación.

Establece `0` para desactivar el vigilante. No se recomienda en redes inestables.

### Periodo de gracia

`grace_period_seconds` (valor predeterminado `40`) es el tiempo que espera el motor sin segmentos nuevos antes de
considerar que la emisión ha terminado. Es distinto del vigilante de atascos: el periodo de gracia termina la
sesión, mientras que el vigilante la reinicia.

## Nombres de archivo y carpetas

Los nombres de sesión usan el modelo, la plataforma, la hora de inicio y la etiqueta de zona horaria:

```text
example_model-Chaturbate-2026-12-07T21_14_08+01_00.mp4
```

Puedes cambiar el nombre del vídeo final con `filename_template` (Ajustes → Vídeo final → Nombre del
vídeo final). El nombre interno de sesión mantiene esta forma clásica, por lo que las carpetas de temporales, la cola
de renderizado y la recuperación no se ven afectados. Consulta [Ajustes → Nombre del vídeo final](/docs/settings#file-name).

Con **Ajustes → Vídeo final → Una carpeta por modelo** activado, la salida es:

```text
<output_dir>/example_model/example_model-Chaturbate-2026-12-07T21_14_08+01_00.mp4
```

La zona horaria se controla con `timezone_offset_hours` y `timezone_label` en `config.yaml`.
Cámbialos si las marcas de tiempo de los nombres de archivo no coinciden con tu hora local.

## Notificaciones

Hay dos notificaciones disponibles:

- **Avisar cuando se conecta un modelo con campana** — se envía cuando empieza una grabación.
- **Avisar cuando un vídeo final está listo** — se envía cuando termina un renderizado.

Ambas están en **Ajustes → Avisos y ventana**. Usa **Probar aviso** para comprobar que el
sistema operativo las permite.

## Recuperación tras un cierre inesperado

Si la aplicación o la máquina se detienen mientras una grabación está en curso, los segmentos permanecen en la
carpeta de temporales. El motor ejecuta una comprobación de recuperación al iniciarse y después cada 45 segundos; las sesiones
que quedaron sin renderizar se ponen en cola para renderizarse.

Puedes lanzar la comprobación manualmente en **Renderizado → Buscar temporales**. El botón busca
sesiones que quedaron sin renderizar y las añade a la cola.

Las sesiones sin segmentos reales se eliminan en lugar de ponerse en cola.

## Qué no se puede grabar

StreamRecorder graba emisiones públicas que la plataforma muestra a un espectador normal. No puede
grabar:

- salas privadas o protegidas con contraseña;
- salas desconectadas o eliminadas;
- emisiones bloqueadas por tu región o cuenta;
- plataformas que requieren un inicio de sesión interactivo o DRM no compatible.

Algunas plataformas devuelven enlaces de emisión de un solo uso. La grabadora solicita su propio enlace; el visor en directo
puede solicitar otro. Esto es normal.

## Notas de rendimiento

- Mantén la carpeta de temporales en un disco SSD o NVMe. La grabación escribe de forma continua.
- Mantén la carpeta de grabaciones en un disco grande. Allí se escriben los vídeos finales.
- Con muchos modelos, un intervalo de comprobación de 30–60 segundos suele ser suficiente.
- Si el cuello de botella es la E/S de disco, reduce las grabaciones simultáneas antes que el intervalo de
  comprobación.
- El motor registra cada inicio de sesión, atasco, interrupción por prioridad y entrega al renderizado. Consulta el feed en directo
  en **Actividad** o el registro completo en **Sistema → Registro**.
