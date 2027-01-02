---
title: Cómo grabar un directo de CamSoda
sidebar_position: 4
slug: /record-camsoda
description: Graba un directo de CamSoda con StreamRecorder. Añade la sala una vez y obtén MP4 de sus emisiones públicas con reconexión.
keywords:
  - grabar camsoda
  - grabador de camsoda
  - grabador de directos de camsoda
  - software para grabar camsoda
  - descargar camsoda
---

# Cómo grabar un directo de CamSoda

StreamRecorder vigila las salas de CamSoda y las graba automáticamente mientras están **en directo y
públicas**. La grabación lee la página pública de la sala y su estado incrustado con huella TLS de
navegador, así que la misma sala funciona para el grabador y para el **visor en directo** al mismo
tiempo.

El resultado es **un MP4 por sesión**, con vídeo y audio.

## Qué necesitas

- La aplicación de escritorio para [Windows, macOS o Linux](/docs/install), o el motor ejecutado desde el código fuente.
- El nombre de usuario del modelo: en `https://www.camsoda.com/modelname`, es `modelname`.
- Espacio libre en disco para las grabaciones.

## Paso a paso

1. Abre **En directo** y elige **Añadir modelo**.
2. Pega la URL de la sala o el nombre de usuario y elige **CamSoda** como plataforma. También puedes pegar
   el enlace en un cuadro de búsqueda de modelos para filtrar ese modelo exacto en CamSoda.
3. Deja el modelo habilitado. La tarjeta muestra *sin conexión*, *en directo* o *grabando*.
4. Cuando la sala pasa a ser pública, la grabación empieza sola.
5. Cuando termina la emisión, los fragmentos se combinan y el vídeo aparece en la **Biblioteca**.

## Cómo funciona la grabación en CamSoda

El motor lee la página pública de la sala y el JSON incrustado `__PRELOADED_STATE__` para conocer
el estado. Si la sala es pública, el estado proporciona el servidor perimetral, el nombre del
directo y un **token**. El grabador construye la URL del directo a partir de esas partes y escribe
los segmentos en una carpeta temporal. Las peticiones de medios usan huella TLS de navegador porque
el CDN de CamSoda rechaza clientes de script con HTTP 403.

Cuando caduca el token o se corta la conexión, el motor pide uno nuevo y continúa la
misma sesión, así que obtienes un archivo por emisión.

La página pública del perfil también lista los posts de CamSoda de la modelo. Con **Descargar
automáticamente los posts de las modelos** activado en Ajustes, se guardan las fotos y vídeos
aprobados sin precio en tokens y sin acceso de club de fans junto con la foto de perfil; los posts
de pago, solo vista previa o de club de fans se omiten.

## Cuando CamSoda bloquea la petición

CamSoda está detrás de Cloudflare y a veces responde incluso a una petición de navegador con
**HTTP 403** o una página de desafío. En ese caso la aplicación marca la sala como *no grabable* y
lo explica en la tarjeta, en lugar de hacer como si estuviera sin conexión o escribir un archivo
dañado. Las salas privadas se indican aparte y una sala sin conexión no se marca como bloqueada.

Si una sala vuelve a funcionar más tarde, la aplicación borra el aviso por sí sola en la siguiente comprobación.

## Qué no se puede grabar

- **Espectáculos privados, en grupo y con entradas.** Solo se graban salas públicas.
- **Salas protegidas con contraseña o bloqueadas geográficamente.**
- **Salas a las que la plataforma se niega a describir a un cliente automatizado** (el caso 403 anterior).

## Calidad y tamaño

CamSoda envía un único directo por sala; la calidad es la que está emitiendo el modelo. Para reducir
el tamaño de los archivos, activa la recodificación con GPU en **Ajustes → Vídeo final** (NVENC, AMF, Quick Sync,
VA-API o VideoToolbox, con respaldo de CPU). El reempaquetado conserva la calidad original y es mucho
más rápido.

La **Biblioteca** muestra el tamaño de cada archivo y puede eliminar grabaciones antiguas automáticamente tras un número
de días.

## Preguntas frecuentes

**¿Necesita una cuenta?** No.

**¿Puede grabar varias salas a la vez?** Sí, hasta el límite de **Ajustes → Grabación**, con una
prioridad por modelo.

**¿Por qué una sala aparece como «no grabable»?** Casi siempre es el 403 o desafío de Cloudflare
descrito antes. La aplicación lo reintenta por su cuenta.

**¿Funciona el visor en directo?** Sí, con sonido, y no interrumpe una grabación en curso.

## Relacionado

- [Añadir y gestionar modelos](/docs/models)
- [Ajustes de grabación](/docs/recording)
- [Biblioteca](/docs/library)
- [Grabar un directo de Chaturbate](/docs/record-chaturbate) · [Stripchat](/docs/record-stripchat) · [AmateurTV](/docs/record-amateurtv)

:::note
Graba solo contenido que puedas conservar legalmente. Respeta los términos de la plataforma y la legislación de tu
país.
:::
