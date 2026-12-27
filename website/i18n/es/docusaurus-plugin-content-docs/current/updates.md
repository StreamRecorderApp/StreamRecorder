---
title: Actualizaciones
sidebar_position: 10
description: Canales estable y beta, actualizaciones firmadas y comportamiento específico por plataforma.
---

# Actualizaciones

StreamRecorder se actualiza desde la propia aplicación. La vista **Sistema** muestra la versión
instalada, la última versión disponible y un botón para descargarla e instalarla.

## Comprobar si hay actualizaciones

1. Abre **Sistema**.
2. La aplicación comprueba la última versión publicada y muestra una de estas opciones:
   - **Al día**;
   - **Nueva versión** con el número de versión;
   - **Descargando…** con un porcentaje;
   - **Listo para instalar** con un botón **Reiniciar ahora**.
3. Pulsa **Buscar actualizaciones** para forzar una comprobación.

Cuando se encuentra una nueva versión al inicio, o al pulsar **Actualizar** en **Sistema**, la
aplicación abre una ventana con las notas de la versión renderizadas y un botón **Actualizar
ahora**. Puedes cerrarla con **Más tarde**, el botón de cerrar, `Esc` o haciendo clic fuera; una
versión descartada no se vuelve a abrir automáticamente, aunque la actualización sigue disponible
en **Sistema** con un pequeño punto en la entrada de Sistema. Las notas se muestran en el idioma
seleccionado en la aplicación (inglés o español).

El motor sirve el manifiesto de actualizaciones en:

```text
/api/updates/latest.json
```

El manifiesto y las firmas los produce el flujo de trabajo de compilación. La aplicación verifica
la firma antes de instalar.

## Canales

Elige el canal en **Ajustes → General → Canal de actualizaciones**.

| Canal | Qué ofrece |
| --- | --- |
| **Estable** | La última versión final. |
| **Beta** | La última versión preliminar, incluidas las compilaciones de prueba. |

Las versiones con un guion en la etiqueta (por ejemplo `0.10.0-beta.1`) se marcan como versiones
preliminares. El canal estable las ignora; el canal beta las ofrece.

Cambiar de canal no degrada una versión instalada. Solo cambia lo que ofrecen las futuras
comprobaciones.

## Qué ocurre durante una actualización

1. La aplicación descarga el nuevo paquete en segundo plano.
2. Se verifica la firma.
3. La aplicación pide reiniciar.
4. Al reiniciar, el instalador sustituye los archivos del programa.
5. Tu carpeta de datos, ajustes, modelos y grabaciones se conservan.

En Windows, la aplicación puede necesitar cerrar el motor antes de sustituir
`StreamRecorderEngine.exe`. La aplicación se encarga de ello automáticamente. Si un antivirus
bloquea la sustitución, cierra la aplicación, ejecuta el instalador manualmente desde la página de
la versión y vuelve a abrirla.

## Linux

- **AppImage** se actualiza por sí mismo.
- Los paquetes **`.deb`** y **`.rpm`** no se sustituyen directamente. Descarga el nuevo paquete y
  vuelve a instalarlo con tu gestor de paquetes.

Ninguno de los dos métodos toca tu carpeta de datos.

## Actualización manual

Si falla la actualización desde la aplicación:

1. Descarga el instalador para tu sistema desde
   [GitHub Releases](https://github.com/StreamRecorderApp/StreamRecorder/releases/latest).
2. Cierra StreamRecorder por completo, incluido el icono de la bandeja.
3. Ejecuta el instalador.
4. Abre la aplicación y confirma la versión en **Sistema**.

Tu configuración y tus grabaciones permanecen en la carpeta de datos.

## Para mantenedores

El flujo de trabajo de compilación (`.github/workflows/build.yml`) se ejecuta en cada push a `main`
o `dev` y genera instaladores como artefactos. Una etiqueta enviada crea una versión:

- una etiqueta con guion (`0.10.0-beta.1`) crea una **versión preliminar**;
- una etiqueta simple (`0.10.0`) crea una **versión estable**.

Antes de publicar, mantén la versión sincronizada en:

- `app/package.json`
- `app/package-lock.json` (dos lugares)
- `app/src-tauri/tauri.conf.json`

Las notas de versión pueden escribirse en inglés y español (la página de la versión de GitHub usa
un selector de idioma y la aplicación elige las notas correspondientes). La clave privada de firma
se guarda como el secreto `TAURI_SIGNING_PRIVATE_KEY`. La clave pública está en la configuración
de Tauri.

## Solución de problemas

### «Actualización disponible» nunca aparece

- Comprueba que la aplicación puede acceder a GitHub.
- Prueba **Buscar actualizaciones** en **Sistema**.
- Cambia entre Estable y Beta y vuelve a comprobar.
- Confirma que la versión instalada es anterior a la última publicada.

### La descarga termina pero la instalación falla

- Cierra la aplicación y el icono de la bandeja, y ejecuta el instalador manualmente.
- En Windows, revisa la cuarentena del antivirus.
- En Linux, usa el paquete de tu distribución en lugar del AppImage.

### La aplicación dice que la firma no es válida

No instales ese archivo. Descárgalo de nuevo desde la página oficial de la versión. Si el problema
persiste, abre una incidencia con la versión, el sistema operativo y el registro.
