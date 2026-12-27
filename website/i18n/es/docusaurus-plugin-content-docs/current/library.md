---
title: Biblioteca y estadísticas
sidebar_position: 8
description: Reproduce, filtra, marca como favoritas y organiza tus grabaciones, y consulta cuándo suelen estar en directo los modelos.
---

# Biblioteca y estadísticas

La **Biblioteca** analiza la carpeta de grabaciones y la convierte en una colección navegable. No mueve ni
renombra tus archivos; los lee y guarda los metadatos aparte.

## Vistas

La Biblioteca tiene estas vistas:

| Vista | Qué muestra |
| --- | --- |
| **Todo** | Todos los vídeos de la carpeta de grabaciones. |
| **Seguir viendo** | Vídeos que empezaste pero no terminaste. |
| **Sin ver** | Vídeos que aún no has visto. |
| **Favoritos** | Vídeos marcados con el corazón. |
| **Vídeos basura** | Vídeos cortos, sin sonido, negros o dañados detectados por la comprobación. |
| **Listas de reproducción** | Tus listas personalizadas, reproducidas en orden. |
| **Modelos** | Vídeos agrupados por modelo. |

## Filtros y ordenación

Encima de la cuadrícula puedes filtrar por:

- plataforma;
- duración (menos de 5 min, 5–30 min, 30–60 min, más de 1 hora);
- tamaño (menos de 100 MB, 100 MB–1 GB, 1–5 GB, más de 5 GB);
- fecha (últimas 24 horas, 7 días, 30 días);
- visto/sin ver.

Ordena por más recientes, más antiguos, más largos, más cortos, más grandes, más pequeños, nombre, modelo
o aleatorio. El orden aleatorio tiene un botón **Barajar** para elegir otro.

La búsqueda coincide con el nombre del modelo, el nombre del archivo, la fecha o el tamaño. También puedes
pegar un enlace de sala para filtrar ese modelo exacto en su plataforma. Los filtros se combinan y
**Borrar filtros** los restablece.

## Reproducir un vídeo

El reproductor integrado admite:

- reproducir/pausar, desplazamiento, volumen y silencio;
- velocidad de reproducción (de 0,5× a 2×);
- pantalla completa;
- reanudar donde lo dejaste;
- guardar un clip sin recodificar.

| Tecla | Acción |
| --- | --- |
| `Space` | Reproducir o pausar. |
| `←` / `→` | Retroceder o avanzar 10 segundos. |
| `↑` / `↓` | Subir o bajar el volumen. |
| `M` | Silenciar o activar el sonido. |
| `F` | Entrar o salir de pantalla completa. |
| `N` / `P` | Vídeo siguiente o anterior en la lista actual. |
| `I` / `O` | Definir el inicio o el final del clip al recortar. |
| `Esc` | Salir de pantalla completa o cerrar el reproductor. |

Un vídeo se marca como **visto** después de ver una parte razonable de él. También puedes marcar vídeos
como vistos o sin ver manualmente desde la barra de selección.

**Seguir viendo** usa la posición guardada. Si terminas un vídeo, sale de la lista. Usa
**Quitar de Seguir viendo** para olvidar la posición sin marcarlo como visto.

## Clips

Para conservar solo una parte de un vídeo:

1. Abre el vídeo y pulsa el botón de tijeras (**Recortar un clip**).
2. Define el inicio y el final con **I** y **O**, o con los controles de recorte.
3. Pulsa **Vista previa** para comprobar el rango.
4. Pulsa **Guardar clip**.

El clip se escribe como un MP4 nuevo junto al original, sin recodificar, así que es rápido y sin pérdida.
El original no se toca. El archivo nuevo aparece en la Biblioteca; su nombre termina en `-recorte` y
conserva la hora real de inicio del clip para que la ordenación siga siendo correcta.

El recorte necesita un vídeo cuyo nombre siga el patrón de sesión de StreamRecorder. Si has renombrado un
archivo a mano, la acción de recorte puede rechazarlo.

## Seleccionar vídeos

Pulsa **Seleccionar** para entrar en el modo de selección. Después puedes:

- seleccionar todos los vídeos visibles (o Ctrl+clic para elegir uno a uno);
- añadir la selección a una lista de reproducción;
- marcar como visto o sin ver;
- comprimir los archivos (recodificarlos a HEVC para ahorrar espacio);
- eliminar los archivos;
- mostrar el archivo en la carpeta del sistema;
- abrirlo en el reproductor del sistema.

Eliminar un vídeo quita el archivo del disco. No borra el modelo ni los metadatos de la entrada de la lista
de reproducción más allá de quitar el elemento.

### Comprimir

**Comprimir** recodifica los vídeos seleccionados con el codificador GPU disponible (NVENC, AMF, Quick
Sync, VA-API o VideoToolbox) o con el respaldo de CPU, normalmente a HEVC para que los archivos ocupen la
mitad o menos de espacio. Cada vídeo se sustituye solo cuando el archivo nuevo es más pequeño y mantiene la
misma duración (comprobado con ffprobe); en caso contrario se conserva el original. Se ejecuta de uno en
uno y la barra de progreso muestra cuánto se ha ahorrado. Se omiten los vídeos en espera de ser unidos y
los archivos modificados en los últimos minutos.

## Favoritos

El corazón marca un favorito. Los favoritos se guardan en `favorites.json` en la carpeta de datos, como
rutas relativas a la carpeta de grabaciones.

Los favoritos están protegidos de:

- la limpieza automática;
- la comprobación de vídeos basura.

No están protegidos de la eliminación manual.

## Listas de reproducción

Las listas de reproducción son listas ordenadas de vídeos, guardadas en `playlists.json` en la carpeta de
datos.

- Selecciona vídeos y elige **Añadir a lista de reproducción**.
- Crea una lista nueva o añade a una existente.
- Reordena los elementos con **Subir** y **Bajar**.
- Cambia el nombre o elimina la lista de reproducción. Eliminar una lista no elimina los vídeos.
- **Reproducir la lista** empieza por el primer elemento y continúa en orden.
- **Exportar como M3U** escribe un archivo `.m3u8` junto a tus grabaciones con el mismo nombre que la lista
  de reproducción. Ábrelo en VLC u otro reproductor.

Si un vídeo se elimina fuera de la aplicación, la lista de reproducción conserva la entrada pero no puede
reproducirlo. Elimínala de la lista para limpiarla.

## Etiquetas

Las etiquetas son marcas de texto libre para tus vídeos, por ejemplo un artista, un tema o una calidad.

- Abre un vídeo y escribe una etiqueta bajo su título. Pulsa Intro para añadirla.
- Pulsa la × de una etiqueta para quitarla.
- En la Biblioteca, el selector de etiquetas filtra por etiqueta, y pulsar una etiqueta en una tarjeta
  también filtra por ella.

Las etiquetas se guardan en `tags.json` en la carpeta de datos, como rutas relativas a la carpeta de
grabaciones. Sobreviven al traslado de la carpeta de grabaciones siempre que se mantenga la estructura
relativa.

## Vídeos basura

La comprobación de basura busca vídeos que probablemente no sirvan:

- de menos de 1 minuto;
- sin audio;
- con fotogramas casi negros;
- dañados o ilegibles.

Se omiten los favoritos. La comprobación se ejecuta a petición y guarda los resultados en caché, así que
las siguientes son más rápidas. Puedes eliminar los vídeos encontrados desde la barra de selección.

## Estadísticas

La sección **Estadísticas** se calcula a partir de los vídeos de la biblioteca (tiene su propia búsqueda de
modelos, que también acepta un enlace de sala pegado):

- tiempo total grabado;
- número de vídeos;
- uso de disco;
- modelos con vídeos;
- tiempo grabado por hora del día;
- tiempo grabado por día de la semana;
- modelos con más horas.

El primer cálculo mide cada vídeo con ffprobe, así que puede tardar un poco. Las actualizaciones
posteriores usan las duraciones en caché. Usa **Actualizar** después de añadir o eliminar archivos fuera de
la aplicación.

Las estadísticas son una buena forma de ver cuándo suele estar en directo un modelo. La página de cada
modelo también muestra un resumen y los vídeos del modelo.

## Limpieza automática {#automatic-cleanup}

La limpieza se configura en **Ajustes → Limpieza automática**:

- **Eliminar vídeos con más de N días** (`cleanup_max_age_days`, `0` = nunca).
- **Máximo por modelo** (`cleanup_max_gb_per_model`, `0` = sin límite). Cuando un modelo supera el límite,
  se eliminan primero sus vídeos más antiguos.

La limpieza se ejecuta cada 10 minutos. Solo elimina vídeos finales de la carpeta de grabaciones que
pertenezcan a la aplicación: nombres de sesión clásicos y vídeos con nombre personalizado listados en el
índice oculto. Los favoritos nunca se eliminan.

La página de ajustes muestra una vista previa de cuántos vídeos y cuánto espacio se eliminaría antes de
guardar.

## Archivos de metadatos

La biblioteca guarda los metadatos en la carpeta de datos, no junto a los vídeos:

| Archivo | Contenido |
| --- | --- |
| `favorites.json` | Rutas relativas de los vídeos favoritos. |
| `playlists.json` | Nombres de las listas de reproducción y rutas relativas ordenadas. |
| `watched.json` | Rutas relativas marcadas como vistas. |
| `tags.json` | Etiquetas de cada vídeo, por ruta relativa. |

Haz una copia de seguridad de estos archivos si quieres conservar tu organización al pasar a otra máquina.
Las rutas de los vídeos son relativas a la carpeta de grabaciones, así que mantén la misma estructura de
carpetas.

La carpeta de grabaciones también guarda un `.streamrecorder_index.json` oculto con el modelo, la plataforma
y la hora de inicio de cada vídeo final. Ese índice es lo que hace que los nombres de archivo personalizados
funcionen en la Biblioteca, la búsqueda, la limpieza y la compresión: no lo elimines. Un vídeo renombrado o
movido a mano vuelve al patrón de nombre clásico.

## La Biblioteca está vacía

Si la Biblioteca no muestra vídeos:

1. Comprueba **Ajustes → Rutas → Carpeta de grabaciones**.
2. Confirma que la carpeta contiene archivos `.mp4`.
3. Pulsa **Actualizar** en la Biblioteca.
4. Comprueba **Actividad** o **Sistema → Registro** para ver errores de permisos.
5. Recuerda que solo los archivos grabados por la aplicación (nombres clásicos o nombres personalizados en el
   índice oculto) se tratan como grabaciones para la limpieza; la Biblioteca en sí lista los vídeos de la
   carpeta.

Si has movido la carpeta de grabaciones, actualiza la ruta en Ajustes y actualiza.
