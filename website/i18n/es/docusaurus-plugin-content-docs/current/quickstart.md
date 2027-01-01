---
title: Inicio rápido
sidebar_position: 3
description: Añade un modelo, empieza a vigilar y encuentra la primera grabación.
---

# Inicio rápido

Esta es la ruta más corta desde una instalación nueva hasta un MP4 terminado.

## 1. Abre Resumen o Directo

La aplicación se abre en **Resumen**, con el nuevo espacio de trabajo Ledger a la izquierda (o en la parte superior si
cambiaste a pestañas horizontales). La barra superior muestra **Vigilancia detenida** mientras la vigilancia está desactivada. No la
inicies todavía; añade primero un modelo.

## 2. Añade un modelo

Abre **Directo** (o **Modelos**) y pulsa **Añadir modelo**. Puedes:

- pegar la URL de la sala, por ejemplo `https://chaturbate.com/example_model/`; o
- escribir el nombre de usuario y elegir la plataforma en el selector.

Las formas de URL admitidas son:

| Plataforma | Ejemplo |
| --- | --- |
| Chaturbate | `https://chaturbate.com/example_model/` |
| Stripchat | `https://stripchat.com/example_model` |
| AmateurTV | `https://www.amateur.tv/example_model` |
| CamSoda | `https://www.camsoda.com/example_model` |

También se aceptan prefijos de idioma como `https://stripchat.com/es/example_model` y
`https://www.amateur.tv/es/example_model`. Además, puedes pegar un enlace de sala en
el cuadro de búsqueda de Directo, Modelos, Visor, Estadísticas, Biblioteca o la paleta Ctrl+K para filtrar ese modelo
exacto en esa plataforma. Consulta [Espacio de trabajo e interfaz](/docs/workspace#search-and-the-command-palette).

En **Directo**, el modelo aparece en la cuadrícula o en la tabla compacta con su plataforma, prioridad y
estado de aviso; la lista se agrupa por plataforma de forma predeterminada. **Modelos** muestra tarjetas compactas
agrupadas por plataforma, con orden A–Z/Z–A y filtros por estado y plataforma.

## 3. Elige lo que importa

Abre el menú del modelo para:

- **Pausar** un modelo sin eliminarlo.
- Establecer prioridad **alta** o **baja**. Con un límite de grabaciones, los modelos de prioridad alta van primero.
- Activar **Avisarme cuando se conecte** para recibir una notificación del sistema cuando el modelo se conecte.
- Elegir **Añadir al modo solo** para grabar solo este modelo durante un tiempo. Los demás se omiten hasta
  que pulses **Volver a todas**.
- Abrir la página del modelo y pulsar **Ver en directo** para previsualizar la emisión en la sección **Visor**
  sin detener la grabadora.

## 4. Empieza a vigilar

Pulsa **Vigilancia detenida** en la barra superior. Cambia a **Vigilando** y el motor empieza a
comprobar los modelos habilitados.

Cuando un modelo se conecta y es público, la fila cambia a **Grabando**. **Resumen** muestra las grabaciones
activas y el progreso del renderizado de un vistazo, y **Renderizado** muestra la sesión activa en detalle.
**Horario** te permite restringir las grabaciones nuevas a una franja horaria.

La vigilancia puede detenerse en cualquier momento. Los renderizados que ya están en cola siguen funcionando.

## 5. Espera al renderizado

Cuando termina la emisión, el motor une los segmentos. El modo predeterminado es **Unir sin
recodificar**, que es rápido y sin pérdida.

El vídeo terminado aparece en:

- **Renderizado → Terminados**, con su duración, tamaño, códec y cuánto tardó el renderizado. Los vídeos
  unidos a partir de varias partes se marcan como tales.
- **Actividad**, junto a los últimos eventos del motor y los renderizados terminados.
- **Biblioteca**, donde se puede reproducir, marcar como favorito, etiquetar o añadir a una lista de reproducción.

El nombre de archivo predeterminado tiene este aspecto:

```text
example_model-Chaturbate-2026-12-07T21_14_08+01_00.mp4
```

Con **Una carpeta por modelo** activado, se guarda en una carpeta con el nombre del modelo.

## Ejecutar el motor sin la aplicación

Si prefieres la línea de comandos:

```bash
pip install -r requirements.txt
cp config.example.yaml config.yaml
cp models.example.yaml models.yaml  # optional legacy import on first start
python engine.py --data-dir . --port 8085
```

Después, abre la aplicación de escritorio apuntando a la misma carpeta de datos o usa la API local. Consulta
[CLI y API](/docs/cli) para ver los endpoints.

## Lista de comprobación del primer uso

- [ ] La carpeta de grabaciones está en un disco con suficiente espacio libre.
- [ ] La carpeta de temporales está en un disco rápido (SSD/NVMe es lo ideal).
- [ ] Se encuentra `ffmpeg` o se usa la compilación integrada de Windows.
- [ ] El intervalo de comprobación es razonable para el número de modelos (30 segundos es un buen comienzo).
- [ ] Se ha fijado un número máximo de grabaciones simultáneas si el ancho de banda o el disco son limitados.
- [ ] Las notificaciones funcionan (**Ajustes → Avisos y ventana → Probar aviso**).
- [ ] El canal de actualizaciones es **Estable** (**Ajustes → General**) salvo que quieras versiones de prueba.

## Siguientes pasos

- [Cómo instalar StreamRecorder](/docs/guides/install-streamrecorder)
- [Grabar desde el primer segmento](/docs/guides/record-from-first-segment)
- [Usar el visor en directo](/docs/guides/live-viewer)
- [Espacio de trabajo e interfaz](/docs/workspace)
- [Modelos y plataformas](/docs/models)
- [Comportamiento de la grabación](/docs/recording)
- [Renderizado y códecs](/docs/rendering)
- [Referencia de ajustes](/docs/settings)
