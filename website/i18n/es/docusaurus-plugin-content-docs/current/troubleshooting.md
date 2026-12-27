---
title: Solución de problemas
sidebar_position: 13
description: Soluciona problemas comunes de instalación, grabación, renderizado, visor y actualizaciones.
---

# Solución de problemas

Empieza por **Actividad** (últimos eventos y renderizados terminados) o **Sistema → Registro**. La mayoría de los problemas
dejan una línea allí con la plataforma, el archivo o el error de ffmpeg.

Guías prácticas: [instalar paso a paso](/docs/guides/install-streamrecorder),
[grabar desde el primer segmento](/docs/guides/record-from-first-segment),
[visor en directo](/docs/guides/live-viewer), [errores HTTP 403 y 410](/docs/guides/http-403-410),
[huecos de continuidad](/docs/guides/continuity-gaps) y
[sincronización de audio y vídeo](/docs/guides/audio-video-desync).

## La aplicación no se abre {#the-app-does-not-open}

### Windows

- Si SmartScreen lo bloquea, elige **Más información → Ejecutar de todas formas**.
- Si la aplicación indica que el puerto está ocupado, otra instancia de StreamRecorder u otro programa está usando el puerto
  `8085`. Cierra la instancia antigua o establece `STREAMRECORDER_PORT` en un puerto libre.
- Consulta el Visor de eventos de Windows si el proceso termina de inmediato.

### macOS

Si macOS indica que la aplicación está dañada o no se puede verificar:

```bash
xattr -dr com.apple.quarantine /Applications/StreamRecorder.app
```

Después, vuelve a abrirla. Si sigue fallando, comprueba que la versión coincida con tu versión de macOS.

#### El motor no se inicia (código 255): 0.11.1 y anteriores

La ventana se abre, pero el aviso indica que el motor se detuvo con `código 255`, y la comprobación de actualizaciones
también falla (la aplicación pide al motor la lista de versiones). Esas versiones estaban firmadas con el runtime endurecido,
que impide que el motor cargue sus propias bibliotecas de Python.

Actualiza a **0.11.2 o posterior** o vuelve a firmar la aplicación instalada:

```bash
codesign --force --deep --sign - /Applications/StreamRecorder.app
open /Applications/StreamRecorder.app
```

Como la comprobación de actualizaciones necesita el motor en esas versiones, la versión nueva debe descargarse
a mano desde la página de versiones.

### Linux

- Instala el entorno de ejecución WebKitGTK (`libwebkit2gtk-4.1-0` en Debian/Ubuntu).
- Ejecuta el AppImage desde una terminal para ver el error:

```bash
chmod +x StreamRecorder_*.AppImage
./StreamRecorder_*.AppImage
```

- Si la aplicación necesita una glibc más reciente, usa el paquete de tu distribución o compílala desde el código fuente.

## No se encuentra ffmpeg {#ffmpeg-is-not-found}

Síntomas: las grabaciones nunca empiezan, los renderizados fallan de inmediato o el registro indica que falta `ffmpeg`.

1. Comprueba que ffmpeg se ejecuta:

```bash
ffmpeg -version
ffprobe -version
```

2. Instálalo si es necesario:

```bash
# macOS
brew install ffmpeg

# Debian / Ubuntu
sudo apt install ffmpeg

# Fedora
sudo dnf install ffmpeg
```

3. O indica la ruta completa en **Ajustes → Rutas → Ruta de ffmpeg**.
4. En Windows, el instalador incluye ffmpeg. Si moviste la aplicación manualmente, vuelve a instalarla o indica
   en el ajuste un `ffmpeg.exe` válido.

## No se graba nada

Comprueba esto en orden:

1. **La vigilancia está activa.** La píldora de la barra superior debe decir **Vigilando**, no **Vigilancia detenida**.
2. **El modelo está habilitado.** Un modelo pausado no se comprueba.
3. **El modelo está en directo y es público.** Las salas privadas, protegidas con contraseña y bloqueadas geográficamente no se pueden
   grabar.
4. **Modo solo.** Si el modo solo está activo, solo se vigilan los modelos seleccionados.
5. **Límite de grabaciones.** Si se alcanza el máximo, el modelo puede estar **En espera**. Sube el límite
   o da al modelo una prioridad mayor.
6. **Espacio en disco.** La protección de espacio libre pausa las grabaciones nuevas por debajo de `min_free_gb`.
7. **Error de plataforma.** Se registra un 429, un tiempo de espera agotado o un error HTTP. Espera y deja que el siguiente ciclo lo reintente.

### Chaturbate devuelve 429

Chaturbate limita la tasa de peticiones. Aumenta **Comprobar los canales cada** a 60 segundos o más y
evita ejecutar dos instancias con la misma lista de modelos.

### El modelo muestra «No se puede grabar»

La plataforma informa de que la emisión no se puede grabar: show privado, contraseña, bloqueo regional,
sala eliminada o un formato que el adaptador no admite. El motivo se muestra en el estado del modelo y
en el registro.

## La grabación se detiene sola

- **Vigilante de atascos.** Si no llegan segmentos durante `stall_seconds`, la grabación se cierra y se
  vuelve a abrir. Es normal en emisiones inestables.
- **Interrupción por prioridad.** Un modelo de mayor prioridad ocupó la ranura. La grabación se cerró y se puso en cola para
  renderizarse.
- **Protección de disco.** El espacio libre cayó por debajo de `min_free_gb`.
- **Cambio de red o de plataforma.** La emisión terminó o la plataforma rotó la URL.

El registro indica cuál ocurrió.

### Fotogramas congelados o fragmentos perdidos

Una conexión inestable o una CDN que rota tokens puede dejar huecos en una grabación. El registro te dice
exactamente qué ocurrió y en qué sesión:

- `continuity gap on video: missing segment N`: no se pudo descargar un segmento antes de que saliera
  de la ventana de la lista de reproducción. La línea incluye la duración aproximada y el último error.
- `video segment N recovered after N attempt(s)`: el segmento falló al principio y llegó en un
  reintento.
- `fixed N stream time restart(s)`: la plataforma reinició la línea de tiempo y la unión final la desplazó
  de nuevo a su sitio.
- `closed N time gap(s) ... to prevent the video from freezing`: los fragmentos perdidos dejaron un hueco coincidente
  en todas las pistas, así que la unión lo cerró sin desincronizar audio y vídeo.
- `N s time gap ... left open`: el hueco solo afectaba a algunas pistas (o el audio se graba
  por separado), así que se dejó intacto y puede aparecer como una pausa en el vídeo final.

Si el registro muestra varios segmentos perdidos de un mismo modelo, el problema suele estar en que la plataforma
o su CDN descarta fragmentos; prueba una calidad de grabación menor o revisa la conexión. Un único
hueco suele causar solo un salto breve y el resto de la grabación está intacto. Consulta
[Huecos de continuidad](/docs/guides/continuity-gaps) y [Audio y vídeo desincronizados](/docs/guides/audio-video-desync).

## Un renderizado falla

1. Lee el error en **Renderizado → Terminados** o en el registro.
2. Comprueba el espacio libre en el disco de salida.
3. Confirma que ffmpeg puede leer la sesión temporal.
4. Pulsa **Buscar temporales** para reintentarlo.
5. Si el modo copia falla, prueba a recodificar con un códec compatible.

### La codificación por GPU no está disponible

StreamRecorder detecta y prueba NVENC (NVIDIA), AMF (AMD), Quick Sync (Intel), VA-API (Linux)
y VideoToolbox (macOS), y recurre al siguiente codificador de GPU o a la CPU. El registro muestra cuál
se usó y por qué falló un candidato.

- Comprueba la lista de codificadores:

```powershell
ffmpeg -hide_banner -encoders | Select-String "nvenc|amf|qsv|vaapi"
```

```bash
ffmpeg -hide_banner -encoders | grep -E "nvenc|amf|qsv|vaapi"
```

- En Windows, actualiza el controlador de la GPU (NVIDIA, AMD o Intel). Las GPU de portátiles pueden desactivar la
  codificación por hardware con la batería o cuando la GPU dedicada no está en uso.
- En Linux con VA-API, comprueba que existe `/dev/dri/renderD*` y que el usuario puede acceder a él.
- Si no hay ningún codificador de GPU utilizable, **Unir sin recodificar** no necesita GPU en absoluto; al
  recodificar, el respaldo de CPU sigue produciendo el códec elegido, pero es mucho más lento.

### El archivo de salida está vacío o es muy pequeño

- La sesión no tenía segmentos reales. El motor elimina las sesiones vacías.
- La grabación se detuvo antes de que llegara el primer segmento.
- El disco de salida se quedó sin espacio.
- El renderizado se interrumpió; usa **Buscar temporales**.

## El visor en directo no funciona {#the-live-viewer-does-not-work}

### Casilla en negro

- Confirma que el modelo está en directo en la plataforma.
- Cierra y vuelve a abrir la casilla; puede que el token haya caducado.
- Consulta **Actividad** o **Sistema → Registro** para ver una línea de `Live viewer` con el nombre del modelo, la sesión,
  la lista de reproducción o el segmento y el motivo del HTTP 403, 404 o del tiempo de espera agotado.
- Asegúrate de que el motor está en ejecución.

### Sin audio

- Comprueba el volumen y el botón de silencio.
- Solo la casilla seleccionada reproduce audio; selecciona primero la casilla.
- El audio de Chaturbate es compatible. Algunas emisiones no tienen pista de audio.
- En Linux, instala el backend multimedia WebKitGTK.

### «Demasiadas emisiones»

El visor admite nueve casillas a la vez. Cierra una antes de abrir otra.

## La biblioteca está vacía

1. Comprueba **Ajustes → Rutas → Carpeta de grabaciones**.
2. Confirma que hay archivos `.mp4` allí.
3. Pulsa **Actualizar** en la Biblioteca.
4. Comprueba los permisos de la carpeta.
5. Si moviste la carpeta, actualiza la ruta y actualiza la vista.

La Biblioteca lee la carpeta; no importa archivos de otras ubicaciones automáticamente.

## Desaparecieron los favoritos o las listas de reproducción

Se guardan en `favorites.json` y `playlists.json` en la carpeta de datos. Si la carpeta de datos
cambió (modo portátil, `STREAMRECORDER_DATA`, reinstalación), la aplicación está mirando un conjunto distinto
de archivos. Copia los archivos JSON a la carpeta de datos nueva.

## Las estadísticas tardan mucho

El primer cálculo de Estadísticas mide cada vídeo con ffprobe. En una biblioteca grande o un disco lento
puede tardar minutos. Las ejecuciones posteriores usan la caché de duración. Pulsa **Actualizar** solo cuando los archivos
hayan cambiado fuera de la aplicación.

## La actualización no se instala

- Cierra la aplicación y el icono de la bandeja, y ejecuta el instalador manualmente.
- En Windows, comprueba la cuarentena del antivirus.
- En Linux, `.deb` y `.rpm` se reinstalan manualmente; solo el AppImage se actualiza a sí mismo.
- Si la firma no es válida, descarga el archivo de nuevo desde la página oficial de versiones.

## Restablecer la configuración

Haz primero una copia de seguridad de la carpeta de datos. Después:

1. Cierra la aplicación por completo.
2. Cambia el nombre de `config.yaml` a `config.yaml.bak`.
3. Inicia la aplicación. Crea una configuración predeterminada nueva.
4. Vuelve a añadir tus rutas y ajustes.

No elimines `models.yaml` salvo que quieras perder la lista de modelos. No elimines la carpeta de grabaciones
salvo que quieras perder los vídeos.

## Obtener ayuda

Abre una incidencia en
[github.com/StreamRecorderApp/StreamRecorder/issues](https://github.com/StreamRecorderApp/StreamRecorder/issues)
con:

- la versión de StreamRecorder (vista Sistema);
- el sistema operativo y su versión;
- qué esperabas y qué ocurrió;
- las líneas relevantes del registro;
- si el problema es de instalación, grabación, renderizado, visor en directo o biblioteca.

No pegues URL de emisiones con tokens, cookies ni otros datos privados.
