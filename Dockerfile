# StreamRecorder en un servidor: motor + panel web, sin la app de escritorio.
FROM python:3.12-slim

# ffmpeg del sistema: el motor lo usa para grabar y unir los vídeos.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg tini fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .

# Todo lo que escribe vive en los volúmenes: /data (config, estado y temporales) y
# /recordings (vídeos finales).
ENV PYTHONUNBUFFERED=1 \
    HOME=/data \
    XDG_CACHE_HOME=/data/cache \
    XDG_VIDEOS_DIR=/recordings

RUN mkdir -p /data /recordings
VOLUME ["/data", "/recordings"]
EXPOSE 8085

# tini reenvía SIGTERM al motor, que cierra las grabaciones y la cola de render antes de salir.
ENTRYPOINT ["tini", "--"]
CMD ["python", "/app/engine.py", "--data-dir", "/data", "--host", "0.0.0.0", "--port", "8085"]
