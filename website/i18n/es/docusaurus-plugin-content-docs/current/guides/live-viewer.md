---
title: "Cómo usar el visor en directo: hasta nueve cámaras, audio y atajos"
sidebar_position: 3
slug: /guides/live-viewer
description: Abre el visor en directo de StreamRecorder, mira hasta nueve emisiones en una cuadrícula, ordena las cámaras, enruta el audio, elige la calidad y arregla casillas en negro.
keywords:
  - visor en directo StreamRecorder
  - ver varios directos en cuadrícula
  - visor de nueve cámaras
  - visor de directos open source
  - ver varios directos a la vez
---

# Cómo usar el visor en directo: hasta nueve cámaras, audio y atajos

La sección **Visor** reproduce emisiones en directo dentro de StreamRecorder sin abrir un
navegador. Usa el mismo motor local que graba, así que puedes ver a un modelo mientras la grabación
sigue en segundo plano. Puedes mostrar hasta nueve emisiones a la vez y seguir usando el resto de
secciones de la aplicación.

## Abrir una emisión en el visor

- Abre **Visor** en la navegación izquierda. El selector de salas en directo de la derecha lista las
  emisiones que puedes ver; busca por nombre o pega un enlace de sala y pulsa **Ver**.
- Desde **Directo**, pulsa **Ver** en una grabación activa. La grabación continúa.
- Desde **Resumen**, pulsa **Abrir visor** o **Ver** en una emisión en directo.
- En la página de un modelo, pulsa **Ver en directo**.
- Pulsa `Ctrl+K` y elige **Ver en directo** para el modelo.

La disposición se adapta al número de casillas: una emisión ocupa todo el área, dos se colocan lado
a lado, de tres a cuatro usan una cuadrícula de 2×2 y de cinco a nueve usan tres columnas. La
décima se rechaza con un mensaje que pide cerrar una primero.

## Ordenar, guardar y cerrar cámaras

- **Cambiar posiciones:** arrastra cualquier casilla y suéltala sobre otra. La reproducción no se
  recarga mientras se mueven.
- **Los números siguen el orden:** las pestañas bajo la cuadrícula mantienen los números del 1 al
  9, así que los atajos de teclado siempre coinciden con lo que ves.
- **Guardar un conjunto:** pulsa **Guardar** para almacenar las cámaras actuales y su orden en este
  ordenador. Elígelo en **Conjuntos** para reabrirlas todas a la vez, o borra el conjunto
  seleccionado.
- **Quitar una:** cierra una casilla o pestaña con su botón ×. Cerrar una casilla solo detiene la
  reproducción; nunca detiene la grabación en segundo plano.

## Audio y calidad

- Solo la casilla seleccionada emite sonido. Haz clic en una casilla o pulsa su tecla numérica para
  mover el audio a ella; la anterior se silencia automáticamente.
- Usa el deslizador de volumen o pulsa `M` para silenciar y activar el sonido. El volumen se
  recuerda.
- Si una casilla se abre sin sonido, haz clic en ella o mueve un poco el deslizador de volumen: las
  vistas web pueden bloquear la reproducción automática con sonido hasta que interactúas con la
  página.
- Cuando la plataforma ofrece varias calidades, aparece el selector **Calidad** bajo la
  cuadrícula. **Auto** usa la mejor variante; al elegir una resolución, la emisión se recarga con
  esa calidad. Las plataformas con una sola emisión y los remux de AmateurTV no muestran selector.

## Atajos de teclado

| Tecla | Acción |
| --- | --- |
| `1`–`9` | Seleccionar la casilla y dirigir el audio a ella. |
| `M` | Silenciar o activar el sonido. |
| `F` | Entrar o salir de pantalla completa. |
| `Esc` | Salir de pantalla completa. |

Los atajos se ignoran mientras un diálogo, la paleta de comandos o un campo de texto tienen el
foco.

## Cuando se detiene una emisión

Si el modelo se pasa a privado, se desconecta o la plataforma deja de enviar datos, la casilla
muestra un mensaje sobre el último fotograma y ofrece **Reintentar** en lugar de quedarse congelada.
El visor sigue automáticamente una nueva sesión si la grabación se reinició con otro nombre. Pulsa
**Reintentar** para pedir al motor un enlace nuevo; la grabación no se ve afectada.

## Solución de problemas del visor

- **Casilla en negro:** confirma que el modelo está en directo y es público, cierra y vuelve a abrir
  la casilla (el token del enlace puede haber caducado) y revisa **Actividad** o
  **Sistema → Registro** por si hay una línea del visor con el modelo y el estado HTTP. Asegúrate
  de que el motor está en marcha.
- **Sin audio:** revisa el volumen y el botón de silencio, haz clic en la casilla para seleccionarla
  y confirma que la emisión tiene pista de audio. En Linux, asegúrate de que el backend multimedia
  de WebKitGTK está instalado.
- **«Demasiadas emisiones»:** cierra antes una de las nueve casillas.
- **Cerrar el visor no detiene la grabación:** el visor y el grabador son independientes. La
  grabación continúa hasta que termina la emisión o dejas de vigilar.

Para la referencia completa, incluidos los puntos finales HLS locales y cómo se renuevan los
enlaces, consulta [Visor en directo](/docs/live-viewer).

## Relacionado

- [Referencia del visor en directo](/docs/live-viewer)
- [Espacio de trabajo e interfaz](/docs/workspace)
- [Comportamiento de la grabación](/docs/recording)
- [Solución de problemas](/docs/troubleshooting#the-live-viewer-does-not-work)
