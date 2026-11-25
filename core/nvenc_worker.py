import asyncio
import json
from pathlib import Path
import shutil
import subprocess
import uuid

from core.fmp4_fix import merge_fragments
from core.postprocess import SESSION_RE

# Códecs NVENC disponibles: clave de ajuste -> (encoder de ffmpeg, argumentos extra)
CODECS = {
    "h264": ("h264_nvenc", []),
    "hevc": ("hevc_nvenc", ["-tag:v", "hvc1"]),  # hvc1: compatible con reproductores de Windows/Apple
    "av1": ("av1_nvenc", []),
}


def model_folder_name(formatted_name: str) -> str:
    m = SESSION_RE.match(formatted_name)
    return m.group("user") if m else "otros"


def output_candidates(output_dir: Path, formatted_name: str) -> list[Path]:
    """Dónde puede estar el vídeo final de una sesión (carpeta del modelo o raíz)."""
    return [
        output_dir / model_folder_name(formatted_name) / f"{formatted_name}.mp4",
        output_dir / f"{formatted_name}.mp4",
    ]


class NvencWorker:
    def __init__(self, config: dict):
        self._procs: set = set()  # procesos ffmpeg en marcha (para cortarlos al cerrar la app)
        self.apply_settings(config)
        # El número de renders a la vez lo controlan los puestos de main.nvenc_consumer
        self.semaphore = asyncio.Semaphore(8)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        self._remove_stale_intermediates()

    def apply_settings(self, config: dict) -> None:
        """Relee ajustes (se llama antes de cada render para aplicar cambios del panel)."""
        st = config["settings"]
        self.ffmpeg_path = config["paths"]["ffmpeg_path"]
        self.output_dir = Path(config["paths"]["output_dir"])
        self.temp_dir = Path(config["paths"]["temp_dir"])
        self.preset = st.get("nvenc_preset", "p4")
        self.cq = str(st.get("nvenc_cq", 23))
        self.audio_bitrate = str(st.get("audio_bitrate", "128k"))
        codec = str(st.get("video_codec", "h264")).lower()
        self.codec = codec if codec in CODECS else "h264"
        self.folder_per_model = bool(st.get("folder_per_model", True))

    def output_path_for(self, formatted_name: str) -> Path:
        for cand in output_candidates(self.output_dir, formatted_name):
            if cand.exists() and cand.stat().st_size > 0:
                return cand
        if self.folder_per_model:
            return output_candidates(self.output_dir, formatted_name)[0]
        return self.output_dir / f"{formatted_name}.mp4"

    def _remove_stale_intermediates(self) -> None:
        """Al arrancar no hay ningún render en curso: borra intermedios de renders interrumpidos."""
        for pattern in ("vid_*.mp4", "aud_*.mp4", "out_*.mp4"):
            for f in self.temp_dir.glob(pattern):
                try:
                    f.unlink()
                    print(f"[i] Borrado intermedio de un render interrumpido: {f.name}")
                except OSError:
                    pass
        for pattern in ("*.merging.tmp.mp4", "*/*.merging.tmp.mp4"):
            for f in self.output_dir.glob(pattern):
                f.unlink(missing_ok=True)

    def _cleanup_session(self, session_dir: Path, formatted_name: str) -> None:
        """Borra la carpeta temporal de la sesión y su miniatura una vez existe el vídeo final."""
        shutil.rmtree(session_dir, ignore_errors=True)
        (session_dir.parent / ".thumbs" / f"{formatted_name}.jpg").unlink(missing_ok=True)

    def kill_all(self) -> None:
        """Corta los ffmpeg en marcha (cierre rápido). La sesión queda en temporales y se rehace al abrir."""
        for proc in list(self._procs):
            try:
                proc.kill()
            except ProcessLookupError:
                pass

    def _binary_merge(self, files: list[Path], target_file: Path) -> float | None:
        """Une los fragmentos. En fMP4 corrige los reinicios de tiempo de la emisión (si la
        plataforma reinicia el directo, el tiempo vuelve a 0 y ffmpeg se atascaba).
        Devuelve la duración en segundos si se puede saber por los fragmentos."""
        if any(f.suffix.lower() in (".mp4", ".m4s") for f in files):
            fixer = merge_fragments(files, target_file)
            if fixer.jumps:
                print(f"[i] {target_file.name}: corregidos {fixer.jumps} reinicio(s) de tiempo de la emisión")
            return fixer.duration()
        with open(target_file, "wb") as outfile:
            for f in files:
                with open(f, "rb") as infile:
                    shutil.copyfileobj(infile, outfile)
        return None

    def _ffprobe_path(self) -> str:
        ff = Path(self.ffmpeg_path)
        cand = ff.with_name(ff.name.replace("ffmpeg", "ffprobe"))
        return str(cand) if cand.exists() else "ffprobe"

    def _real_duration(self, media: Path) -> float | None:
        """Duración real del vídeo unido. En fMP4 de directo los tiempos no empiezan en 0,
        así que es duración - inicio (comprobado: coincide con lo que procesa ffmpeg)."""
        try:
            res = subprocess.run(
                [self._ffprobe_path(), "-v", "error", "-show_entries", "format=start_time,duration",
                 "-of", "json", str(media)],
                capture_output=True, text=True, timeout=60,
            )
            fmt = json.loads(res.stdout or "{}").get("format", {})
            dur = float(fmt.get("duration") or 0)
            start = float(fmt.get("start_time") or 0)
            real = dur - start if start > 0 else dur
            return real if real > 0 else None
        except Exception:
            return None

    async def process_session(self, session_dir: Path, formatted_name: str, on_progress=None) -> bool:
        """on_progress(dict) recibe: stage, done, total, speed (segundos de vídeo y velocidad x)."""

        def report(**info) -> None:
            if on_progress is not None:
                try:
                    on_progress(info)
                except Exception:
                    pass

        async with self.semaphore:
            out_file = self.output_path_for(formatted_name)
            if out_file.exists() and out_file.stat().st_size > 0:
                print(f"[i] Ya existe en destino, omitiendo y limpiando temporal: {formatted_name}")
                await asyncio.to_thread(self._cleanup_session, session_dir, formatted_name)
                return True

            video_dir = session_dir / "video"
            audio_dir = session_dir / "audio"

            video_chunks = sorted(
                [f for f in video_dir.iterdir()
                 if f.is_file() and f.suffix.lower() in (".ts", ".mp4", ".m4s")]
            ) if video_dir.exists() else []
            audio_chunks = sorted(
                [f for f in audio_dir.iterdir()
                 if f.is_file() and f.suffix.lower() in (".ts", ".mp4", ".m4s")]
            ) if audio_dir.exists() else []

            real_chunks = [f for f in video_chunks if not f.name.startswith("000000_init")]
            if not real_chunks:
                print(f"[!] Sin fragmentos reales de video en: {session_dir.name}")
                return False

            print(f"[>] Renderizando NVENC ({CODECS[self.codec][0]}): {formatted_name}")

            job_id = uuid.uuid4().hex
            merged_video = self.temp_dir / f"vid_{job_id}.mp4"
            merged_audio = self.temp_dir / f"aud_{job_id}.mp4"
            temp_out = self.temp_dir / f"out_{job_id}.mp4"
            has_separate_audio = len(audio_chunks) > 0

            try:
                report(stage="Uniendo fragmentos", done=None, total=None, speed=None)
                frag_total = await asyncio.to_thread(self._binary_merge, video_chunks, merged_video)
                if has_separate_audio:
                    await asyncio.to_thread(self._binary_merge, audio_chunks, merged_audio)
                total = frag_total or await asyncio.to_thread(self._real_duration, merged_video)
                report(stage="Renderizando", done=0.0, total=total, speed=None)

                cmd = [self.ffmpeg_path, "-y", "-nostats", "-progress", "pipe:1", "-i", str(merged_video)]
                if has_separate_audio:
                    cmd.extend(["-i", str(merged_audio)])

                cmd.extend(["-map", "0:v:0"])
                if has_separate_audio:
                    cmd.extend(["-map", "1:a?"])
                else:
                    cmd.extend(["-map", "0:a?"])

                cmd.extend([
                    "-c:v", CODECS[self.codec][0],
                    *CODECS[self.codec][1],
                    "-preset", self.preset,
                    "-rc", "vbr",
                    "-cq", self.cq,
                    # aresample=async: el audio sigue a sus marcas de tiempo (rellena con silencio los
                    # trozos perdidos y no se atasca con paquetes de duración corrupta)
                    "-af", "aresample=async=1",
                    "-c:a", "aac",
                    "-b:a", self.audio_bitrate,
                    "-movflags", "+faststart",
                    str(temp_out),
                ])

                process = await asyncio.create_subprocess_exec(
                    *cmd,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )

                async def read_progress() -> None:
                    # Bloques "clave=valor" de -progress; out_time_us = microsegundos de vídeo hechos
                    done, speed = 0.0, None
                    while True:
                        line = await process.stdout.readline()
                        if not line:
                            break
                        key, _, val = line.decode(errors="ignore").strip().partition("=")
                        if key in ("out_time_us", "out_time_ms") and val.isdigit():
                            done = int(val) / 1_000_000
                        elif key == "speed" and val.endswith("x"):
                            try:
                                speed = float(val[:-1])
                            except ValueError:
                                pass
                        elif key == "progress":
                            report(stage="Renderizando", done=done, total=total, speed=speed)

                self._procs.add(process)
                progress_task = asyncio.create_task(read_progress())
                try:
                    stderr = await process.stderr.read()
                    await process.wait()
                    await progress_task
                finally:
                    self._procs.discard(process)

                if process.returncode == 0 and temp_out.exists() and temp_out.stat().st_size > 0:
                    out_file.parent.mkdir(parents=True, exist_ok=True)
                    # Mover a otra unidad copia el archivo entero: fuera del bucle de eventos
                    await asyncio.to_thread(shutil.move, str(temp_out), str(out_file))
                    print(f"[✓] Completado con éxito: {out_file.name}")
                    await asyncio.to_thread(self._cleanup_session, session_dir, formatted_name)
                    return True

                print(f"[X] Error FFmpeg en {formatted_name}: {stderr.decode(errors='ignore')[-300:]}")
                return False
            finally:
                merged_video.unlink(missing_ok=True)
                merged_audio.unlink(missing_ok=True)
                temp_out.unlink(missing_ok=True)
