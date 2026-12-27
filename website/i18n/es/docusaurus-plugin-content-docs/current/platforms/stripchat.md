---
title: Cómo grabar un directo de Stripchat
sidebar_position: 2
slug: /record-stripchat
description: Graba automáticamente un directo de Stripchat con StreamRecorder. Añade la sala una vez y obtén un MP4 por cada emisión pública, con selección de calidad y reconexión automática.
keywords:
  - grabar stripchat
  - grabador de stripchat
  - grabador de directos de stripchat
  - software para grabar stripchat
  - descargar stripchat
---

# Cómo grabar un directo de Stripchat

StreamRecorder sigue las salas de Stripchat que añades y las graba automáticamente mientras están
**en directo y públicas**. No hay ningún comando que ejecutar ni ninguna URL que actualizar: la aplicación comprueba la sala en
segundo plano y empieza cuando lo hace la emisión.

Cada emisión se guarda como **un archivo MP4 con vídeo y audio**.

## Qué necesitas

- La aplicación de escritorio para [Windows, macOS o Linux](/docs/install), o el motor ejecutado desde el código fuente.
- El nombre de usuario del modelo: en `https://stripchat.com/modelname/`, es `modelname`.
- Espacio libre para las grabaciones. Una emisión larga a 1080p puede ocupar varios gigabytes.

## Paso a paso

1. Abre **En directo** y elige **Añadir modelo**.
2. Pega la URL de la sala o el nombre de usuario; la plataforma se detecta automáticamente, o elige **Stripchat** a mano.
   También puedes pegar el enlace en un cuadro de búsqueda de modelos para filtrar ese modelo exacto en Stripchat.
3. Deja el modelo habilitado y espera. La tarjeta muestra *sin conexión*, *en directo* o *grabando*.
4. Cuando la sala pasa a ser pública, la grabación empieza y la tarjeta muestra el tiempo transcurrido.
5. Cuando termina la emisión, los fragmentos se combinan en la carpeta de grabaciones y el vídeo aparece
   en la **Biblioteca**, listo para reproducir.

## URL de las salas y prefijos de idioma

Stripchat ofrece sitios localizados, así que la misma sala puede aparecer como `stripchat.com/modelname` o como
`es.stripchat.com/modelname`, `de.stripchat.com/modelname`, etc.

Ambas formas funcionan: el motor lee la página pública de la sala y acepta URL con prefijo de idioma,
con o sin barra final. Si pegas la URL completa, la normaliza al nombre de usuario.

## Cómo funciona la grabación en Stripchat

El motor carga la página pública de la sala y extrae de ella la lista de reproducción HLS. A partir de ahí:

- los segmentos se escriben en una carpeta temporal a medida que llegan;
- la calidad es la mejor que ofrece la plataforma, o una variante concreta si elegiste una;
- al final todo se combina en un MP4, reempaquetado o recodificado con la GPU según
  tus ajustes.

Mientras hay una grabación en curso puedes abrir la misma sala en el **visor en directo**: este solicita su propia
URL de directo, así que la cuadrícula no interfiere con el archivo que se está escribiendo.

## Qué no se puede grabar

- **Espectáculos privados, en grupo y con entradas.** Solo se graban salas públicas.
- **Salas protegidas con contraseña o bloqueadas geográficamente.**
- **Salas que ya no existen o que cambiaron su nombre de usuario.**

## Calidad y almacenamiento

Cuando la sala publica varias variantes HLS, el **visor en directo** te permite elegir una por mosaico o
dejarlo en **Automático**. Las grabaciones toman la mejor variante de forma predeterminada.

Para que los archivos ocupen menos, activa la recodificación con GPU en **Ajustes → Vídeo final** (NVENC, AMF, Quick
Sync, VA-API o VideoToolbox, con respaldo de CPU) o fija un límite de tasa de bits. La **Biblioteca** muestra el
tamaño de cada archivo y puede limpiar los antiguos automáticamente.

## Preguntas frecuentes

**¿Funciona con la URL con prefijo de idioma?** Sí, `stripchat.com/user` y
`es.stripchat.com/user` se aceptan ambas.

**¿Puede grabar más de un modelo a la vez?** Sí, hasta el límite de
**Ajustes → Grabación**, con una prioridad por modelo.

**¿Y si el directo se queda atascado?** El motor se reconecta y continúa la misma sesión, así que obtienes
un archivo en lugar de muchos cortos.

**¿Necesito una cuenta?** No. La aplicación lee la sala pública igual que lo haría un navegador.

## Relacionado

- [Añadir y gestionar modelos](/docs/models)
- [Ajustes de grabación](/docs/recording)
- [Visor en directo](/docs/live-viewer)
- [Grabar un directo de Chaturbate](/docs/record-chaturbate) · [AmateurTV](/docs/record-amateurtv) · [CamSoda](/docs/record-camsoda)

:::note
Graba solo contenido que puedas conservar legalmente. Respeta los términos de la plataforma y la legislación de tu
país.
:::
