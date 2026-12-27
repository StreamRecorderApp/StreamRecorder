---
title: Espacio de trabajo e interfaz
sidebar_position: 4
description: "Recorre la interfaz Ledger: secciones, temas, búsqueda, la paleta de comandos e idiomas."
---

# Espacio de trabajo e interfaz

La versión 0.14 introdujo la interfaz **Ledger**: un espacio de trabajo en grafito y ámbar pensado
para permanecer abierto todo el día. Esta página describe las secciones principales, las opciones
de apariencia, la búsqueda y los idiomas.

## Las secciones principales

La navegación se divide en tres grupos:

| Grupo | Secciones |
| --- | --- |
| Espacio de trabajo | **Vista general**, **En directo**, **Visor**, **Modelos**, **Biblioteca** |
| Producción | **Renderizado**, **Actividad**, **Programación**, **Estadísticas** |
| Inferior | **Sistema**, **Ajustes** |

| Sección | Para qué sirve |
| --- | --- |
| **Vista general** | Tarjetas de un vistazo con las grabaciones activas, el progreso de renderizado, los modelos, el espacio libre y los totales de la biblioteca, además de los streams en directo, la cola de renderizado y los renderizados recientes. |
| **En directo** | Estado de vigilancia, búsqueda, Añadir modelo, importar/exportar y la lista de modelos en vista **Miniaturas** o en tabla compacta **Tabla**. |
| **Visor** | La cuadrícula multicámara, con un selector de salas en directo, búsqueda, conjuntos de cámaras guardados y controles por recuadro. Consulta [Visor en directo](/docs/live-viewer). |
| **Modelos** | Tarjetas compactas de modelos agrupadas por plataforma, filtros por estado y plataforma, orden A–Z o Z–A, búsqueda y búsqueda por enlace. |
| **Biblioteca** | Grabaciones, listas de reproducción, favoritos, análisis de archivos basura, clips, etiquetas y estadísticas. Consulta [Biblioteca y estadísticas](/docs/library). |
| **Renderizado** | Capturas y renderizados activos, la cola de unión, renderizados finalizados y recuperación de archivos temporales. |
| **Actividad** | El flujo de eventos en directo del motor con filtros de nivel y búsqueda, un resumen de la sesión y la lista de renderizados finalizados. |
| **Programación** | Activa la ventana de grabación, edita las horas de inicio y fin en una línea de tiempo de 24 horas y comprueba si se permite grabar ahora. |
| **Estadísticas** | Tiempo grabado por hora y día de la semana y los modelos con más horas. |
| **Sistema** | Conexión y estado del motor, cola de renderizado, espacio en disco, reiniciar el motor, estado de actualizaciones y el registro completo. |
| **Ajustes** | Apariencia, idioma, grabación, vídeo final, notificaciones, red, limpieza y rutas. |

Al abrir el perfil de un modelo se muestra su página con datos públicos del perfil, galerías,
etiquetas automáticas, ajustes por modelo y sus grabaciones.

## Barra superior

- **Búsqueda** abre la paleta de comandos (`Ctrl+K`).
- La píldora **Vigilando / Vigilancia detenida** inicia y detiene la vigilancia. Detener la
  vigilancia permite que las capturas activas se cierren limpiamente mientras los renderizados
  siguen funcionando.
- Los **botones de tema** cambian rápidamente entre OLED, Oscuro y Claro.
- La **campana** te permite elegir la esquina de las notificaciones y abre los ajustes de
  apariencia.

## Apariencia

Estas opciones están en **Ajustes → Apariencia** y se guardan en este dispositivo:

| Opción | Elecciones |
| --- | --- |
| Tema | **OLED** (negro puro), **Oscuro** (grafito) o **Claro**. |
| Posición de las pestañas | **Barra lateral vertical** a la izquierda o **Pestañas horizontales** en la parte superior. |
| Esquina de las notificaciones | Arriba a la izquierda, arriba a la derecha, abajo a la izquierda o abajo a la derecha. |

Se aplican inmediatamente, sin reiniciar el motor.

## Búsqueda y la paleta de comandos {#search-and-the-command-palette}

Pulsa `Ctrl+K` en cualquier lugar para buscar modelos, vídeos y comandos. Puedes ir a una sección,
iniciar o detener la vigilancia, añadir un modelo, ver un stream en directo o continuar un vídeo
desde el teclado.

### Buscar pegando un enlace de sala

En el cuadro de búsqueda de **En directo**, **Modelos**, **Visor**, **Estadísticas**,
**Biblioteca** o la paleta de comandos puedes pegar un enlace de sala de cualquier plataforma
compatible. StreamRecorder extrae el usuario y la plataforma y filtra ese modelo exacto:

```text
https://chaturbate.com/example_model/
https://stripchat.com/es/example_model
https://www.amateur.tv/example_model
https://www.camsoda.com/example_model
```

Funciona sin `https://`, con o sin barra final, con subdominios de idioma como
`es.stripchat.com/example_model` y con rutas de idioma como `/es/example_model`. Si el mismo nombre
de usuario existe en otra plataforma, solo se muestra la plataforma del enlace.

## Idiomas

La aplicación habla **inglés y español**. En la primera ejecución sigue el idioma del sistema:
español si el sistema está en español, inglés en caso contrario. Cámbialo en
**Ajustes → General → Idioma**.

La elección se aplica a:

- la interfaz de escritorio, las fechas y los números;
- los registros del motor y las notificaciones del sistema;
- las etiquetas del menú de la bandeja;
- las notas de actualización que se muestran cuando hay una nueva versión disponible.

El motor y la aplicación se inician en el idioma guardado incluso antes de dibujar la primera vista,
de modo que los registros y las notificaciones de inicio no cambian de idioma tras un reinicio o una
actualización.
