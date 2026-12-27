---
title: Visor en directo
sidebar_position: 7
description: Mira hasta nueve emisiones en una cuadrícula mientras las grabaciones continúan.
---

# Visor en directo

El visor en directo reproduce emisiones dentro de la aplicación sin abrir un navegador. Usa el mismo motor
que graba, así que puedes ver a un modelo mientras la grabación continúa en segundo plano. Para una guía
práctica, consulta [Cómo usar el visor en directo](/docs/guides/live-viewer).

## Abrir el visor

Abre **Visor** en la navegación del espacio de trabajo. El selector de salas en directo de la derecha lista las emisiones
que se están grabando; busca por nombre o pega un enlace de sala y pulsa **Ver**. Cada casilla y pestaña también
tiene un botón de cierre (×).

También puedes empezar a ver desde otras secciones:

- En **Directo**, pulsa **Ver** en una grabación activa. La grabación continúa.
- En **Resumen**, pulsa **Abrir visor** (o **Ver** en una emisión en directo).
- En la página de un modelo, pulsa **Ver en directo** cuando el modelo esté en directo.
- En la paleta de comandos `Ctrl+K`, elige **Ver en directo** para ese modelo.

Una emisión que ya está abierta muestra **Viendo** en su tarjeta y la información emergente del botón cambia a
**Ya está en el visor**.

El visor tiene su propia sección **Visor**, con un selector de cámaras, búsqueda y la cuadrícula. La disposición
se adapta al número de emisiones:

| Emisiones | Disposición |
| --- | --- |
| 1 | Una casilla. |
| 2 | Dos casillas una al lado de otra. |
| 3 | Cuadrícula de 2×2 con un hueco vacío. |
| 4 | Cuadrícula de 2×2. |
| 5-9 | Cuadrícula de 3 columnas. |

El máximo es de **9 emisiones a la vez**. Intentar añadir una décima muestra un aviso que te pide cerrar
una primero.

## Combinaciones guardadas

**Guardar** bajo el visor conserva el conjunto actual de cámaras (y su orden) en este ordenador.
Elige una combinación guardada en **Combinaciones** para volver a abrir todas a la vez, o borra la elegida. Las combinaciones se
guardan en el almacenamiento local del webview, por lo que son específicas de cada instalación.

## Organizar las casillas

Cuando ves más de una emisión puedes elegir el orden:

- Arrastra una casilla y suéltala sobre otra para intercambiar sus posiciones. Puedes arrastrar desde cualquier punto de la
  casilla; el asa de la esquina es un recordatorio.
- Las pestañas bajo las casillas siguen el mismo orden y conservan sus números del 1 al 9, así que los atajos de teclado
  siempre coinciden con lo que ves.
- Reordenar no recarga los vídeos: la reproducción continúa mientras se mueven las casillas.

## Cuando se detiene una emisión

- Si la plataforma deja de enviar datos (el modelo pasa a privado, se desconecta o se cae la red),
  la casilla lo indica sobre la imagen congelada y ofrece **Reintentar** en lugar de dejar un fotograma fijo.
- Una casilla fallida se reintenta sola con un enlace nuevo. Si la grabación se reinició con un nuevo
  nombre de sesión, la casilla sigue la nueva sesión.
- **Reintentar** pide un enlace nuevo al motor. La grabación no se ve afectada.

## Audio

- Solo la casilla seleccionada reproduce audio. Las demás se silencian automáticamente.
- Usa el deslizador de volumen o pulsa **M** para silenciar o activar el sonido. El volumen se recuerda entre sesiones.
- Al seleccionar otra casilla, el audio pasa a ella; la casilla anterior se silencia.
- Chaturbate envía el audio como una lista de reproducción separada. El motor une vídeo y audio en una lista de reproducción maestra,
  para que la casilla reproduzca ambos. Otras plataformas reproducen la pista de audio propia de la emisión cuando la tienen.
- Los webviews pueden bloquear la reproducción automática con sonido hasta que interactúas con la página. Si una casilla se abre sin
  audio, haz clic en la casilla o mueve el deslizador de volumen.

## Calidad

Cuando la plataforma ofrece varias calidades de vídeo, aparece un selector de calidad en la barra de controles
bajo las casillas:

- **Automática** usa la mejor variante disponible.
- Elegir una resolución vuelve a abrir la emisión con esa calidad.

La lista procede de la lista de reproducción maestra HLS de la grabación actual. Está vacía en las plataformas
que sirven una única emisión y en AmateurTV, cuya emisión el motor reemuxa.

## Atajos de teclado

| Tecla | Acción |
| --- | --- |
| `1`–`9` | Seleccionar la casilla correspondiente y dirigir el audio a ella. |
| `M` | Silenciar o activar el sonido. |
| `F` | Entrar o salir de pantalla completa. |
| `Esc` | Salir de pantalla completa. |

Los atajos se desactivan mientras un diálogo, la paleta de comandos o un campo de texto tienen el foco.

## Cómo funciona

El motor resuelve la emisión de la plataforma y la expone mediante endpoints HLS locales:

```text
/api/live/hls/{token}.m3u8
/api/live/hls/{token}/video.m3u8
/api/live/hls/{token}/audio.m3u8
/api/live/seg/{token}/{segment}
/api/live/remux/{token}/index.m3u8
```

La aplicación reproduce la lista de reproducción HLS con hls.js siempre que Media Source Extensions esté disponible, lo que
mantiene sincronizadas las listas de vídeo y audio separadas y respeta el selector de calidad. Solo recurre
al HLS nativo en Safari (ManagedMediaSource) o cuando hls.js no está disponible. La emisión nunca
sale de tu máquina; el motor la envía como proxy desde la plataforma.

Chaturbate ofrece enlaces de emisión de un solo uso. La grabadora solicita su propio enlace y el visor puede
solicitar uno nuevo. Es lo esperado y no interrumpe la grabación.

Si la plataforma rechaza una lista de reproducción o un segmento, devuelve un error o corta un segmento a mitad, el
registro muestra un aviso de `Live viewer` con el modelo, la sesión, el nombre del segmento y el motivo.
Los fallos repetidos se agrupan para no saturar el registro, y se escribe una línea cuando la fuente
vuelve a responder. Los fallos de reemuxación de AmateurTV o EasyStream incluyen el código de salida de ffmpeg y el
final de su registro.

## Limitaciones

- La plataforma puede cambiar el formato de su emisión o bloquear la petición en cualquier momento.
- Una emisión privada, protegida con contraseña o bloqueada geográficamente no se puede abrir.
- Algunas emisiones tienen listas de reproducción de vídeo y audio separadas; el motor las une en una lista de reproducción maestra.
- El visor necesita el motor. Si la aplicación no puede comunicarse con el motor, las casillas muestran un error de
  reproducción.
- Nueve emisiones es un límite estricto en la interfaz actual.

## Solución de problemas

### La casilla se queda en negro

1. Comprueba que el modelo está realmente en directo en la plataforma.
2. Abre **Actividad** o **Sistema → Registro** y busca una línea de `Live viewer`: indica el modelo,
   la sesión y si fallaron la lista de reproducción, un segmento o la reemuxación, con el estado HTTP o
   el tiempo de espera agotado.
3. Cierra la casilla y vuelve a abrirla; puede que el token haya caducado.
4. Asegúrate de que el motor está en ejecución (de lo contrario, la vista Directo estaría vacía).

Si la imagen se congela y la casilla informa de que la emisión se detuvo, pulsa **Reintentar**. El motor
solicita un enlace nuevo a la plataforma sin tocar la grabación.

### Hay vídeo pero no audio

- Comprueba el deslizador de volumen y el botón de silencio.
- Haz clic en la casilla: solo la casilla seleccionada reproduce audio.
- Chaturbate envía el audio como una lista de reproducción separada que el motor une. Si la emisión no tiene
  pista de audio, no hay nada que reproducir.
- En Linux, asegúrate de que el backend multimedia WebKitGTK está instalado.

### Cerrar el visor no detiene la grabación

El visor y la grabadora son independientes. Cerrar una casilla, o cerrar todo el visor, solo detiene la
reproducción. La grabación sigue en curso hasta que termina la emisión o detienes la vigilancia.
