---
title: Contribuir
sidebar_position: 16
description: Cómo informar de errores, proponer cambios y contribuir con código o documentación.
---

# Contribuir

StreamRecorder es GPL-3.0 y se desarrolla en abierto. Los informes de errores, arreglos de
plataformas, traducciones y mejoras de documentación son bienvenidos.

## Antes de empezar

- Busca en las [incidencias existentes](https://github.com/StreamRecorderApp/StreamRecorder/issues)
  para evitar duplicados.
- Para un cambio grande, abre primero una incidencia para comentar el enfoque.
- No incluyas URL de directos con tokens, cookies ni datos privados en incidencias o registros.

## Modelo de ramas

- `main` es estable.
- `dev` es donde aterrizan primero los cambios.
- Crea una rama temática desde `dev`:

```bash
git checkout dev
git pull
git checkout -b fix/live-viewer-audio
```

Abre el pull request contra `dev`. `main` se actualiza desde `dev` para las versiones.

## Informar de un error

Incluye:

- versión de StreamRecorder (vista Sistema);
- sistema operativo y versión;
- pasos para reproducirlo;
- comportamiento esperado y real;
- líneas relevantes del registro de **Actividad** o **Sistema → Registro**;
- si el problema es de instalación, grabación, renderizado, visor o biblioteca.

Una captura o un vídeo corto ayuda en problemas de interfaz.

## Estilo de código

### Python

- Python 3.12+, con anotaciones de tipo cuando aclaren.
- Mantén la E/S bloqueante fuera del bucle de eventos; usa `asyncio.to_thread` para disco y
  subprocesos.
- Prefiere funciones pequeñas y nombres explícitos.
- El motor conserva textos de cara al usuario en español y los traduce mediante
  `core/locales/en.json`. Las cadenas nuevas necesitan una clave correspondiente en el catálogo
  inglés; usa marcadores con nombre y mantén el estilo.
- No añadas dependencias salvo que sean necesarias.

### Svelte / TypeScript

- Runes de Svelte 5 y los patrones de componentes existentes.
- Mantén las cadenas en `app/src/lib/locales/en.ts` y `es.ts`; no escribas texto de interfaz a
  mano.
- Sigue los tokens de diseño de `app/src/app.css` (`--bg`, `--panel`, `--accent`, etc.).
- Ejecuta `npm run check` antes de abrir el pull request.

### Documentación

- Esta web está en `website/` y usa Docusaurus.
- Escribe en inglés, como el README y las notas de versión, y añade la traducción española en
  `website/i18n/es/` cuando corresponda.
- Usa bloques de código con lenguaje.
- Mantén las instrucciones comprobables: nombra el menú, el ajuste y el valor predeterminado.
- Ejecuta `npm run build` en `website/` para detectar enlaces rotos.

## Comprobaciones

```bash
pip install -r requirements-dev.txt
python -m pytest
cd app && npm run check
cd website && npm run build
```

El flujo `Checks` ejecuta las pruebas y la comprobación de la app en cada push y pull request. Para
cambios en grabación o renderizado, ejecuta también una grabación y un render reales antes de abrir
el pull request. Indica qué probaste y en qué plataforma.

## Commits

- Mantén los commits centrados.
- Usa un asunto breve en imperativo, por ejemplo `Fix live viewer audio on Chaturbate`.
- Explica el porqué en el cuerpo cuando no sea obvio.
- No incluyas `config.yaml`, `models.db`, registros, grabaciones ni datos personales.

## Adaptadores de plataforma

Los cambios de plataforma son la causa más común de fallos. Al arreglar un adaptador:

- registra el estado HTTP y la respuesta de la plataforma cuando sea seguro;
- trata por separado los casos sin conexión, privados, con límite de peticiones y de formato
  cambiado;
- evita bucles de reintento que empeoren los límites;
- prueba el visor y el grabador, porque pueden usar URL distintas.

## Traducciones

La app tiene locales de interfaz en inglés y español:

```text
app/src/lib/locales/en.ts
app/src/lib/locales/es.ts
app/src/lib/locales/index.ts   # registro de idiomas y formato
```

Añade la clave en ambos archivos TS, conserva marcadores como `{n}` y comprueba el diseño con
cadenas largas. El motor tiene sus catálogos en `core/locales/`: `en.json` se carga junto al texto
en español, y añadir un idioma al motor es añadir `<code>.json` con las mismas claves y
marcadores. Las pruebas validan paridad de claves, marcadores y mensajes literales.

## Web de documentación

```bash
cd website
npm install
npm run start
```

El sitio se despliega con `.github/workflows/docs.yml` en cada push a `main`. Los pull requests
pueden compilarlo localmente con `npm run build`.

## Licencia

Al contribuir, aceptas que tu contribución se licencia bajo GPL-3.0. Consulta `LICENSE`.
