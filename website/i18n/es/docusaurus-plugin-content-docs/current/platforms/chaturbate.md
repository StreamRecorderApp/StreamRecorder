---
title: Cómo grabar un directo de Chaturbate
sidebar_position: 1
slug: /record-chaturbate
description: Graba automáticamente un directo de Chaturbate con StreamRecorder. Añade el modelo una sola vez y la aplicación graba cada emisión pública como un único MP4 con sonido.
keywords:
  - grabar chaturbate
  - grabador de chaturbate
  - grabador de directos de chaturbate
  - software para grabar chaturbate
  - descargar chaturbate
  - chaturbate hls
---

# Cómo grabar un directo de Chaturbate

StreamRecorder graba las salas de Chaturbate automáticamente mientras están **en directo y públicas**. Añades
el modelo una sola vez; a partir de entonces, la aplicación comprueba la sala en segundo plano y empieza a grabar
por sí sola cuando comienza la emisión, sin escribir ningún comando.

Cada sesión acaba siendo **un archivo MP4 con vídeo y audio**, no una carpeta de fragmentos.

## Qué necesitas

- La aplicación de escritorio para [Windows, macOS o Linux](/docs/install), o el motor ejecutado desde el código fuente.
- El nombre de usuario del modelo, por ejemplo `modelname` de `https://chaturbate.com/modelname/`.
- Suficiente espacio en disco: una emisión larga a 1080p puede ocupar varios gigabytes.

## Paso a paso

1. Abre la vista **En directo** y elige **Añadir modelo**.
2. Pega la URL de la sala o solo el nombre de usuario y elige **Chaturbate** como plataforma. También puedes
   pegar el enlace en un cuadro de búsqueda de modelos para filtrar ese modelo exacto en Chaturbate.
3. Deja el modelo habilitado. La aplicación muestra *sin conexión*, *en directo* o *grabando* junto al nombre.
4. Cuando el modelo pasa a ser público, la grabación empieza sola y la tarjeta muestra el tiempo transcurrido
   y la tasa de bits actual.
5. Cuando termina la emisión, los fragmentos se combinan en un MP4 en tu carpeta de grabaciones y el
   vídeo aparece en la **Biblioteca**.

También puedes iniciar una grabación manualmente desde el menú del modelo y pausar la visualización de un modelo
concreto sin eliminarlo.

## Cómo funciona la grabación en Chaturbate

Chaturbate sirve una lista de reproducción HLS (`m3u8`) que solo es válida mientras la sala es pública. El motor:

- pregunta a la API pública de la sala cuál es la URL actual del directo;
- escribe los segmentos en una carpeta temporal a medida que llegan;
- los combina al final, ya sea reempaquetando sin recodificar o recodificando con la GPU.

Como la URL del directo es **de un solo uso**, la aplicación solicita una nueva para el **visor en directo**, de modo
que ver una sala en la cuadrícula no interrumpe una grabación en curso.

:::note
Chaturbate limita la frecuencia de su API. Comprobar modelos con demasiada frecuencia devuelve HTTP 429, así que el motor
espacia las comprobaciones y sigue funcionando; una comprobación bloqueada no marca al modelo como sin conexión.
:::

## Qué no se puede grabar

- **Espectáculos privados, en grupo y con entradas.** El grabador solo gestiona salas públicas.
- **Salas protegidas con contraseña o bloqueadas geográficamente.**
- **Cuentas eliminadas o renombradas.**

Es intencionado: StreamRecorder graba lo que la plataforma publica públicamente.

## Calidad y tamaño

Si la sala ofrece varias variantes HLS, el selector de calidad del visor en directo te permite elegir
una por mosaico o dejarlo en **Automático**. Para las grabaciones, el motor toma la mejor variante que
ofrece la plataforma, y **Ajustes → Vídeo final** decide si el resultado se reempaqueta (rápido, misma
calidad) o se recodifica con la GPU (más pequeño, con respaldo de CPU si no hay codificador GPU disponible).

## Preguntas frecuentes

**¿Graba el chat?** No. Solo el vídeo y el audio del directo.

**¿Puede grabar varios modelos a la vez?** Sí. El número de grabaciones simultáneas se configura en
**Ajustes → Grabación**; cada modelo tiene su propia prioridad para que los importantes empiecen primero.

**¿Qué pasa si se corta la conexión?** El motor mantiene la sesión y se reconecta. Obtienes un
archivo por sesión, no uno por interrupción.

**¿Dónde se guardan los archivos?** En la carpeta de grabaciones de `config.yaml`, agrupados por modelo y
fecha. Puedes cambiarla en **Ajustes → Rutas**.

## Relacionado

- [Añadir y gestionar modelos](/docs/models)
- [Ajustes de grabación](/docs/recording)
- [Renderizado y codificación por GPU](/docs/rendering)
- [Grabar un directo de Stripchat](/docs/record-stripchat) · [AmateurTV](/docs/record-amateurtv) · [CamSoda](/docs/record-camsoda)

:::note
Graba solo contenido que puedas conservar legalmente. Respeta los términos de la plataforma y la legislación de tu
país.
:::
