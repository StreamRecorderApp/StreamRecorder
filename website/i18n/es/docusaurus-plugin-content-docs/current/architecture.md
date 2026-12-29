---
title: Arquitectura
sidebar_position: 15
description: Cómo encajan el motor, los adaptadores de plataforma, el pipeline de renderizado y la aplicación de escritorio.
---

# Arquitectura

StreamRecorder es un motor Python con un cliente de escritorio Tauri + Svelte. El motor posee todo
el estado y hace todo el trabajo multimedia; la aplicación es un cliente local construido alrededor
del espacio de trabajo Ledger (Resumen, En directo, Visor, Modelos, Biblioteca, Renderizado,
Actividad, Programación, Estadísticas, Sistema y Ajustes).

```text
┌─────────────────────────────────────────────┐
│ Aplicación Tauri (Svelte, TypeScript)       │
│  Directo · Biblioteca · Render · Ajustes    │
└───────────────┬─────────────────────────────┘
                │ HTTP + SSE en 127.0.0.1:8085
┌───────────────▼─────────────────────────────┐
│ Motor (Python, asyncio + aiohttp)           │
│                                             │
│  main.py          bucle de vigilancia       │
│  api.py           API JSON y SSE            │
│  web_panel.py     ayudantes del panel       │
│                                             │
│  platforms/       chaturbate, stripchat,    │
│                   amateurtv, camsoda        │
│  core/            sesiones, configuración,  │
│                   modelos, cola de render,  │
│                   biblioteca                │
└───────┬───────────────────────┬─────────────┘
        │ ffmpeg                │ ffprobe
        ▼                       ▼
  segmentos temporales ──►  MP4 en carpeta de salida
```

## Componentes

| Componente | Responsabilidad |
| --- | --- |
| `engine.py` | Punto de entrada sin interfaz: analiza argumentos e inicia el motor. |
| `main.py` | Bucle de vigilancia, trabajadores de grabación, huecos de render, posprocesado y recuperación al arrancar. |
| `api.py` | API JSON local, eventos SSE, proxy HLS del visor, ajustes y acciones de modelos. |
| `web_panel.py` | Ayudantes compartidos por la API y el panel web heredado. |
| `record_url.py` | Grabador CLI de URL directa y analizador compartido de URL de sala. |
| `platforms/` | Un adaptador por plataforma y la clase base compartida. |
| `core/session_manager.py` | Sesiones activas, modo enfoque, estado de grabación y cola de renderizado. |
| `core/config_manager.py` | Valores predeterminados de `config.yaml`, resolución de rutas y de ffmpeg. |
| `core/models_store.py` | Lectura, recarga y escritura atómica de `models.db`. |
| `core/encoders.py` | Detección y opciones de codificadores GPU (NVENC, AMF, QSV, VA-API, VideoToolbox) con alternativa CPU. |
| `core/nvenc_worker.py` | Pipeline de remux y recodificación GPU/CPU, nombres de salida. |
| `core/postprocess.py` | Unión de huecos, descarte de vídeos cortos y seguimiento de candidatos. |
| `core/fmp4_fix.py` | Unión de fragmentos y corrección de tiempos para streams fMP4. |
| `core/library.py` | Listado de vídeos, miniaturas, caché de duración, estadísticas y detección de basura. |
| `core/favorites.py`, `playlists.py`, `watched.py` | Metadatos de biblioteca en archivos JSON. |
| `core/recorder_watcher.py` | Vigila carpetas de segmentos para detectar progreso y bloqueos. |
| `app/` | Cliente Tauri + Svelte: espacio Ledger, temas e interfaz en inglés/español. |
| `website/` | Esta web de documentación (Docusaurus). |
| `packaging/` | Scripts de compilación, firma y manifiestos de gestores de paquetes. |
| `scripts/` | Utilidades de desarrollo como la generación de iconos. |
| `tests/` | Suite de pruebas Python (pytest). |

## Ciclo de vida de una grabación

1. El bucle de vigilancia carga los modelos habilitados y pide al adaptador de plataforma una URL
   del directo.
2. Si el directo está activo y es grabable, el motor crea un directorio de sesión en la carpeta
   temporal.
3. El adaptador inicia la captura. Los adaptadores HLS estándar descargan listas y segmentos en
   hilos de trabajo (con TLS de navegador vía `curl_cffi` cuando hace falta), validan cada
   segmento y lo escriben en la carpeta de sesión; la captura HLS de AmateurTV usa ffmpeg. El
   gestor de sesiones sigue la tarea y la URL en vivo.
4. Un vigilante comprueba el progreso de los segmentos. Si no llegan segmentos nuevos durante
   `stall_seconds`, la tarea se cancela y se reinicia. Si no llegan durante
   `grace_period_seconds`, el directo se considera terminado.
5. Al terminar la tarea, el motor comprueba si hay segmentos reales. Si los hay, la sesión se
   encola para renderizado; si no, se elimina la carpeta temporal.
6. El renderizado une los segmentos, escribe el MP4 en la carpeta de salida, elimina la sesión
   temporal y registra el resultado en el historial.

## Pipeline de renderizado

La cola de renderizado es un `asyncio.Queue`. Un número fijo de huecos (`max_concurrent_renders`)
la consume.

- **Modo copia** une los fragmentos y corrige saltos de marca de tiempo fMP4. No decodifica.
- **Modo recodificación** decodifica y codifica con el mejor codificador GPU disponible para el
  códec elegido (NVENC, AMF, Quick Sync, VA-API o VideoToolbox), con fallback al siguiente
  codificador GPU y después a CPU (`libx264`, `libx265`, `libsvtav1`/`libaom-av1`).
- Las escrituras de salida se serializan para que varios renderizados no copien a disco a la vez.
- El posprocesador une sesiones del mismo modelo separadas por menos de `merge_gap_minutes` y
  mueve a `Descartados` los vídeos de menos de `min_recording_seconds`.
- Los intermedios incompletos se eliminan al arrancar.

## Proxy en directo

El motor resuelve el stream de la plataforma y lo sirve como HLS desde la API local. El visor
prefiere hls.js cuando hay Media Source Extensions, lo que mantiene sincronizadas las listas de
vídeo y audio y respeta el selector de calidad; el HLS nativo se conserva para Safari
(ManagedMediaSource) o si hls.js no está disponible. El audio de Chaturbate puede ser una lista
aparte; el motor expone una lista maestra que combina vídeo y audio y precarga segmentos para que
no caduquen antes de reproducirse.

El proxy nunca expone la URL de la plataforma directamente al webview, lo que mantiene cabeceras y
tokens en el motor.

## Almacenamiento

| Ubicación | Contenido |
| --- | --- |
| Carpeta de datos | `config.yaml`, `models.db`, `app_state.json`, `favorites.json`, `playlists.json`, `watched.json`, `tags.json`. |
| Carpeta temporal | Un directorio por sesión activa o pendiente, más intermedios de render. |
| Carpeta de grabaciones | Archivos MP4 finales, opcionalmente una subcarpeta por modelo. |
| Recursos de la app (Windows) | `ffmpeg.exe` y `ffprobe.exe` incluidos. |

Los metadatos se escriben de forma atómica: se escribe un archivo temporal y se sustituye, así que
un cierre inesperado no deja un JSON a medias.

## Concurrencia y seguridad

- El motor corre en un único bucle asyncio. El trabajo bloqueante (escaneos de disco, ffprobe,
  copias de archivos) se mueve a hilos cuando hace falta.
- Cada grabación es una tarea asyncio seguida por el gestor de sesiones. Detener la vigilancia
  cancela el trabajo nuevo pero deja que las capturas activas se cierren limpiamente.
- La preferencia cancela la grabación de menor prioridad y más reciente y conserva sus segmentos.
- La API escucha en `127.0.0.1` y rechaza cabeceras `Origin` externas.
- La app y el motor son procesos separados, así que cerrar la ventana no mata un render salvo que
  la app pida apagar el motor.

## Añadir una plataforma

1. Lee `platforms/base.py` y un adaptador existente.
2. Implementa la resolución del stream y la grabación para la nueva plataforma.
3. Añade el adaptador al mapa de conectores de `main.py`.
4. Añade el nombre de la plataforma al analizador de URL y al selector de plataforma de la app.
5. Prueba los casos en directo, sin conexión, privados y con límite de peticiones.
6. Documenta las formas de URL compatibles.

Los adaptadores de plataforma son la parte más frágil del proyecto porque las plataformas cambian
sus API sin avisar. Mantén mensajes de error específicos y registra el estado HTTP.

## Decisiones de diseño

- **Segmentos primero.** Grabar por segmentos hace que cierres, bloqueos y preferencias sean
  recuperables.
- **Copia por defecto.** El remux es rápido, sin pérdida y funciona en todas partes. Recodificar es
  opcional.
- **Solo local.** Sin nube, sin cuentas y sin telemetría en la aplicación; la web de documentación
  usa GoatCounter sin cookies.
- **Los archivos son la fuente de verdad.** La biblioteca lee la carpeta de grabaciones; los
  metadatos son un sidecar, no una base de datos.
- **Una lista de modelos.** `models.db` es el único lugar donde viven los modelos, editable a mano
  o desde la app.
