---
title: Cómo grabar un directo de AmateurTV
sidebar_position: 3
slug: /record-amateurtv
description: Graba un directo de AmateurTV (amateur.tv) con StreamRecorder, incluidos los flujos HLS cifrados y las salas EasyStream, con reconexión automática y un archivo por sesión.
keywords:
  - grabar amateurtv
  - grabador de amateurtv
  - grabador de amateur.tv
  - grabador de directos de amateurtv
  - descargar amateurtv
  - grabador de easystream
---

# Cómo grabar un directo de AmateurTV

StreamRecorder graba automáticamente salas de [amateur.tv](https://www.amateur.tv) mientras están
**en directo y públicas**. AmateurTV es la más peculiar de las plataformas compatibles: los directos están
cifrados y algunas salas no publican una lista de reproducción HLS normal, así que el motor gestiona ambos casos.

El resultado sigue siendo **un MP4 por sesión**, con vídeo y audio. Si el modelo cambia la
resolución a mitad de una emisión, cada resolución acaba en su propio MP4 (las partes con la
misma resolución se unen).

## Qué necesitas

- La aplicación de escritorio para [Windows, macOS o Linux](/docs/install), o el motor ejecutado desde el código fuente.
- El nombre de la sala: en `https://www.amateur.tv/modelname`, es `modelname`.
- Espacio en disco para las grabaciones.

## Paso a paso

1. Abre **En directo** y elige **Añadir modelo**.
2. Pega la URL de la sala o el nombre y elige **AmateurTV** como plataforma. También puedes pegar
   el enlace en un cuadro de búsqueda de modelos para filtrar ese modelo exacto en AmateurTV.
3. Deja el modelo habilitado. La tarjeta muestra *sin conexión*, *en directo* o *grabando*.
4. La grabación empieza sola cuando la sala pasa a ser pública.
5. Cuando termina la emisión, los fragmentos se combinan y el vídeo aparece en la **Biblioteca**.

## Los dos tipos de salas de AmateurTV

AmateurTV no usa un único protocolo para todas las salas, y el motor se ocupa de ambos.

### HLS público con SAMPLE-AES

La mayoría de las salas publican una lista de reproducción HLS cuyos segmentos están cifrados con **SAMPLE-AES**. La pega es
que AmateurTV publica la clave de descifrado justo al lado de la lista de reproducción, en claro. El motor
descarga esa clave, la conserva con la sesión y deja que ffmpeg descifre mientras combina, de modo que el
MP4 final es un vídeo normal sin cifrar.

### Salas EasyStream

Algunas salas (subdominios de `easystream`) **no** publican ninguna lista de reproducción HLS grabable. Su
vídeo llega por un **WebSocket** como MP4 fragmentado con ClearKey. El motor tiene un cliente nativo
para ese protocolo y también graba esas salas; internamente se almacenan como
`easystream://<sub>/<user>`.

No tienes que saber de qué tipo es una sala: añádela igual y el motor elige la ruta
correcta.

## Grabaciones continuas

Un directo de AmateurTV es un único fMP4 que nunca «termina», así que el grabador numera los fragmentos a medida que
llegan. Si la conexión deja de enviar datos (la sala se congela, la red se cae, el token
caduca), el motor **se reconecta en la misma sesión** en lugar de cerrar el archivo:

- vuelve a solicitar la lista de reproducción y sigue añadiendo datos;
- un cambio real de formato (otra capa u otra resolución) abre una nueva **parte** en la misma sesión;
  las partes con la misma resolución se unen en un solo archivo al final.

Eso es lo que evita el problema de «un vídeo nuevo cada pocos minutos». Una emisión de dos horas debería darte
un único archivo de dos horas, no treinta pequeños.

## Qué no se puede grabar

- **Espectáculos privados y en grupo.** Solo se graban salas públicas.
- **Salas que cifran sin publicar una clave utilizable.** En ese caso la aplicación indica que la sala está
  en directo pero no se puede grabar, en lugar de generar en silencio un archivo dañado.
- **Salas protegidas con contraseña o bloqueadas geográficamente.**

:::tip
El antiguo dominio `amateurtv.com` ya no funciona; el motor usa `amateur.tv`, el sitio actual.
:::

## Calidad y tamaño

AmateurTV publica una única variante principal por sala, así que la calidad es la que envía el modelo.
Puedes recodificar con la GPU en **Ajustes → Vídeo final** para ahorrar espacio, o conservar el
directo original reempaquetado sin pérdida de calidad.

## Preguntas frecuentes

**¿El vídeo queda cifrado después de grabar?** No. La clave se descarga durante la sesión y el
MP4 que obtienes se reproduce en cualquier reproductor.

**¿Por qué ha creado varios archivos?** Solo si el directo cambió realmente de resolución a mitad de la emisión. Una nueva
capa o resolución se graba como una parte de la misma sesión; las partes con la misma resolución se
unen en un solo MP4 y un cambio real de resolución se guarda como un vídeo por resolución.

**¿El visor en directo funciona con estas salas?** Sí, incluidas las de EasyStream.

**¿Funciona sin ffmpeg?** No. El motor usa ffmpeg para combinar y descifrar.

## Relacionado

- [Ajustes de grabación](/docs/recording)
- [Renderizado y codificación por GPU](/docs/rendering)
- [Solución de problemas](/docs/troubleshooting)
- [Grabar un directo de Chaturbate](/docs/record-chaturbate) · [Stripchat](/docs/record-stripchat) · [CamSoda](/docs/record-camsoda)

:::note
Graba solo contenido que puedas conservar legalmente. Respeta los términos de la plataforma y la legislación de tu
país.
:::
