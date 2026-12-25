# core/compress.py
"""Comprimir la biblioteca: recodifica vídeos ya grabados para ocupar menos disco.

Se usa el codificador GPU disponible (NVENC, AMF, Quick Sync, VA-API o VideoToolbox) y,
si no hay ninguno utilizable, el procesador; el audio se copia tal cual. Un vídeo solo se
sustituye si el nuevo es más pequeño y conserva la duración; si algo falla, el original
queda intacto.
"""
import asyncio
import json
import os
from pathlib import Path
import time

from core import encoders, filenames, hwaccel, library
from core.i18n import tr


def _round(x: float) -> float:
    return round(x, 2)


class LibraryCompressor:
    """Recodifica vídeos de la biblioteca de uno en uno (uno a la vez)."""

    def __init__(self, config_mgr):
        self.config_mgr = config_mgr
        self.task: asyncio.Task | None = None
        self.proc: asyncio.subprocess.Process | None = None
        self.cancel_requested = False
        self.state: dict = {
            "running": False, "done": 0, "total": 0, "saved_bytes": 0,
            "saved": "0 MB", "current": None, "codec": None, "errors": [], "finished": None,
            "started": None,
        }

    # ---- rutas / ajustes --------------------------------------------------
    @property
    def output_dir(self) -> Path:
        return Path(self.config_mgr.data["paths"]["output_dir"])

    def _ffmpeg(self) -> str:
        return str(self.config_mgr.data["paths"].get("ffmpeg_path") or "ffmpeg")

    def _ffprobe(self) -> str:
        ff = Path(self._ffmpeg())
        cand = ff.with_name(ff.name.replace("ffmpeg", "ffprobe"))
        return str(cand) if cand.exists() else "ffprobe"

    def _protected(self) -> set[str]:
        """Vídeos que el posproceso todavía puede unir: no se tocan mientras esperan."""
        path = Path(self.config_mgr.data["paths"]["temp_dir"]) / ".render_candidates.json"
        try:
            items = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return set()
        return {str(Path(c.get("path", "")).resolve()) for c in items if c.get("path")}

    # ---- plan ------------------------------------------------------------
    def plan(self, ps: list[str] | None = None, older_than_days: float = 0,
             min_mb: float = 50) -> list[Path]:
        """Vídeos a comprimir: los indicados (`ps`, rutas relativas) o los de la biblioteca
        que superan `min_mb` y tienen más de `older_than_days` días."""
        root = self.output_dir
        protected = self._protected()
        index = filenames.load_index(root)
        wanted = None
        if ps:
            wanted = set()
            for p in ps:
                try:
                    candidate = (root / p).resolve()
                except OSError:
                    continue
                if root.resolve() in candidate.parents:
                    wanted.add(str(candidate))
        now = time.time()
        min_bytes = max(0.0, min_mb) * 1024 * 1024
        min_age = max(0.0, older_than_days) * 86400
        found: list[Path] = []
        for f in root.rglob("*.mp4"):
            if not f.is_file() or library.video_at(root, f, index) is None:
                continue
            if any(x in f.name for x in (".rendering.tmp.", ".merging.tmp.", ".compressing.tmp.")):
                continue
            resolved = str(f.resolve())
            if wanted is not None and resolved not in wanted:
                continue
            if resolved in protected:
                continue
            try:
                st = f.stat()
            except OSError:
                continue
            if wanted is None:
                if st.st_size < min_bytes or now - st.st_mtime < max(min_age, 600):
                    continue
            found.append(f)
        found.sort(key=lambda f: f.stat().st_size, reverse=True)
        return found

    # ---- ejecución -------------------------------------------------------
    def status(self) -> dict:
        return dict(self.state)

    async def start(self, ps: list[str] | None = None, codec: str = "",
                    older_than_days: float = 0, min_mb: float = 50,
                    cq: int = 0) -> dict:
        if self.task is not None and not self.task.done():
            return {"ok": False, "msg": tr("Ya hay una compresión en marcha.")}
        files = await asyncio.to_thread(self.plan, ps, older_than_days, min_mb)
        if not files:
            return {"ok": False, "msg": tr("No hay vídeos que comprimir con esos criterios.")}
        codec = codec if codec in encoders.CODEC_KEYS else str(
            self.config_mgr.data["settings"].get("video_codec", "h264"))
        self.cancel_requested = False
        self.state.update({
            "running": True, "done": 0, "total": len(files), "saved_bytes": 0, "saved": "0 MB",
            "current": None, "codec": codec, "errors": [], "finished": None, "started": time.time(),
        })
        self.task = asyncio.create_task(self._run(files, codec, cq))
        return {"ok": True, "msg": tr("Comprimiendo {n} vídeo(s) con {codec}.", n=len(files), codec=codec.upper()), "total": len(files)}

    def stop(self) -> dict:
        if self.task is None or self.task.done():
            return {"ok": False, "msg": tr("No hay nada que parar.")}
        self.cancel_requested = True
        if self.proc is not None and self.proc.returncode is None:
            try:
                self.proc.kill()
            except OSError:
                pass
        return {"ok": True, "msg": tr("Compresión detenida: se conserva lo ya hecho.")}

    async def close(self) -> None:
        """Al cerrar el motor: corta ffmpeg y la tarea (los originales quedan intactos)."""
        self.cancel_requested = True
        if self.proc is not None and self.proc.returncode is None:
            try:
                self.proc.kill()
            except OSError:
                pass
        if self.task is not None and not self.task.done():
            self.task.cancel()
            try:
                await self.task
            except (asyncio.CancelledError, Exception):
                pass

    async def _run(self, files: list[Path], codec: str, cq: int) -> None:
        settings = self.config_mgr.data["settings"]
        cq = int(cq or settings.get("nvenc_cq", 23))
        options = await asyncio.to_thread(encoders.candidates, self._ffmpeg(), codec)
        encoder, extra = options[0] if options else ("libx264", [])
        preset = str(settings.get("nvenc_preset", "p4"))
        print(tr("[i] Comprimiendo biblioteca con {encoder} ({codec})",
                 encoder=encoder, codec=codec))
        try:
            for f in files:
                if self.cancel_requested:
                    break
                self.state["current"] = f.name
                try:
                    saved = await self._compress(f, encoder, extra, preset, cq)
                except Exception as exc:  # un vídeo raro no debe cortar los demás
                    self.state["errors"].append(f"{f.name}: {exc}")
                    saved = 0
                self.state["saved_bytes"] += saved
                self.state["saved"] = self._fmt(self.state["saved_bytes"])
                self.state["done"] += 1
        finally:
            self.state.update({"running": False, "current": None, "finished": time.time()})
            self.proc = None

    async def _compress(self, src: Path, encoder: str, extra: list[str], preset: str, cq: int) -> int:
        """Recodifica `src`; si sale bien y más pequeño, lo sustituye. Devuelve bytes ahorrados."""
        tmp = src.with_name(f"{src.stem}.compressing.tmp.mp4")
        settings = self.config_mgr.data["settings"]
        attempts: list[tuple[str, list[str]]] = [(encoder, list(extra or []))]
        fallbacks_added = False
        last_err = b""

        try:
            idx = 0
            while idx < len(attempts):
                cur_encoder, cur_extra = attempts[idx]
                idx += 1
                for variant_args in encoders.encode_arg_variants(cur_encoder, preset, cq):
                    # La decodificación va a la GPU (medido: 1 min de 1080p pasa de ~63 s de CPU a ~0,4 s).
                    hw = hwaccel.decode_args(
                        self._ffmpeg(), settings.get("hwaccel", "auto"), encoder=cur_encoder,
                    )

                    async def run(hw_args: list[str]):
                        pre_args = encoders.input_args(cur_encoder, hw_args)
                        filter_args = encoders.video_filter(cur_encoder, None, hw_args=hw_args)
                        cmd = [self._ffmpeg(), "-hide_banner", "-loglevel", "error", "-y",
                               *pre_args, "-i", str(src),
                               "-map", "0:v:0", "-map", "0:a?", "-map_metadata", "0",
                               "-c:v", cur_encoder, *variant_args, *cur_extra]
                        if filter_args:
                            cmd.extend(["-vf", filter_args])
                        cmd.extend(["-c:a", "copy", "-movflags", "+faststart", str(tmp)])
                        self.proc = await asyncio.create_subprocess_exec(
                            *cmd, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
                        _, err = await self.proc.communicate()
                        return self.proc.returncode, err

                    code, err = await run(hw)
                    if code != 0 and hw and not self.cancel_requested:
                        print(tr("[i] La GPU no pudo decodificar {name}; se comprime con el procesador",
                                 name=src.name))
                        hwaccel.disable(self._ffmpeg())
                        code, err = await run([])
                    if self.cancel_requested:
                        return 0
                    if code == 0:
                        old_stat = src.stat()
                        new_size = tmp.stat().st_size if tmp.exists() else 0
                        if new_size <= 0 or new_size >= old_stat.st_size:
                            return 0
                        old_dur = await self._duration(src)
                        new_dur = await self._duration(tmp)
                        if old_dur and new_dur and abs(old_dur - new_dur) > max(2.0, old_dur * 0.02):
                            self.state["errors"].append(tr("{src}: la duración no cuadra ({new} ≠ {old} s)", src=src.name, new=_round(new_dur), old=_round(old_dur)))
                            return 0
                        os.replace(tmp, src)
                        os.utime(src, (old_stat.st_atime, old_stat.st_mtime))  # conserva la fecha en la biblioteca
                        return old_stat.st_size - src.stat().st_size
                    last_err = err or last_err
                    tmp.unlink(missing_ok=True)
                # Todos los argumentos de este codificador fallaron: probar los siguientes.
                if not fallbacks_added:
                    fallbacks_added = True
                    more = await asyncio.to_thread(encoders.fallbacks, self._ffmpeg(), encoder)
                    attempts.extend(more)
                    if idx < len(attempts):
                        print(tr("[i] {encoder} no pudo comprimir {name}; se prueba {next}",
                                 encoder=cur_encoder, name=src.name,
                                 next=attempts[idx][0]))
            if last_err:
                self.state["errors"].append(f"{src.name}: {last_err.decode(errors='replace')[-160:]}")
            return 0
        finally:
            tmp.unlink(missing_ok=True)
            self.proc = None

    async def _duration(self, path: Path) -> float | None:
        proc = await asyncio.create_subprocess_exec(
            self._ffprobe(), "-v", "error", "-show_entries", "format=duration",
            "-of", "csv=p=0", str(path),
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        out, _ = await proc.communicate()
        try:
            return float(out.decode().strip().replace(",", "."))
        except ValueError:
            return None

    @staticmethod
    def _fmt(n: int) -> str:
        return f"{n / 1024 ** 3:.2f} GB" if n >= 1024 ** 3 else f"{round(n / 1024 ** 2)} MB"
