import asyncio
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time
import uuid

from core import encoders, filenames, hwaccel, i18n
from core.encoders import CODECS
from core.fmp4_fix import TimelineFixer, fixed_bytes, has_video, merge_fragments, scan_fragments
from core.postprocess import SESSION_RE, format_session_time, parse_session_name


def model_folder_name(formatted_name: str) -> str:
    m = SESSION_RE.match(formatted_name)
    return m.group("user") if m else "otros"


def output_candidates(output_dir: Path, formatted_name: str) -> list[Path]:
    """Dónde puede estar el vídeo final de una sesión (carpeta del modelo o raíz)."""
    return [
        output_dir / model_folder_name(formatted_name) / f"{formatted_name}.mp4",
        output_dir / f"{formatted_name}.mp4",
    ]


_MEDIA_CHUNK_SUFFIXES = (".ts", ".mp4", ".m4s")

RENDER_ATTEMPTS_FILE = ".render_attempts"
MAX_RENDER_ATTEMPTS = 3
PARTS_ATTEMPTS_FILE = ".parts_attempts"
MAX_PARTS_ATTEMPTS = 3


def read_render_attempts(session_dir: Path) -> int:
    """Intentos de render fallidos del camino normal para una sesión temporal."""
    try:
        return max(0, int(
            (Path(session_dir) / RENDER_ATTEMPTS_FILE).read_text(encoding="utf-8").strip() or 0
        ))
    except (OSError, ValueError):
        return 0


def read_parts_attempts(session_dir: Path) -> int:
    """Intentos de render de una sesión partida (`video/parts.json`)."""
    try:
        return max(0, int(
            (Path(session_dir) / "video" / PARTS_ATTEMPTS_FILE)
            .read_text(encoding="utf-8").strip() or 0
        ))
    except (OSError, ValueError):
        return 0


def record_failed_parts_attempt(session_dir: Path) -> int:
    """Incrementa el contador de intentos de una sesión partida."""
    session_dir = Path(session_dir)
    attempts = read_parts_attempts(session_dir) + 1
    try:
        (session_dir / "video" / PARTS_ATTEMPTS_FILE).write_text(str(attempts), encoding="utf-8")
    except OSError:
        pass
    return attempts


def record_failed_render_attempt(session_dir: Path) -> int:
    """Incrementa el contador tras un render fallido.

    Las sesiones con un `video/parts.json` válido cuentan en `_process_parts`
    (`.parts_attempts`); un manifiesto inservible cae al camino normal y cuenta aquí
    contra ese mismo tope para no reencolarse en bucle.
    """
    session_dir = Path(session_dir)
    video_dir = session_dir / "video"
    if (video_dir / "parts.json").exists():
        if NvencWorker._load_parts(video_dir) is not None:
            return 0
        return record_failed_parts_attempt(session_dir)
    attempts = read_render_attempts(session_dir) + 1
    try:
        (session_dir / RENDER_ATTEMPTS_FILE).write_text(str(attempts), encoding="utf-8")
    except OSError:
        pass
    return attempts


def _list_media_chunks(seg_dir: Path) -> list[Path]:
    """Lista ordenada de fragmentos de una carpeta (se ejecuta en un hilo: puede haber miles)."""
    try:
        if not seg_dir.exists():
            return []
        return sorted(
            f for f in seg_dir.iterdir()
            if f.is_file() and f.suffix.lower() in _MEDIA_CHUNK_SUFFIXES
        )
    except OSError:
        return []


def _numbered_video_chunks(video_dir: Path) -> list[tuple[int, Path]]:
    """Fragmentos numerados de una sesión partida (sin el init), ordenados por número."""
    try:
        numbered: list[tuple[int, Path]] = []
        for f in video_dir.iterdir():
            if not f.is_file() or f.suffix.lower() not in _MEDIA_CHUNK_SUFFIXES:
                continue
            if "_init." in f.name:
                continue
            try:
                numbered.append((int(f.stem), f))
            except ValueError:
                continue
        numbered.sort(key=lambda item: item[0])
        return numbered
    except OSError:
        return []


class NvencWorker:
    def __init__(self, config: dict):
        self._procs: set = set()  # procesos ffmpeg en marcha (para cortarlos al cerrar la app)
        # Vídeos extra de una sesión partida por cambio de resolución: {sesión: [(ruta, nombre)]}
        self.extra_outputs: dict[str, list[tuple[Path, str]]] = {}
        # Escrituras en la carpeta de destino de una en una (si es un disco mecánico, dos a la vez
        # lo hacen ir mucho más lento). Unir los trozos en temporales sí va en paralelo.
        self._dest_lock: asyncio.Lock | None = None
        self._alloc_lock = threading.RLock()
        self._allocated_paths: dict[str, Path] = {}
        self._allocation_key: tuple | None = None
        self._render_settings: dict = {}
        self.apply_settings(config)
        # El número de renders a la vez lo controlan los puestos de main.nvenc_consumer
        self.semaphore = asyncio.Semaphore(8)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        self._remove_stale_intermediates()

    def apply_settings(self, config: dict, overrides: dict | None = None) -> None:
        """Relee ajustes (se llama antes de cada render para aplicar cambios del panel).

        `overrides` son los ajustes propios de una modelo (models.db) y pisan a los globales.
        """
        st = config["settings"]
        ov = overrides if isinstance(overrides, dict) else {}

        def get(key: str, default):
            return ov[key] if key in ov else st.get(key, default)

        self.ffmpeg_path = config["paths"]["ffmpeg_path"]
        self.output_dir = Path(config["paths"]["output_dir"])
        self.temp_dir = Path(config["paths"]["temp_dir"])
        template = str(get("filename_template", filenames.DEFAULT_FILENAME_TEMPLATE) or "").strip()
        self.filename_template = template or filenames.DEFAULT_FILENAME_TEMPLATE
        self.folder_per_model = bool(get("folder_per_model", True))
        with self._alloc_lock:
            alloc_key = (str(self.output_dir), self.filename_template, self.folder_per_model)
            if self._allocation_key != alloc_key:
                self._allocated_paths.clear()
                self._allocation_key = alloc_key
            self._render_settings = {
                "timezone_offset_hours": st.get("timezone_offset_hours", 1),
                "timezone_label": st.get("timezone_label", "+01_00"),
            }
        self.preset = st.get("nvenc_preset", "p4")
        self.cq = str(st.get("nvenc_cq", 23))
        self.audio_bitrate = str(st.get("audio_bitrate", "128k"))
        codec = str(get("video_codec", "h264")).lower()
        self.codec = codec if codec in CODECS else "h264"
        self.watermark_text = str(get("watermark_text", "") or "").strip()
        # "copy": une los trozos sin recodificar (rápido, sin pérdida). "nvenc": recodifica con la GPU o CPU
        mode = str(get("render_mode", "copy")).lower()
        self.render_mode = mode if mode in ("copy", "nvenc") else "copy"
        # Decodificación por GPU al recodificar (auto = la mejor que ofrezca el ffmpeg)
        self.hwaccel = str(st.get("hwaccel", "auto") or "auto").lower()

    def output_path_for(self, formatted_name: str) -> Path:
        """Ruta final de una sesión según la plantilla; nunca pisa otro vídeo distinto."""
        with self._alloc_lock:
            cached = self._allocated_paths.get(formatted_name)
            if cached is not None:
                return cached
            existing = filenames.find_session_output(self.output_dir, formatted_name)
            if existing is not None:
                self._allocated_paths[formatted_name] = existing
                return existing
            fname = filenames.format_filename_for_session(
                self.filename_template, formatted_name, self._render_settings,
            )
            if not fname:
                fname = f"{formatted_name}.mp4"
            folder = (self.output_dir / model_folder_name(formatted_name)
                      if self.folder_per_model else self.output_dir)
            base = folder / fname
            candidate = base
            n = 1
            while True:
                if not self._path_allocated(candidate, formatted_name):
                    entry = filenames.lookup_output(self.output_dir, candidate)
                    if not candidate.exists():
                        break
                    if entry and entry.get("session") == formatted_name:
                        break
                    if not entry and candidate.name == f"{formatted_name}.mp4":
                        # Nombre clásico ya renderizado por una versión anterior
                        break
                n += 1
                candidate = base.with_name(f"{base.stem}-{n}{base.suffix}")
            self._allocated_paths[formatted_name] = candidate
            return candidate

    def _path_allocated(self, path: Path, owner: str) -> bool:
        key = os.path.normcase(str(path))
        return any(other != owner and os.path.normcase(str(p)) == key
                   for other, p in self._allocated_paths.items())

    def _register_output(self, file: Path, formatted_name: str) -> None:
        """Apunta en el índice quién es el vídeo aunque el nombre sea personalizado."""
        try:
            filenames.register_output_for_session(
                self.output_dir, file, formatted_name, self._render_settings,
            )
        except OSError as exc:
            print(i18n.tr("[!] No se pudo guardar el índice de {name}: {exc}",
                          name=file.name, exc=exc))

    def _remove_stale_intermediates(self) -> None:
        """Al arrancar no hay ningún render en curso: borra intermedios de renders interrumpidos."""
        for pattern in ("vid_*.mp4", "aud_*.mp4", "out_*.mp4"):
            for f in self.temp_dir.glob(pattern):
                try:
                    f.unlink()
                    print(i18n.tr("[i] Borrado intermedio de un render interrumpido: {name}",
                                  name=f.name))
                except OSError:
                    pass
        for pattern in ("*.merging.tmp.mp4", "*/*.merging.tmp.mp4", ".*.rendering.tmp.mp4", "*/.*.rendering.tmp.mp4",
                        ".*.concat.txt", "*/.*.concat.txt"):
            for f in self.output_dir.glob(pattern):
                try:
                    f.unlink(missing_ok=True)
                except OSError as exc:  # p. ej. aún lo está usando otro proceso
                    print(i18n.tr("[!] No se pudo borrar {name}: {exc}", name=f.name, exc=exc))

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

    @staticmethod
    def _report_timeline(label: str, jumps: int, gaps: list[dict], track: str = "") -> None:
        """Registra con modelo/sesión los reinicios corregidos y los huecos de tiempo."""
        suffix = f" ({i18n.tr(track)})" if track else ""
        if jumps:
            print(i18n.tr("[i] {label}{suffix}: corregidos {jumps} reinicio(s) de tiempo de la emisión",
                          label=label, suffix=suffix, jumps=jumps))
        if not gaps:
            return
        closed = [g for g in gaps if g.get("closed")]
        opened = [g for g in gaps if not g.get("closed")]
        for g in opened[:8]:
            print(i18n.tr("[aviso] {label}{suffix}: hueco de tiempo de {secs}s en la pista "
                          "{track} en t={at}s sin cerrar (puede verse una pausa; no se "
                          "toca para no desincronizar el audio y el vídeo)",
                          label=label, suffix=suffix, secs=f"{g['seconds']:.2f}",
                          track=g['track'], at=f"{g['at']:.2f}"))
        if len(opened) > 8:
            print(i18n.tr("[aviso] {label}{suffix}: y {n} hueco(s) de tiempo más sin cerrar",
                          label=label, suffix=suffix, n=len(opened) - 8))
        if closed:
            tracks = ", ".join(str(t) for t in sorted({int(g["track"]) for g in closed}))
            detail = ", ".join(f"t={g['at']:.1f}s (~{g['seconds']:.1f}s)" for g in closed[:4])
            more = "" if len(closed) <= 4 else i18n.tr(" y {n} más", n=len(closed) - 4)
            print(i18n.tr("[aviso] {label}{suffix}: cerrado(s) {n} hueco(s) de tiempo en "
                          "pista(s) {tracks} ({detail}{more}) para evitar que el vídeo se congele",
                          label=label, suffix=suffix, n=len(closed), tracks=tracks,
                          detail=detail, more=more))

    def _binary_merge(self, files: list[Path], target_file: Path, close_gaps: bool = True,
                      label: str = "", track: str = "") -> float | None:
        """Une los fragmentos. En fMP4 corrige los reinicios de tiempo de la emisión (si la
        plataforma reinicia el directo, el tiempo vuelve a 0 y ffmpeg se atascaba) y detecta
        huecos por fragmentos perdidos. Devuelve la duración en segundos si se puede saber."""
        if any(f.suffix.lower() in (".mp4", ".m4s") for f in files):
            fixer = merge_fragments(files, target_file, close_gaps=close_gaps)
            self._report_timeline(label or target_file.name, fixer.jumps, fixer.gaps, track)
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

    @staticmethod
    def _watermark_font() -> str | None:
        """Primera fuente legible del sistema, para dibujar la marca de agua (drawtext)."""
        if os.name == "nt":
            fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
            cands = [fonts / n for n in ("arialbd.ttf", "segoeuib.ttf", "arial.ttf", "segoeui.ttf")]
        elif sys.platform == "darwin":
            cands = [Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
                     Path("/System/Library/Fonts/Helvetica.ttc")]
        else:
            cands = [Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
                     Path("/usr/share/fonts/TTF/DejaVuSans-Bold.ttf"),
                     Path("/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf"),
                     Path("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf")]
        for cand in cands:
            try:
                if cand.is_file():
                    return str(cand)
            except OSError:
                pass
        return None

    @staticmethod
    def _filter_path(path: Path) -> str:
        """Ruta dentro de un valor de filtro ffmpeg: barras normales y ':' escapado."""
        return str(path).replace("\\", "/").replace(":", "\\:")

    def _drawtext_filter(self, text_file: Path, width: int, height: int) -> str:
        """Filtro drawtext discreto (esquina inferior derecha) con el texto de la marca de agua."""
        size = max(16, int(height / 30))
        margin = max(12, int(height / 60))
        parts = [
            f"drawtext=textfile='{self._filter_path(text_file)}'",
            "expansion=none",
            "fontcolor=white@0.62",
            f"fontsize={size}",
            f"x=w-tw-{margin}",
            f"y=h-th-{margin}",
            "shadowcolor=black@0.65",
            "shadowx=2",
            "shadowy=2",
        ]
        font = self._watermark_font()
        if font:
            parts.append(f"fontfile='{self._filter_path(Path(font))}'")
        return ":".join(parts)

    def _video_size(self, media: Path, key: str | None = None) -> tuple[int, int] | None:
        """Ancho y alto del primer flujo de vídeo (para el tamaño de la marca de agua)."""
        try:
            res = subprocess.run(
                [self._ffprobe_path(), "-v", "error", *(["-decryption_key", key] if key else []),
                 "-select_streams", "v:0", "-show_entries", "stream=width,height",
                 "-of", "json", str(media)],
                capture_output=True, text=True, timeout=60,
            )
            streams = json.loads(res.stdout or "{}").get("streams", [])
            if streams:
                return int(streams[0]["width"]), int(streams[0]["height"])
        except Exception:
            pass
        return None

    async def _encode_render(self, merged_video: Path, key: str | None, merged_audio: Path | None,
                             has_audio: bool, encoder: str, encoder_extra: list[str],
                             vf: str | None, temp_out: Path, on_progress) -> tuple[bool, str]:
        """Recodifica el vídeo unido (GPU o CPU, con marca de agua opcional) en temp_out."""
        # La decodificación va a la GPU: recodificar es lo único que gasta procesador de verdad
        # (un minuto de 1080p pasa de ~63 s de CPU a ~0,4 s con GPU). Si la GPU falla con un
        # archivo raro, se reintenta con el procesador.
        video_start = None
        if has_audio and merged_audio is not None:
            video_start = await asyncio.to_thread(
                self._stream_start_time, merged_video, "v:0", key)
            audio_start = await asyncio.to_thread(
                self._stream_start_time, merged_audio, "a:0")
            video_delay, audio_delay = self._sync_delays(video_start, audio_start)
        else:
            video_delay, audio_delay = 0.0, 0.0

        async def run(hw_args: list[str], variant_args: list[str]) -> tuple[bool, str]:
            pre_args = encoders.input_args(encoder, hw_args)
            filter_now = encoders.video_filter(encoder, vf, hw_args=hw_args)
            cmd = [self.ffmpeg_path, "-y", "-nostats", "-progress", "pipe:1",
                   *pre_args,
                   *(["-decryption_key", key] if key else []),
                   *self._delay_args(video_delay), "-i", str(merged_video)]
            if has_audio:
                cmd.extend([*self._delay_args(audio_delay), "-i", str(merged_audio)])
            cmd.extend(["-map", "0:v:0"])
            cmd.extend(["-map", "1:a?"] if has_audio else ["-map", "0:a?"])
            cmd.extend(["-c:v", encoder, *variant_args, *encoder_extra])
            if filter_now:
                cmd.extend(["-vf", filter_now])
            cmd.extend([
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
                    k, _, val = line.decode(errors="ignore").strip().partition("=")
                    if k in ("out_time_us", "out_time_ms") and val.isdigit():
                        done = int(val) / 1_000_000
                    elif k == "speed" and val.endswith("x"):
                        try:
                            speed = float(val[:-1])
                        except ValueError:
                            pass
                    elif k == "progress":
                        on_progress(done, speed)

            self._procs.add(process)
            progress_task = asyncio.create_task(read_progress())
            try:
                stderr = await process.stderr.read()
                await process.wait()
                await progress_task
            finally:
                self._procs.discard(process)
            ok = process.returncode == 0 and temp_out.exists() and temp_out.stat().st_size > 0
            return ok, stderr.decode(errors="ignore")

        last_err = ""
        for variant in encoders.encode_arg_variants(encoder, self.preset, self.cq):
            hw = hwaccel.decode_args(self.ffmpeg_path, getattr(self, "hwaccel", "auto"),
                                     encoder=encoder, has_filters=bool(vf))
            ok, err = await run(hw, variant)
            if not ok and hw:
                print(i18n.tr("[i] La GPU no pudo decodificar este vídeo ({err}); "
                              "se recodifica con el procesador",
                              err=err.strip()[:140]))
                hwaccel.disable(self.ffmpeg_path)
                ok, err = await run([], variant)
            if ok:
                return True, err
            last_err = err
        return False, last_err

    def _has_audio_stream(self, media: Path) -> bool:
        """True si ffprobe encuentra al menos una pista de audio en el archivo."""
        try:
            res = subprocess.run(
                [self._ffprobe_path(), "-v", "error", "-select_streams", "a",
                 "-show_entries", "stream=index", "-of", "csv=p=0", str(media)],
                capture_output=True, text=True, timeout=60,
            )
            return bool((res.stdout or "").strip())
        except Exception:
            return False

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

    def _stream_start_time(self, media: Path, selector: str, key: str | None = None) -> float | None:
        """Primer PTS (en segundos, reloj de la fuente) de la pista indicada."""
        try:
            res = subprocess.run(
                [self._ffprobe_path(), "-v", "error", *(["-decryption_key", key] if key else []),
                 "-select_streams", selector, "-show_entries", "stream=start_time:format=start_time",
                 "-of", "json", str(media)],
                capture_output=True, text=True, timeout=60,
            )
            doc = json.loads(res.stdout or "{}")
            candidates = [s.get("start_time") for s in doc.get("streams", [])]
            candidates.append(doc.get("format", {}).get("start_time"))
            for raw in candidates:
                try:
                    value = float(raw)
                except (TypeError, ValueError):
                    continue
                if math.isfinite(value):
                    return value
        except Exception:
            pass
        return None

    @staticmethod
    def _sync_delays(video_start: float | None, audio_start: float | None) -> tuple[float, float]:
        """Retrasos (vídeo, audio) para conservar la diferencia de inicio entre pistas.

        ffmpeg normaliza cada entrada a 0 por separado si no se le indica lo contrario, y en
        directos HLS el audio y el vídeo suelen empezar con ~0,25 s de diferencia. Se retrasa
        la pista que empieza más tarde para que el resultado mantenga ese desfase."""
        if video_start is None or audio_start is None:
            return 0.0, 0.0
        delta = audio_start - video_start
        if delta > 0.001:
            return 0.0, delta
        if delta < -0.001:
            return -delta, 0.0
        return 0.0, 0.0

    @staticmethod
    def _delay_args(delay: float) -> list[str]:
        return ["-itsoffset", f"{delay:.6f}"] if delay > 0 else []

    @staticmethod
    def _decryption_key(video_dir: Path) -> str | None:
        """Clave hex guardada junto a los fragmentos (SAMPLE-AES/ClearKey), si la hay."""
        key_file = video_dir / "000000_key.bin"
        if not key_file.exists():
            return None
        try:
            key = key_file.read_text().strip()
        except OSError:
            return None
        return key if len(key) == 32 and all(c in "0123456789abcdefABCDEF" for c in key) else None

    def _resolution_runs(self, media: Path, key: str | None = None) -> list[tuple[float, float | None, int, int]] | None:
        """Tramos de resolución constante del vídeo unido: [(inicio, fin, ancho, alto)] en segundos
        desde el principio. Solo decodifica los fotogramas clave (rápido). None si no se pudo medir."""
        try:
            res = subprocess.run(
                [self._ffprobe_path(), "-v", "error", *(["-decryption_key", key] if key else []),
                 "-select_streams", "v:0", "-skip_frame", "nokey",
                 "-show_entries", "frame=pts_time,width,height", "-of", "json", str(media)],
                capture_output=True, text=True, timeout=900,
            )
            frames = json.loads(res.stdout or "{}").get("frames", [])
        except Exception:
            return None
        points = []
        for fr in frames:
            try:
                points.append((float(fr["pts_time"]), int(fr["width"]), int(fr["height"])))
            except (KeyError, TypeError, ValueError):
                continue
        if not points:
            return None
        base = points[0][0]
        runs: list[list] = []
        for t, w, h in points:
            if not runs or (w, h) != (runs[-1][2], runs[-1][3]):
                if runs:
                    runs[-1][1] = t - base
                runs.append([t - base, None, w, h])
        return [tuple(r) for r in runs]

    @staticmethod
    def _shifted_name(formatted_name: str, offset: float) -> str:
        """Nombre de sesión con la hora de inicio desplazada `offset` segundos (para los tramos partidos)."""
        m = SESSION_RE.match(formatted_name)
        parsed = parse_session_name(formatted_name)
        if not m or not parsed:
            return f"{formatted_name}-parte"
        ts = format_session_time(parsed[1] + offset, formatted_name)
        return f"{m.group('user')}-{m.group('plat')}-{ts}{formatted_name[m.end():]}"

    async def _run_ffmpeg(self, cmd: list[str], feed=None, on_time=None) -> tuple[int, str]:
        """Ejecuta ffmpeg. `feed(stdin)` (opcional) le manda los datos de entrada por la tubería.
        `on_time(segundos)` (opcional) recibe el vídeo ya procesado; hace falta que el comando
        lleve `-progress pipe:1`."""
        process = await asyncio.create_subprocess_exec(
            *cmd,
            stdin=asyncio.subprocess.PIPE if feed else asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE if on_time else asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
        )
        self._procs.add(process)
        try:
            err_task = asyncio.create_task(process.stderr.read())

            async def read_time() -> None:
                # Bloques "clave=valor" de -progress; out_time_* van en microsegundos
                while True:
                    line = await process.stdout.readline()
                    if not line:
                        break
                    key, _, val = line.decode(errors="ignore").strip().partition("=")
                    if key in ("out_time_us", "out_time_ms") and val.isdigit():
                        try:
                            on_time(int(val) / 1_000_000)
                        except Exception:
                            pass

            time_task = asyncio.create_task(read_time()) if on_time else None
            fed_ok = True
            if feed is not None:
                try:
                    await feed(process.stdin)
                except (BrokenPipeError, ConnectionResetError, OSError) as exc:
                    fed_ok = False
                    print(i18n.tr("[!] ffmpeg dejó de leer la entrada: {exc}", exc=exc))
                finally:
                    try:
                        process.stdin.close()
                        await process.stdin.wait_closed()
                    except (BrokenPipeError, ConnectionResetError, OSError):
                        pass
            err = await err_task
            await process.wait()
            if time_task is not None:
                await time_task
        finally:
            self._procs.discard(process)
        code = process.returncode if fed_ok else (process.returncode or 1)
        return code, err.decode(errors="ignore")

    @staticmethod
    def _make_feed(chunks: list[Path], close_gaps: bool = True):
        """Manda los trozos (con los tiempos corregidos) a ffmpeg, uno a uno, sin archivo intermedio."""
        async def feed(stdin) -> None:
            fixer = TimelineFixer(close_gaps=close_gaps)
            for f in chunks:
                data = await asyncio.to_thread(fixed_bytes, f, fixer)
                stdin.write(data)
                await stdin.drain()
        return feed

    async def _copy_render(self, video_input: str, merged_audio: Path | None, formatted_name: str,
                           out_file: Path, job_id: str, runs, feed=None, key: str | None = None,
                           work_dir: Path | None = None, on_time=None,
                           video_start: float | None = None) -> bool:
        """Une sin recodificar. Si la resolución cambia a mitad, crea un vídeo por cada tramo.
        `video_input` es un archivo o "pipe:0" (entonces `feed` le manda los trozos).
        `work_dir` es donde se escriben los temporales (disco de la sesión); al destino solo
        se mueven al final, de uno en uno. `on_time(segundos)` recibe el progreso real."""
        if merged_audio:
            if video_input != "pipe:0":
                video_start = await asyncio.to_thread(
                    self._stream_start_time, Path(video_input), "v:0", key)
            audio_start = await asyncio.to_thread(
                self._stream_start_time, merged_audio, "a:0")
            video_delay, audio_delay = self._sync_delays(video_start, audio_start)
        else:
            video_delay, audio_delay = 0.0, 0.0
        inputs = [
            *(["-decryption_key", key] if key else []),
            *self._delay_args(video_delay), "-i", video_input,
            *([*self._delay_args(audio_delay), "-i", str(merged_audio)] if merged_audio else []),
        ]
        maps = ["-map", "0:v:0", "-map", "1:a?" if merged_audio else "0:a?"]

        # [(archivo temporal, destino, nombre)]
        parts: list[tuple[Path, Path, str]] = []
        dest_dir = out_file.parent
        tmp_dir = work_dir or dest_dir
        try:
            await asyncio.to_thread(tmp_dir.mkdir, parents=True, exist_ok=True)
            await asyncio.to_thread(dest_dir.mkdir, parents=True, exist_ok=True)
            if not runs or len(runs) == 1:
                tmp = tmp_dir / f".cp_{job_id}_000.rendering.tmp.mp4"
                parts.append((tmp, out_file, formatted_name))
                cmd = [self.ffmpeg_path, "-y", "-v", "error", "-nostats", "-progress", "pipe:1",
                       *inputs, *maps, "-c", "copy", "-avoid_negative_ts", "make_zero",
                       "-f", "mp4", str(tmp)]
            else:
                sizes = ", ".join(f"{w}x{h}" for _, _, w, h in runs)
                print(i18n.tr("[i] {name}: cambia de resolución ({sizes}); se guarda en {n} vídeos",
                              name=formatted_name, sizes=sizes, n=len(runs)))
                for i, (start_s, _e, _w, _h) in enumerate(runs):
                    name = formatted_name if i == 0 else self._shifted_name(formatted_name, start_s)
                    parts.append((tmp_dir / f".cp_{job_id}_{i:03d}.rendering.tmp.mp4", await asyncio.to_thread(self.output_path_for, name), name))
                # El muxer de segmentos corta en el primer fotograma clave a partir de cada tiempo
                # (el cambio de resolución siempre empieza en uno): se adelanta 0,5 s por margen
                cuts = ",".join(f"{max(0.0, st - 0.5):.3f}" for st, _e, _w, _h in runs[1:])
                cmd = [self.ffmpeg_path, "-y", "-v", "error", "-nostats", "-progress", "pipe:1",
                       *inputs, *maps, "-c", "copy",
                       "-f", "segment", "-segment_times", cuts, "-reset_timestamps", "1",
                       "-segment_format", "mp4",
                       str(tmp_dir / f".cp_{job_id}_%03d.rendering.tmp.mp4")]
            code, err = await self._run_ffmpeg(cmd, feed, on_time=on_time)
            made = await asyncio.to_thread(lambda: [t for t, _f, _n in parts if t.exists() and t.stat().st_size > 0])
            if code != 0 or len(made) != len(parts):
                print(i18n.tr("[!] ffmpeg (copia) falló o no cortó donde debía: {err}",
                              err=err.strip()[-300:]))
                return False
            extras = []
            for i, (tmp, final, name) in enumerate(parts):
                await asyncio.to_thread(final.parent.mkdir, parents=True, exist_ok=True)
                if self._dest_lock is None:
                    self._dest_lock = asyncio.Lock()
                async with self._dest_lock:
                    await asyncio.to_thread(shutil.move, str(tmp), str(final))
                await asyncio.to_thread(self._register_output, final, name)
                print(i18n.tr("[✓] Completado con éxito (sin recodificar): {name}", name=final.name))
                if i:
                    extras.append((final, name))
            if extras:
                self.extra_outputs[formatted_name] = extras
            return True
        finally:
            for f in tmp_dir.glob(f".cp_{job_id}_*.rendering.tmp.mp4"):
                f.unlink(missing_ok=True)

    @staticmethod
    def _load_parts(video_dir: Path) -> list[dict] | None:
        """Tramos de una emisión que cambió de formato a mitad (manifiesto `parts.json`).

        Devuelve una lista ordenada por el primer fragmento de cada tramo, o None si la
        sesión es normal (un solo inicio). Cada tramo tiene su propio `init` y, si cambió
        la clave, su propio `key`.
        """
        manifest = video_dir / "parts.json"
        if not manifest.exists():
            return None
        try:
            doc = json.loads(manifest.read_text(encoding="utf-8"))
            raw = doc.get("parts") or []
        except (OSError, ValueError, AttributeError):
            return None
        parts: list[dict] = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            try:
                first = int(item.get("first") or 0)
            except (TypeError, ValueError):
                continue
            init = video_dir / str(item.get("init") or "000000_init.mp4")
            try:
                if first < 1 or not init.is_file() or init.stat().st_size <= 0:
                    continue
            except OSError:
                continue
            key_name = item.get("key")
            key_path = video_dir / str(key_name) if key_name else None
            try:
                started = float(item.get("started") or 0.0)
            except (TypeError, ValueError):
                started = 0.0
            parts.append({"init": init, "key_path": key_path, "started": started, "first": first})
        if len(parts) < 2:
            return None
        parts.sort(key=lambda p: p["first"])
        return parts

    async def _process_parts(self, session_dir: Path, formatted_name: str,
                             parts: list[dict], on_progress=None) -> bool:
        """Procesa cada tramo de una sesión partida y deja que el posprocesado los una.

        Los tramos del mismo formato se unen después (postprocess); si cambió la
        resolución, cada uno queda como un vídeo propio, igual que cuando una sesión
        normal cambia de resolución a mitad.
        """
        video_dir = session_dir / "video"
        # Reintentos acotados: una sesión a medias se vuelve a intentar (los tramos ya
        # renderizados se saltan solos), pero no para siempre. Todo intento cuenta,
        # aunque todavía no haya fragmentos numerados.
        attempts_file = video_dir / PARTS_ATTEMPTS_FILE
        try:
            attempts = int((await asyncio.to_thread(
                attempts_file.read_text, encoding="utf-8")).strip() or 0)
        except (OSError, ValueError):
            attempts = 0
        if attempts >= MAX_PARTS_ATTEMPTS:
            print(i18n.tr("[!] {name}: los tramos no se pudieron unir tras varios intentos; se descarta el temporal",
                          name=formatted_name))
            await asyncio.to_thread(self._cleanup_session, session_dir, formatted_name)
            return False
        try:
            await asyncio.to_thread(attempts_file.write_text, str(attempts + 1), encoding="utf-8")
        except OSError:
            pass

        numbered = await asyncio.to_thread(_numbered_video_chunks, video_dir)
        if not numbered:
            return False

        parsed = parse_session_name(formatted_name)
        base = float(parsed[1]) if parsed else 0.0
        if not base:
            base = parts[0]["started"] or time.time()
        work = self.temp_dir / f"partes_{uuid.uuid4().hex}"
        extras: list[tuple[Path, str]] = []
        last_offset = 0.0
        ok = True
        try:
            for i, part in enumerate(parts):
                end = parts[i + 1]["first"] - 1 if i + 1 < len(parts) else None
                selected = [f for num, f in numbered
                            if num >= part["first"] and (end is None or num <= end)]
                if not selected:
                    continue
                try:
                    init_bytes = await asyncio.to_thread(part["init"].read_bytes)
                    if not has_video(init_bytes):
                        # Inicio solo de audio (cámara apagada un rato): no hay pista de vídeo
                        # que unir. Se salta en vez de tumbar toda la sesión.
                        print(i18n.tr("[i] {name}: tramo {i} solo de audio; se salta",
                                      name=formatted_name, i=i))
                        continue
                except OSError:
                    continue
                part_dir = work / f"p{i:03d}"
                part_video = part_dir / "video"
                await asyncio.to_thread(part_video.mkdir, parents=True, exist_ok=True)
                await asyncio.to_thread(shutil.copyfile, part["init"], part_video / "000000_init.mp4")
                key_path = part.get("key_path")
                if key_path and await asyncio.to_thread(key_path.exists):
                    await asyncio.to_thread(shutil.copyfile, key_path, part_video / "000000_key.bin")
                for j, frag in enumerate(selected, 1):
                    dst = part_video / f"{j:06d}.m4s"
                    try:
                        await asyncio.to_thread(os.link, frag, dst)
                    except OSError:
                        await asyncio.to_thread(shutil.copy2, frag, dst)
                offset = max(0.0, (part["started"] or base) - base) if i else 0.0
                # `_shifted_name` redondea a segundos: si dos tramos empiezan en el mismo
                # segundo, el segundo se desplaza uno para no pisar al primero.
                offset = max(offset, last_offset + (1.0 if i else 0.0))
                last_offset = offset
                name = formatted_name if i == 0 else self._shifted_name(formatted_name, offset)
                if not await self._process_session(part_dir, name, on_progress=on_progress):
                    ok = False
                    continue
                if i:
                    out = await asyncio.to_thread(self.output_path_for, name)
                    extras.append((out, name))
            if ok:
                await asyncio.to_thread(self._cleanup_session, session_dir, formatted_name)
            if extras:
                self.extra_outputs.setdefault(formatted_name, []).extend(extras)
            return ok
        finally:
            await asyncio.to_thread(shutil.rmtree, work, ignore_errors=True)

    async def process_session(self, session_dir: Path, formatted_name: str, on_progress=None) -> bool:
        """on_progress(dict) recibe: stage, done, total, speed (segundos de vídeo y velocidad x)."""
        return await self._process_session(session_dir, formatted_name, on_progress)

    async def _process_session(self, session_dir: Path, formatted_name: str, on_progress=None) -> bool:
        """Cuerpo de `process_session`; cada tramo toma el semáforo por su cuenta."""

        def report(**info) -> None:
            if on_progress is not None:
                try:
                    on_progress(info)
                except Exception:
                    pass

        # Emisión que cambió de formato a mitad (AmateurTV/EasyStream): cada inicio
        # nuevo abre un tramo y aquí se procesan por separado. Así no se intenta leer
        # un segundo `moov` dentro del mismo fichero, que ffmpeg no entiende. Se mira
        # antes que "el vídeo ya existe": si solo se terminó el primer tramo, el resto
        # sigue en la carpeta temporal y hay que procesarlo.
        parts = await asyncio.to_thread(self._load_parts, session_dir / "video")
        if parts:
            return await self._process_parts(session_dir, formatted_name, parts, on_progress)

        async with self.semaphore:
            out_file = await asyncio.to_thread(self.output_path_for, formatted_name)
            if await asyncio.to_thread(lambda: out_file.exists() and out_file.stat().st_size > 0):
                print(i18n.tr("[i] Ya existe en destino, omitiendo y limpiando temporal: {name}",
                              name=formatted_name))
                await asyncio.to_thread(self._register_output, out_file, formatted_name)
                await asyncio.to_thread(self._cleanup_session, session_dir, formatted_name)
                return True

            video_dir = session_dir / "video"
            audio_dir = session_dir / "audio"
            video_chunks, audio_chunks = await asyncio.gather(
                asyncio.to_thread(_list_media_chunks, video_dir),
                asyncio.to_thread(_list_media_chunks, audio_dir),
            )

            real_chunks = [f for f in video_chunks if "_init." not in f.name]
            if not real_chunks:
                print(i18n.tr("[!] Sin fragmentos reales de video en: {name}",
                              name=session_dir.name))
                return False

            key = await asyncio.to_thread(self._decryption_key, video_dir)
            if key:
                print(i18n.tr("[i] {name}: emisión cifrada (SAMPLE-AES), se descifra al unir",
                              name=formatted_name))

            copy_mode = self.render_mode == "copy" and not self.watermark_text

            def copy_time(seconds: float) -> None:
                known = total if isinstance(total, (int, float)) and total > 0 else None
                report(stage="Uniendo sin recodificar",
                       done=min(seconds, known) if known else seconds,
                       total=known, speed=None)

            if copy_mode:
                print(i18n.tr("[>] Uniendo sin recodificar: {name}", name=formatted_name))
            else:
                watermark = i18n.tr(" con marca de agua") if self.watermark_text else ""
                print(i18n.tr("[>] Renderizando{watermark} ({codec}): {name}",
                              watermark=watermark, codec=self.codec.upper(), name=formatted_name))

            job_id = uuid.uuid4().hex
            merged_video = self.temp_dir / f"vid_{job_id}.mp4"
            merged_audio = self.temp_dir / f"aud_{job_id}.mp4"
            temp_out = self.temp_dir / f"out_{job_id}.mp4"
            text_file: Path | None = None
            has_separate_audio = len(audio_chunks) > 0

            try:
                audio_arg = merged_audio if has_separate_audio else None
                if has_separate_audio:
                    report(stage="Uniendo fragmentos", done=None, total=None, speed=None)
                    await asyncio.to_thread(self._binary_merge, audio_chunks, merged_audio,
                                            False, formatted_name, "audio")
                    # Un audio incompleto (sin segmento de inicio, cifrado o cortado) hace que ffmpeg
                    # no abra nada y el render falle siempre. Mejor seguir con el audio del vídeo.
                    if not await asyncio.to_thread(self._has_audio_stream, merged_audio):
                        print(i18n.tr("[!] {name}: el audio separado no se pudo leer, se usa el del vídeo",
                                      name=formatted_name))
                        merged_audio.unlink(missing_ok=True)
                        audio_arg = None
                        has_separate_audio = False

                if copy_mode:
                    # Vía rápida: se analizan los trozos sin decodificar y se mandan a ffmpeg por
                    # tubería (sin escribir un archivo intermedio con todo el vídeo)
                    report(stage="Analizando", done=None, total=None, speed=None)
                    join_gaps = not has_separate_audio
                    scan = await asyncio.to_thread(scan_fragments, video_chunks, join_gaps)
                    if scan is not None:
                        total = scan["duration"]
                        self._report_timeline(formatted_name, scan["jumps"], scan.get("gaps", []), "vídeo")
                        report(stage="Uniendo sin recodificar", done=None, total=total, speed=None)
                        if await self._copy_render("pipe:0", audio_arg, formatted_name, out_file, job_id,
                                                   scan["runs"], feed=self._make_feed(video_chunks, join_gaps),
                                                   key=key, work_dir=session_dir, on_time=copy_time,
                                                   video_start=scan.get("video_start")):
                            report(stage="Uniendo sin recodificar", done=total, total=total, speed=None)
                            await asyncio.to_thread(self._cleanup_session, session_dir, formatted_name)
                            return True
                        print(i18n.tr("[!] {name}: la vía rápida falló, se une de la forma normal",
                                      name=formatted_name))

                report(stage="Uniendo fragmentos", done=None, total=None, speed=None)
                frag_total = await asyncio.to_thread(self._binary_merge, video_chunks, merged_video,
                                                     not has_separate_audio, formatted_name, "vídeo")
                total = frag_total or await asyncio.to_thread(self._real_duration, merged_video)

                if copy_mode:
                    report(stage="Uniendo sin recodificar", done=None, total=total, speed=None)
                    runs = await asyncio.to_thread(self._resolution_runs, merged_video, key)
                    if await self._copy_render(str(merged_video), audio_arg, formatted_name, out_file, job_id, runs, key=key, work_dir=session_dir, on_time=copy_time):
                        report(stage="Uniendo sin recodificar", done=total, total=total, speed=None)
                        await asyncio.to_thread(self._cleanup_session, session_dir, formatted_name)
                        return True
                    print(i18n.tr("[!] No se pudo unir sin recodificar {name}: se recodifica",
                                  name=formatted_name))

                report(stage="Renderizando", done=0.0, total=total, speed=None)

                def encode_progress(done: float, speed: float | None) -> None:
                    report(stage="Renderizando", done=done, total=total, speed=speed)

                vf = None
                if self.watermark_text:
                    size = await asyncio.to_thread(self._video_size, merged_video, key)
                    w, h = size if size else (1920, 1080)
                    text_file = self.temp_dir / f"wm_{job_id}.txt"
                    await asyncio.to_thread(text_file.write_text, self.watermark_text, encoding="utf-8")
                    vf = self._drawtext_filter(text_file, w, h)
                    print(i18n.tr("[i] {name}: marca de agua en el vídeo final ({w}x{h})",
                                  name=formatted_name, w=w, h=h))

                attempts = await asyncio.to_thread(encoders.candidates, self.ffmpeg_path, self.codec)
                if not attempts:
                    attempts = [("libx264", [])]

                ok = False
                last_err = ""
                for encoder, extra in attempts:
                    ok, last_err = await self._encode_render(
                        merged_video, key, merged_audio if has_separate_audio else None,
                        has_separate_audio, encoder, extra, vf, temp_out, encode_progress,
                    )
                    if ok:
                        print(i18n.tr("[✓] Completado con éxito: {name} ({encoder})",
                                      name=out_file.name, encoder=encoder))
                        break
                    print(i18n.tr("[!] {name}: fallo al recodificar con {encoder}: {err}",
                                  name=formatted_name, encoder=encoder,
                                  err=last_err.strip()[-300:]))

                if not ok and self.watermark_text:
                    # Último recurso: unir sin recodificar antes que perder la grabación.
                    print(i18n.tr("[!] {name}: no se pudo aplicar la marca de agua; se une sin ella",
                                  name=formatted_name))
                    if await self._copy_render(str(merged_video), audio_arg, formatted_name, out_file,
                                               job_id, None, key=key, work_dir=session_dir,
                                               on_time=copy_time):
                        report(stage="Uniendo sin recodificar", done=total, total=total, speed=None)
                        await asyncio.to_thread(self._cleanup_session, session_dir, formatted_name)
                        return True

                if ok:
                    # Mover a otra unidad copia el archivo entero: se copia con un nombre temporal
                    # y se renombra al final, para que un corte a mitad no deje un vídeo a medias
                    # con el nombre definitivo (al reabrir se tomaría por hecho y se borrarían los trozos)
                    report(stage="Guardando archivo", done=total, total=total, speed=None)
                    part = out_file.parent / f".{out_file.stem}.rendering.tmp.mp4"
                    if self._dest_lock is None:
                        self._dest_lock = asyncio.Lock()
                    try:
                        async with self._dest_lock:
                            await asyncio.to_thread(out_file.parent.mkdir, parents=True, exist_ok=True)
                            await asyncio.to_thread(shutil.move, str(temp_out), str(part))
                            await asyncio.to_thread(part.replace, out_file)
                    except BaseException:
                        await asyncio.to_thread(part.unlink, missing_ok=True)
                        raise
                    await asyncio.to_thread(self._register_output, out_file, formatted_name)
                    print(i18n.tr("[✓] Completado con éxito: {name}", name=out_file.name))
                    await asyncio.to_thread(self._cleanup_session, session_dir, formatted_name)
                    return True

                print(i18n.tr("[X] Error FFmpeg en {name}: {err}",
                              name=formatted_name, err=last_err.strip()[-300:]))
                return False
            finally:
                merged_video.unlink(missing_ok=True)
                merged_audio.unlink(missing_ok=True)
                temp_out.unlink(missing_ok=True)
                if text_file is not None:
                    text_file.unlink(missing_ok=True)
