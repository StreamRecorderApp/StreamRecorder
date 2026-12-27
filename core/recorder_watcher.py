from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from core import i18n


@dataclass
class RecorderState:
    watching: bool = False
    recording: bool = False
    source_url: str = ""
    current_recording: str | None = None
    recorded_count: int = 0
    last_message: str = ""
    logs: list[str] = field(default_factory=list)

    def push_log(self, msg: str) -> None:
        self.last_message = msg
        self.logs.append(msg)
        if len(self.logs) > 200:
            del self.logs[: len(self.logs) - 200]


class RecorderWatcher:
    """Vigila una fuente/stream y graba en input_dir mientras NvencWorker renderiza."""

    def __init__(
        self,
        raw_output_dir: Path,
        source_url: str = "",
        poll_interval: float = 5.0,
        on_recording_finished: object | None = None,
    ) -> None:
        self.raw_output_dir = raw_output_dir
        self.source_url = source_url.strip()
        self.poll_interval = poll_interval
        self.on_recording_finished = on_recording_finished
        self.state = RecorderState(source_url=self.source_url)
        self._task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()
        self._proc: asyncio.subprocess.Process | None = None

    def set_source_url(self, url: str) -> None:
        self.source_url = url.strip()
        self.state.source_url = self.source_url

    async def _record_once(self) -> Path | None:
        """Graba un segmento/sesión desde source_url hacia raw_output_dir usando ffmpeg."""
        if not self.source_url:
            self.state.push_log(i18n.tr("Configura una URL o fuente de grabación antes de vigilar."))
            await asyncio.sleep(self.poll_interval)
            return None

        self.raw_output_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_file = self.raw_output_dir / f"rec_{stamp}.mp4"

        self.state.recording = True
        self.state.current_recording = out_file.name
        self.state.push_log(i18n.tr("Grabando en bruto: {name}", name=out_file.name))

        cmd = [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            self.source_url,
            "-c",
            "copy",
            str(out_file),
        ]

        try:
            self._proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            _, stderr = await self._proc.communicate()
            rc = self._proc.returncode
        finally:
            self._proc = None
            self.state.recording = False
            self.state.current_recording = None

        if out_file.exists() and out_file.stat().st_size > 0:
            self.state.recorded_count += 1
            self.state.push_log(i18n.tr("Grabación lista para renderizar: {name}", name=out_file.name))
            if callable(self.on_recording_finished):
                await self.on_recording_finished(out_file)
            return out_file

        if rc != 0 and not self._stop_event.is_set():
            err_tail = stderr.decode(errors="ignore").strip()[-200:]
            detail = err_tail or i18n.tr("sin señal")
            self.state.push_log(i18n.tr("Fuente no disponible o corte en grabación: {detail}", detail=detail))
        return None

    async def _watch_loop(self) -> None:
        self.state.watching = True
        self._stop_event.clear()
        self.state.push_log(i18n.tr("Vigilancia y grabación iniciadas."))
        try:
            while not self._stop_event.is_set():
                await self._record_once()
                if self._stop_event.is_set():
                    break
                await asyncio.sleep(self.poll_interval)
        finally:
            self.state.watching = False
            self.state.recording = False
            self.state.current_recording = None
            self.state.push_log(i18n.tr("Vigilancia y grabación detenidas."))

    async def start(self) -> None:
        if self._task and not self._task.done():
            return
        self._task = asyncio.create_task(self._watch_loop())

    async def stop(self) -> None:
        self._stop_event.set()
        if self._proc and self._proc.returncode is None:
            try:
                self._proc.terminate()
                await asyncio.wait_for(self._proc.wait(), timeout=5.0)
            except Exception:
                pass
        if self._task and not self._task.done():
            await self._task