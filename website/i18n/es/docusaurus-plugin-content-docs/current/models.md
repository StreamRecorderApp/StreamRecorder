---
title: Modelos y plataformas
sidebar_position: 4
description: Añade, pausa, prioriza y organiza los modelos que vigila StreamRecorder.
---

# Modelos y plataformas

Un modelo es una sala en una plataforma. StreamRecorder guarda la lista en una base SQLite
`models.db`, indexada para búsquedas rápidas y cambios por modelo, así que aguanta miles de modelos.
Si existe un `models.yaml` antiguo, se migra automáticamente al arrancar y se conserva como
`models.yaml.migrated`.

## Añadir un modelo

En la aplicación de escritorio:

1. Abre **En directo** o **Modelos**.
2. Pulsa **Añadir modelo**.
3. Pega la URL de la sala o escribe un nombre de usuario.
4. Si solo has escrito un nombre de usuario, elige la plataforma en el selector.

También puedes importar una copia de seguridad YAML/JSON desde el botón de importar/exportar junto a
**Añadir modelo** en En directo, guardar una copia YAML o editar el YAML exportado e importarlo otra vez.
El formato YAML es:

```yaml
models:
  - platform: chaturbate
    username: example_model
    enabled: true
    notify: false
    priority: normal
    tags: [favorites]
    notes: ""
```

La aplicación exporta y acepta esta misma estructura. Los modelos importados se añaden a `models.db`
inmediatamente.

## Importar y exportar la lista

En **En directo**, pulsa el botón **Importar o exportar modelos** junto a **Añadir modelo**:

- **Rellenar con la lista actual** pone toda la lista en YAML (con pausas, notificaciones, prioridades,
  etiquetas y notas) en el cuadro de texto. Cópialo como copia de seguridad o para otra máquina.
- Pega YAML en el cuadro de texto y pulsa **Importar** para añadir modelos. Los modelos existentes nunca
  se modifican; las entradas que ya existen se omiten, así que una importación no puede deshacer tus pausas
  ni prioridades.

La importación acepta la misma forma que una copia YAML o una lista simple de entradas. También acepta JSON,
ya que YAML es un superconjunto de JSON.

## Campos

| Campo | Tipo | Predeterminado | Significado |
| --- | --- | --- | --- |
| `platform` | cadena | — | `chaturbate`, `stripchat`, `amateurtv` o `camsoda`. |
| `username` | cadena | — | El nombre de la sala, sin la URL. |
| `enabled` | booleano | `true` | `false` pausa el modelo. Los modelos pausados no se comprueban ni se graban. |
| `notify` | booleano | `false` | Enviar una notificación del sistema cuando este modelo se ponga en directo. |
| `priority` | cadena o número | `normal` | `alta`/`high`, `normal`, `baja`/`low`, o `2`, `1`, `0`. |
| `tags` | lista | `[]` | Etiquetas de texto libre. No cambian el comportamiento de la grabación. |
| `notes` | cadena | `""` | Notas de texto libre que se muestran con el modelo. |
| `settings` | mapa | `{}` | Ajustes que solo afectan a este modelo (ver más abajo). |

`username` no distingue mayúsculas de minúsculas al comparar, pero la grafía original se conserva en el
archivo y en el nombre de salida.

### Ajustes por modelo

La página del modelo tiene una sección **Ajustes para este modelo**. Estas claves pueden diferir de los
ajustes globales para un solo modelo:

| Clave | Valores |
| --- | --- |
| `recording_quality` | `best`, `bitrate`, `1080p`, `720p`, `480p`... |
| `render_mode` | `copy` o `nvenc`. |
| `video_codec` | `h264`, `hevc` o `av1`. |
| `watermark_text` | Texto, o vacío para usar el global. |
| `folder_per_model` | `true` o `false`. |
| `filename_template` | Plantilla del nombre del vídeo final. |

Vacío o ausente significa «usar el ajuste global». Se guardan en `models.db` dentro de `settings:` del
modelo. Las demás claves se ignoran.

## URL que entiende la aplicación

| Plataforma | Ejemplos aceptados |
| --- | --- |
| Chaturbate | `https://chaturbate.com/user/`, `https://www.chaturbate.com/user/` |
| Stripchat | `https://stripchat.com/user`, `https://stripchat.com/es/user` |
| AmateurTV | `https://www.amateur.tv/user`, `https://www.amateur.tv/es/user` |
| CamSoda | `https://www.camsoda.com/user` |

También se acepta un nombre de usuario sin más si eliges la plataforma. La aplicación quita `@`, las
barras finales y los prefijos de idioma antes de guardar.

### Buscar por enlace

Pega cualquiera de esos enlaces de sala en el cuadro de búsqueda de **En directo**, **Modelos**,
**Visor**, **Estadísticas**, **Biblioteca** o la paleta de comandos `Ctrl+K`. StreamRecorder detecta la
plataforma y el nombre de usuario y filtra ese modelo exacto en esa plataforma, aunque el mismo nombre de
usuario exista en otra. Acepta enlaces con o sin `https://`, con barra final, con un subdominio de idioma
como `es.stripchat.com/user` y con una ruta de idioma como `/es/user`.

## Prioridades

Las prioridades importan cuando **Máximo de grabaciones simultáneas** tiene un valor mayor que cero.

- Los modelos **Altos** se comprueban primero y pueden ocupar un hueco.
- Si el límite está lleno, un modelo de alta prioridad puede desplazar a la grabación de menor prioridad
  más reciente. Lo que ya se grabó se conserva y se renderiza.
- **Normal** es la prioridad predeterminada.
- Los modelos **Bajos** son los primeros en esperar cuando no hay sitio.

Si el límite es `0`, no hay límite y la prioridad solo afecta al orden de comprobación.

## Modo enfoque

El modo enfoque vigila solo los modelos seleccionados. Todo lo demás se omite hasta que salgas del modo
enfoque. Es útil cuando quieres grabar un directo sin pausar el resto de la lista.

Abre el menú de un modelo y elige **Añadir al modo enfoque**. El aviso muestra **Modo enfoque: n de
total** y ofrece **Volver a todos**. El modo enfoque se guarda en `app_state.json`, así que sobrevive a
un reinicio.

Con **Ajustes → Grabación → Añadir modelos nuevos al modo enfoque** (`focus_new_models`) activado, cualquier
modelo que añadas mientras el modo enfoque está activo se une a él automáticamente. Si el modo enfoque no
está activo, no cambia nada.

## Notificaciones

Las notificaciones son por modelo. Activa **Avisarme** en el menú del modelo y asegúrate de que
**Ajustes → Notificaciones y ventana → Avisar cuando un modelo con campana se ponga en directo** esté
activado.

El motor envía la notificación a través de la aplicación de escritorio. Si la aplicación está cerrada, no
hay notificación del sistema, pero la grabación sigue ocurriendo cuando el motor está en marcha.

## Vistas En directo y Modelos

La sección **En directo** tiene un cuadro de búsqueda, filtros de estado, un selector de orden y dos
diseños: **Miniaturas** y una **Tabla** compacta con estado, detalles de la grabación, último vídeo grabado
y acciones rápidas. El orden predeterminado es **plataforma**: la lista se agrupa por plataforma con un
encabezado para cada una y los modelos se ordenan alfabéticamente dentro de cada grupo. **Orden: prioridad**
pone primero los modelos de mayor prioridad; **Orden: nombre** ordena toda la lista por nombre.

La sección **Modelos** muestra tarjetas compactas agrupadas por plataforma, ordenadas de la A a la Z o de
la Z a la A dentro de cada grupo, con filtros por estado y plataforma, búsqueda, búsqueda por enlace,
añadir modelo e importar/exportar YAML.

En cualquiera de las dos vistas puedes:

- buscar por nombre de modelo o pegar un enlace de sala para encontrar ese modelo exacto en su plataforma;
- filtrar **Todos**, **Grabando**, **En línea**, **Sin conexión**, **Pausados** (y los demás estados);
- ordenar por prioridad, nombre o plataforma en En directo, o de la A a la Z / de la Z a la A en Modelos;
- elegir **Todas las plataformas** o una sola plataforma;
- seleccionar varios modelos en En directo con el botón de casilla para pausarlos, reanudarlos,
  repriorizarlos, enfocarlos o eliminarlos de una vez;
- pausar, priorizar, ver en directo o abrir el perfil de un modelo.

Un modelo puede estar:

| Estado | Significado |
| --- | --- |
| **Sin conexión** | No está en directo ahora mismo. |
| **En línea, sin grabar** | En directo, pero esperando un hueco o no grabable. |
| **Grabando** | El motor está capturando el directo. |
| **Pausado** | Desactivado en `models.db`. |
| **En espera** | En directo, pero el límite de grabaciones está lleno y no hay ninguna grabación de menor prioridad que desplazar. |
| **No se puede grabar** | En directo pero privado, protegido con contraseña, bloqueado geográficamente o no disponible por otro motivo. |

## Eliminar o pausar

- **Pausar** mantiene el modelo en la lista pero deja de comprobarlo. Si el modelo se está grabando en ese
  momento, la grabación se cierra limpiamente y se pone en cola para renderizarse, y el modelo pasa a
  **Pausado**. **Reanudar** hace que se vuelva a vigilar de inmediato.
- **Eliminar** lo borra de `models.db`. Los vídeos existentes no se eliminan.
- Eliminar un vídeo de la biblioteca no elimina el modelo.

## Migración desde `urls.txt`

Las versiones anteriores guardaban la lista en `urls.txt`. La primera vez que se inicia el motor nuevo,
crea `models.db` a partir de `urls.txt`, `config.yaml` y `app_state.json`, y conserva el original como
`urls.txt.bak`.

La migración es unidireccional. Después de ella, `models.db` es la única fuente de verdad; el antiguo `models.yaml` se importa una vez y se conserva como `models.yaml.migrated`.

## Datos del perfil público

La página del modelo muestra la información de perfil público que publica la plataforma: nombre visible,
nombre real y fecha de nacimiento cuando la plataforma los muestra en el perfil público, seguidores, edad
(solo si el modelo no la oculta), ubicación, idiomas, intereses/servicios, estado, último directo, lista de
deseos y los enlaces escritos en la descripción. También enumera los campos de su perfil público: género,
pelo, ojos, cuerpo, etnia, subcultura, etiquetas, altura y peso cuando están disponibles, tarifas privadas
y de grupo en Stripchat, club de fans y listas de actividad. Estos datos se almacenan en caché localmente
y se actualizan a petición. Si la plataforma no responde, se muestra la copia en caché con un aviso.

También se incluyen las salas de AmateurTV: su API de espectáculos ya publica la foto, el tema y los
servicios ofrecidos.

También se descargan conjuntos públicos gratuitos de fotos y vídeos de la galería de la plataforma. Los
conjuntos de Chaturbate marcados como gratuitos (sin tokens, que no son de club de fans) se resuelven a
través de su API pública de galería: las fotos se guardan en la caché de medios local y los vídeos
públicos se reproducen dentro de la aplicación. Los conjuntos de pago o de club de fans nunca se
descargan.

Si un modelo está en tu lista en otra plataforma con el mismo nombre y este no tiene foto, se usa en su
lugar la foto guardada de la otra plataforma.

La foto de perfil también se descarga en segundo plano para cada modelo de la lista, de uno en uno, para
que la vista En directo muestre avatares reales en lugar de iniciales. Puede tardar un rato con una lista
larga porque el motor espacia las peticiones para evitar los límites de velocidad de las plataformas.

La página del modelo también muestra etiquetas automáticas derivadas del perfil público (idiomas, país,
intereses, género). Se guardan en `auto_tags.json` en la carpeta de datos y nunca sobrescriben las
etiquetas que escribes tú.

Los datos de perfil son opcionales. La grabación funciona sin ellos; los perfiles siempre se limitan a los
datos públicos de la propia plataforma.
