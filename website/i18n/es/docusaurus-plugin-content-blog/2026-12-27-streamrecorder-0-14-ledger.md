---
title: 'StreamRecorder 0.14: el rediseño Ledger'
description: 'Un espacio de trabajo en grafito y ámbar con nuevas secciones Resumen, Visor, Modelos, Actividad y Horario, nueve cámaras en directo, búsqueda de modelos por enlace y compatibilidad completa con inglés y español.'
date: 2026-12-27T12:00:00+01:00
slug: streamrecorder-0-14-ledger
authors:
  - streamrecorder
tags: [release, redesign, live viewer, languages]
---

StreamRecorder **0.14** ya está disponible y es el mayor cambio de interfaz hasta la fecha. El
nuevo espacio de trabajo **Ledger** sustituye la antigua disposición acumulada por una interfaz en
grafito y ámbar construida en torno a lo que consultas cada día: qué se está grabando, qué está en
directo, qué espera para renderizarse y qué hay ya en la biblioteca.

La `0.14.4` es la versión final de este rediseño e incluye todas las correcciones de la rama 0.14.

<!-- truncate -->

## Un espacio de trabajo en lugar de un panel de ajustes

La navegación se organiza en tres áreas:

- **Espacio de trabajo:** Resumen, Directo, Visor, Modelos y Biblioteca.
- **Producción:** Renderizado, Actividad, Horario y Estadísticas.
- **Inferior:** Sistema y Ajustes.

**Resumen** reúne en un mismo lugar las grabaciones activas, el progreso de renderizado, los
modelos, el espacio libre y los totales de la biblioteca, con los directos, la cola de renderizado
y los renderizados recientes debajo. **Modelos** añade tarjetas compactas agrupadas por plataforma
con filtros de estado y plataforma, orden A–Z/Z–A y búsqueda por enlace. **Actividad** muestra el
flujo de eventos en directo del motor y los renderizados terminados, mientras que **Horario** edita
la ventana de grabación sobre una línea de tiempo de 24 horas.

**Directo** ahora alterna entre las tarjetas clásicas con miniaturas y una vista compacta de
**Tabla** con estado, detalles de la grabación, último vídeo grabado y selección múltiple. La
Biblioteca conserva todas sus vistas y filtros, incluida la nueva vista **Sin ver**.

## Tres temas y dos diseños

Ajustes → **Apariencia** te permite elegir **OLED** (negro puro), **Oscuro** (grafito) o **Claro**,
mover las pestañas principales a **Lateral vertical** o **Pestañas horizontales**, y elegir en qué
esquina aparecen las notificaciones. Los botones de tema de la barra superior cambian de tema al
instante sin abrir Ajustes.

## El visor en directo estrena su propia sección

El visor multicámara tiene su propia sección **Visor**, con selector de cámaras, búsqueda y botones
de cerrar en cada recuadro y pestaña. Admite hasta **nueve directos** a la vez, guarda conjuntos
de cámaras, permite arrastrar los recuadros para reordenarlos y mantiene sincronizadas las listas
de reproducción de vídeo y audio independientes. La rama 0.14 también corrigió el desfase de audio
de Chaturbate: el visor prioriza hls.js siempre que Media Source Extensions esté disponible, en
lugar de depender del reproductor nativo.

## Pega un enlace de sala para encontrar a una modelo

La incidencia #20 está implementada en la **0.14.4**: pega un enlace de sala de Chaturbate,
Stripchat, AmateurTV o CamSoda en cualquier cuadro de búsqueda de modelos y filtrará esa modelo
exacta en esa plataforma, aunque el mismo nombre de usuario exista en otras. Funciona en Directo,
Modelos, Visor, Estadísticas, Biblioteca y la paleta de comandos `Ctrl+K`, con o sin `https://`,
barras finales, subdominios de idioma o rutas `/es/...`.

## Inglés y español en toda la aplicación

La interfaz, los registros del motor, las notificaciones, el menú de la bandeja del sistema y las
notas de actualización siguen ahora el idioma seleccionado. Los catálogos del motor viven en
`core/locales/*.json` y se cargan automáticamente, mientras que el registro de idiomas de la
aplicación controla fechas, números y etiquetas. Las notas de actualización pueden mostrarse en el
idioma de la aplicación, y la página de versiones de GitHub ya tiene un selector de idioma
English/Español.

## Correcciones de grabación y renderizado

Las versiones de la rama 0.14 también incluyeron correcciones de fiabilidad:

- Las marcas de tiempo de las sesiones ahora respetan el desfase horario del nombre de archivo al
  unir clips.
- Al detener la vigilancia se cierran de inmediato las cadenas de unión pendientes en lugar de
  esperar al margen de tiempo.
- La página Renderizado muestra qué vídeos están esperando para unirse y cuánto tiempo queda, y
  marca los vídeos unidos a partir de varios trozos.
- Las carpetas temporales huérfanas se eliminan después de un renderizado correcto.
- Los registros de inicio usan el idioma guardado o del sistema desde la primera línea.

## Consíguelo

Descarga la **0.14.4** desde
[GitHub Releases](https://github.com/StreamRecorderApp/StreamRecorder/releases/latest) para
Windows, macOS (Apple Silicon) o Linux, o consulta la [guía de instalación](/docs/install). La
nueva [guía del espacio de trabajo](/docs/workspace) recorre todas las secciones, temas y opciones
de idioma.
