---
title: Ejecutar en un servidor (Docker)
sidebar_position: 4
description: Instala StreamRecorder con Docker en un servidor y usa el panel web desde cualquier navegador.
---

# Ejecutar en un servidor (Docker)

El motor es el mismo programa que usa la aplicación de escritorio. Sirve toda la interfaz como
página web, por lo que puede ejecutarse sin interfaz en un servidor y abrirla desde cualquier
navegador de tu red.

El repositorio incluye un `Dockerfile` y un `docker-compose.yml` listos para usar.

## Iniciarlo

```bash
git clone https://github.com/StreamRecorderApp/StreamRecorder.git
cd StreamRecorder
docker compose up -d --build
```

O usa la imagen publicada en lugar de compilarla:

```bash
docker compose pull
docker compose up -d
```

El panel escucha en el puerto `8085`:

- Desde el servidor: `http://127.0.0.1:8085`
- Desde otra máquina: `http://<server-ip>:8085`

La primera visita desde otra máquina pide el **token del motor**. Si no has definido
`SR_ENGINE_TOKEN`, se genera en el volumen de datos:

```bash
docker compose exec streamrecorder cat /data/.engine_token
```

Pégalo en el formulario (o abre `http://<server-ip>:8085/?token=<token>` una vez) y el navegador
guardará una cookie. Desde el panel puedes añadir modelos, iniciar grabaciones, ver el visor en
directo, explorar la biblioteca y cambiar los ajustes exactamente igual que en la aplicación de
escritorio.

La grabación no se inicia sola en un servidor. Pulsa el botón de vigilancia / inicio en el panel o
configura **Ajustes → Grabación → Al abrir la aplicación, vigilar** en **Se inicia activa** (o
**Como estaba al cerrar**) para que se reanude tras un reinicio.

## Volúmenes

| Volumen | Contenido |
| --- | --- |
| `./data` | `config.yaml`, `models.yaml`, token del motor, segmentos temporales y registros. |
| `./recordings` | Vídeos finalizados (`/recordings/StreamRecorder`). |

Haz copias de seguridad de `./data` para conservar tu lista de modelos y tus ajustes, y de
`./recordings` para los vídeos.

## Sin Docker

En cualquier máquina Linux con Python 3.12+, ffmpeg y los requisitos instalados:

```bash
pip install -r requirements.txt
python engine.py --data-dir ~/streamrecorder-data --host 0.0.0.0 --port 8085
```

`--host 0.0.0.0` hace que el panel sea accesible desde otras máquinas. Sin esa opción, el motor solo
escucha en `127.0.0.1`, igual que la aplicación de escritorio.

## Seguridad

El panel puede iniciar grabaciones, eliminar archivos y cambiar todos los ajustes, así que trata el
acceso como acceso total:

- Se requiere un token. Las peticiones desde otras máquinas lo necesitan; desde `127.0.0.1` el
  panel se abre directamente.
- No expongas el puerto `8085` a internet tal cual: el tráfico es HTTP sin cifrar y el token
  viajaría en texto plano. Si necesitas acceso remoto, ponlo detrás de un proxy inverso con HTTPS y
  autenticación (Caddy, nginx, Traefik…), o usa una VPN como WireGuard o Tailscale.
- Usa un token largo y aleatorio. Configúralo con `SR_ENGINE_TOKEN` en `docker-compose.yml` en lugar
  de depender del generado si prefieres gestionarlo tú mismo.

## Aceleración por hardware (opcional)

Por defecto los vídeos se unen sin recodificar (`render_mode: copy`), lo que funciona en cualquier
CPU. Si tu servidor tiene una GPU compatible y quieres recodificación por GPU, instala el kit de
herramientas del contenedor correspondiente en el host (NVIDIA Container Toolkit para NVENC; para
Intel/AMD usa VA-API o Quick Sync) y da al contenedor acceso a la GPU, por ejemplo:

```yaml
    gpus: all
```

También necesitas el controlador correspondiente dentro del contenedor; consulta la
[documentación de NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/).
Si no hay ningún codificador de GPU utilizable, el motor recurre a la CPU.

## Actualización

```bash
git pull
docker compose up -d --build
```

Tus datos permanecen en los volúmenes.
