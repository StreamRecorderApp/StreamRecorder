"""Postproceso de vídeos renderizados.

- Une en un solo vídeo los cortes de un mismo modelo separados por menos de `merge_gap_minutes`
  (concat sin recodificar, solo si resolución/códec coinciden).
- Aparta (sin borrar) el resultado si dura menos de `min_recording_seconds` (0 = no).

Solo actúa sobre vídeos renderizados por esta app (registrados como candidatos), nunca sobre
el archivo histórico. Una cadena se cierra cuando el modelo no tiene nada pendiente (grabando,
en cola o renderizando) y ya pasó el margen de unión desde el final de su último trozo.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import shutil
import subprocess
import threading
import time

from core import filenames
from core import i18n

SESSION_RE = re.compile(r"^(?P<user>.+)-(?P<plat>[A-Za-z]+)-(?P<ts>\d{4}-\d{2}-\d{2}T\d{2}_\d{2}_\d{2})")
_OFFSET_RE = re.compile(r"^(?P<sign>[+-])(?P<hh>\d{2})_(?P<mm>\d{2})")


def parse_session_offset(tail: str) -> timezone | None:
    """' +01_00' del final del nombre -> timezone(+01:00); None si no hay sufijo válido.

    El nombre de sesión lleva su propio desfase horario (el ajuste de la app), que puede no
    coincidir con la zona horaria del sistema. Interpretar la hora sin ese desfase desplazaba
    el inicio de los vídeos y retrasaba las uniones (issue #19).
    """
    m = _OFFSET_RE.match(str(tail or ""))
    if not m:
        return None
    hours = int(m.group("hh"))
    minutes = int(m.group("mm"))
    if hours > 14 or minutes > 59:
        return None
    delta = timedelta(hours=hours, minutes=minutes)
    if m.group("sign") == "-":
        delta = -delta
    return timezone(delta)


def session_tail(name: str) -> tuple[re.Match | None, str]:
    """Devuelve (match de SESSION_RE, texto que queda tras la marca de tiempo)."""
    raw = Path(name).stem if name.endswith(".mp4") else str(name)
    m = SESSION_RE.match(raw)
    return m, (raw[m.end():] if m else "")


def session_timezone(name: str) -> timezone | None:
    """Zona horaria indicada por el sufijo del nombre de sesión, si la lleva."""
    _, tail = session_tail(name)
    return parse_session_offset(tail)


def parse_session_timestamp(ts: str, tail: str = "") -> float:
    """Epoch de la marca de tiempo de una sesión, respetando el desfase de su sufijo."""
    naive = datetime.strptime(ts, "%Y-%m-%dT%H_%M_%S")
    tz = parse_session_offset(tail)
    if tz is not None:
        return naive.replace(tzinfo=tz).timestamp()
    return naive.timestamp()


def format_session_time(epoch: float, reference_name: str) -> str:
    """Formatea un epoch en la misma zona horaria que el nombre de sesión de referencia."""
    tz = session_timezone(reference_name)
    dt = datetime.fromtimestamp(float(epoch), tz) if tz is not None else datetime.fromtimestamp(float(epoch))
    return dt.strftime("%Y-%m-%dT%H_%M_%S")


def parse_session_name(name: str) -> tuple[str, float] | None:
    """'user-Platform-2026-11-22T17_08_44+01_00' -> ('platform::user', epoch_inicio)."""
    m, tail = session_tail(name)
    if not m:
        return None
    try:
        start = parse_session_timestamp(m.group("ts"), tail)
    except ValueError:
        return None
    return f"{m.group('plat').lower()}::{m.group('user').lower()}", start


def clean_model_key(key: str) -> str:
    """Normaliza 'platform::_user' a como queda en el nombre de sesión (sin '_' inicial)."""
    plat, _, user = key.partition("::")
    return f"{plat}::{user.lstrip('_')}"


def _fmt_dur(sec: float) -> str:
    sec = int(sec)
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


class PostProcessor:
    def __init__(self, config_mgr):
        self.config_mgr = config_mgr
        self._lock = threading.Lock()
        self._procs: set = set()
        self._procs_lock = threading.Lock()
        self.closing = False
        # Cierres/uniones en marcha o esperando turno: la pestaña de Renderizado los muestra.
        self._jobs: dict[str, dict] = {}
        self._jobs_lock = threading.Lock()
        self.notifier = None  # callable(title, message): avisa de un vídeo descartado
        # callable(target, pieces, total_seconds): un vídeo final se unió a partir de varios trozos
        self.on_merged = None

    def kill_all(self) -> None:
        """Corta las uniones en marcha (cierre de la app). Sus trozos vuelven a la lista y se unen al abrir."""
        self.closing = True
        with self._procs_lock:
            procs = list(self._procs)
        for proc in procs:
            try:
                proc.kill()
            except OSError:
                pass

    # ---- rutas / ajustes -------------------------------------------------
    @property
    def _paths(self) -> dict:
        return self.config_mgr.data["paths"]

    @property
    def _settings(self) -> dict:
        return self.config_mgr.data["settings"]

    @property
    def candidates_file(self) -> Path:
        return Path(self._paths["temp_dir"]) / ".render_candidates.json"

    def _ffmpeg(self) -> str:
        return str(self._paths.get("ffmpeg_path") or "ffmpeg")

    def _ffprobe(self) -> str:
        ff = Path(self._ffmpeg())
        cand = ff.with_name(ff.name.replace("ffmpeg", "ffprobe"))
        return str(cand) if cand.exists() else "ffprobe"

    def _load(self) -> list[dict]:
        try:
            return json.loads(self.candidates_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []

    def _save(self, items: list[dict]) -> None:
        from core.atomic_io import write_json_atomic
        write_json_atomic(self.candidates_file, items, indent=1)

    # ---- ffprobe ---------------------------------------------------------
    def probe(self, path: Path) -> dict | None:
        try:
            res = subprocess.run(
                [self._ffprobe(), "-v", "error", "-select_streams", "v:0",
                 "-show_entries", "stream=width,height,codec_name:format=duration",
                 "-of", "json", str(path)],
                capture_output=True, text=True, timeout=30,
            )
            data = json.loads(res.stdout or "{}")
            stream = (data.get("streams") or [{}])[0]
            return {
                "duration": float(data.get("format", {}).get("duration") or 0.0),
                "w": stream.get("width"),
                "h": stream.get("height"),
                "codec": stream.get("codec_name"),
            }
        except Exception:
            return None

    # ---- API -------------------------------------------------------------
    def register(self, output_file: Path, session_name: str) -> None:
        """Registra un vídeo recién renderizado como candidato a unir/descartar."""
        parsed = parse_session_name(session_name)
        info = self.probe(output_file)
        if not parsed or not info:
            return
        key, start = parsed
        m = SESSION_RE.match(Path(session_name).stem if session_name.endswith(".mp4") else session_name)
        with self._lock:
            items = [c for c in self._load() if c["path"] != str(output_file)]
            entry = {"path": str(output_file), "model": key, "start": start, **info,
                     "session": session_name}
            if m:
                entry["username"] = m.group("user")
                entry["platform"] = m.group("plat")
            items.append(entry)
            self._save(items)

    def pending_count(self) -> int:
        return len(self._load())

    def active_jobs(self) -> list[dict]:
        """Trabajos de posproceso en curso o en cola para mostrarlos en Renderizado."""
        now = time.time()
        with self._jobs_lock:
            items = []
            for job in self._jobs.values():
                started = job.get("started_at") or job.get("queued_at") or now
                items.append({
                    **job,
                    "elapsed": max(0.0, now - float(started)),
                    "waiting": max(0.0, now - float(job.get("queued_at") or now)),
                })
        items.sort(key=lambda j: (float(j.get("queued_at") or 0.0), str(j.get("name") or "")))
        return items

    def _start_job(self, chain: list[dict]) -> dict:
        target = Path(chain[0]["path"])
        job = {
            "id": str(target),
            "name": str(chain[0].get("session") or target.stem),
            "pieces": len(chain),
            "total_seconds": sum(float(c.get("duration") or 0.0) for c in chain),
            "queued_at": time.time(),
            "started_at": None,
            "stage": "queued",
        }
        with self._jobs_lock:
            self._jobs[job["id"]] = job
        return job

    def _drop_job(self, job: dict) -> None:
        with self._jobs_lock:
            self._jobs.pop(job["id"], None)

    def finalize(self, busy_models: set[str], force: bool = False, watching: bool = True) -> list[str]:
        """Cierra las cadenas listas. `busy_models`: claves (normalizadas) con algo pendiente.

        `watching=False` (vigilancia detenida): no puede llegar ningún trozo más, así que las
        cadenas se cierran sin esperar el margen de unión.
        Devuelve mensajes de vídeos finales (para avisos)."""
        gap = max(0.0, float(self._settings.get("merge_gap_minutes", 10))) * 60
        min_secs = max(0.0, float(self._settings.get("min_recording_seconds", 0)))
        now = time.time()
        messages: list[str] = []
        ready: list[list[dict]] = []

        with self._lock:
            items = [c for c in self._load() if Path(c["path"]).exists()]
            by_model: dict[str, list[dict]] = {}
            for c in items:
                by_model.setdefault(c["model"], []).append(c)

            keep: list[dict] = []
            for model, pieces in by_model.items():
                pieces.sort(key=lambda c: c["start"])
                if model in busy_models and not force:
                    keep.extend(pieces)
                    continue

                chains: list[list[dict]] = [[pieces[0]]]
                for c in pieces[1:]:
                    prev = chains[-1][-1]
                    prev_end = prev["start"] + prev["duration"]
                    same_fmt = (c["w"], c["h"], c["codec"]) == (prev["w"], prev["h"], prev["codec"])
                    if gap > 0 and same_fmt and c["start"] - prev_end <= gap:
                        chains[-1].append(c)
                    else:
                        chains.append([c])

                for chain in chains:
                    last_end = chain[-1]["start"] + chain[-1]["duration"]
                    if not force and watching and gap > 0 and now - last_end < gap:
                        keep.extend(chain)  # aún podría llegar otro trozo
                        continue
                    ready.append(chain)

            self._save(keep)

        # Unir puede tardar minutos (disco mecánico): se hace sin bloquear el registro de vídeos nuevos
        if self.closing:
            for chain in ready:
                self._requeue(chain)
            return messages
        # Se registran todas las cadenas listas (la actual y las que esperan turno) para que
        # la pestaña de Renderizado muestre el trabajo en segundo plano mientras se une.
        pending = [(self._start_job(chain), chain) for chain in ready]
        if not pending:
            return messages
        limit = min(self._max_parallel_merges(), len(pending))
        if limit <= 1:
            for job, chain in pending:
                msg = self._run_chain_job(job, chain, min_secs)
                if msg:
                    messages.append(msg)
            return messages
        # Las uniones también son trabajo de render: respetar "renders a la vez" evita que
        # una cadena lenta deje toda la cola de uniones esperando en un solo hilo.
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=limit, thread_name_prefix="sr-merge") as pool:
            futures = [pool.submit(self._run_chain_job, job, chain, min_secs)
                       for job, chain in pending]
            # Se recogen en orden de creación para conservar mensajes deterministas.
            for future in futures:
                msg = future.result()
                if msg:
                    messages.append(msg)
        return messages

    def _max_parallel_merges(self) -> int:
        try:
            n = int(float(self._settings.get("max_concurrent_renders", 2)))
        except (TypeError, ValueError):
            n = 2
        return max(1, min(4, n))

    def _run_chain_job(self, job: dict, chain: list[dict], min_secs: float) -> str | None:
        if self.closing:
            self._drop_job(job)
            self._requeue(chain)
            return None
        job["started_at"] = time.time()
        job["stage"] = "finishing" if len(chain) == 1 else "merging"
        try:
            msg = self._close_chain(chain, min_secs, job)
            if msg:
                return msg
            if self.closing:
                self._requeue(chain)  # se cortó al cerrar la app: se une la próxima vez
        except Exception as exc:
            print(i18n.tr("[!] Error al cerrar {name}: {exc}",
                          name=job['name'], exc=exc))
            self._requeue(chain)
        finally:
            self._drop_job(job)
        return None

    def _requeue(self, chain: list[dict]) -> None:
        with self._lock:
            items = self._load()
            known = {c["path"] for c in items}
            items.extend(c for c in chain if c["path"] not in known and Path(c["path"]).exists())
            self._save(items)

    def _close_chain(self, chain: list[dict], min_secs: float, job: dict | None = None) -> str | None:
        target = Path(chain[0]["path"])
        total = sum(c["duration"] for c in chain)
        out_dir = Path(self._paths.get("output_dir") or target.parent)

        if len(chain) > 1:
            merged = self._concat([Path(c["path"]) for c in chain], target, job)
            if merged is None:
                if self.closing:
                    print(i18n.tr("[i] Unión de {name} interrumpida al cerrar; se repetirá al abrir.",
                                  name=target.name))
                else:
                    print(i18n.tr("[!] No se pudieron unir {n} trozos de {name}; se dejan separados.",
                                  n=len(chain), name=target.name))
                return None
            total = merged
            # Los trozos ya están dentro del primero: se quitan del índice de vídeos finales.
            try:
                filenames.remove_outputs(out_dir, [Path(c["path"]) for c in chain[1:]])
            except OSError:
                pass
            print(i18n.tr("[+] Unidos {n} trozos -> {name} ({dur})",
                          n=len(chain), name=target.name, dur=_fmt_dur(total)))
            if callable(self.on_merged):
                try:
                    self.on_merged(target, [Path(c["path"]) for c in chain], total)
                except Exception:
                    pass

        if job is not None:
            job["stage"] = "finishing"
        if total < min_secs:
            # No se borra: se aparta para que se pueda recuperar (el ajuste puede estar
            # en 60 s por defecto y un vídeo corto sigue siendo del usuario).
            dest_dir = Path(self._paths.get("temp_dir") or ".") / "Descartados"
            moved: Path | None = None
            try:
                dest_dir.mkdir(parents=True, exist_ok=True)
                dest = dest_dir / target.name
                n = 2
                while dest.exists():
                    dest = dest_dir / f"{target.stem}-{n}{target.suffix}"
                    n += 1
                # La carpeta temporal puede estar en otra unidad que la de grabaciones:
                # shutil.move copia y borra el original cuando no se puede renombrar.
                shutil.move(str(target), str(dest))
                moved = dest
            except OSError as exc:
                print(i18n.tr("[!] No se pudo apartar el descartado {name}: {exc}",
                              name=target.name, exc=exc))
            if moved is None:
                # Si no se pudo apartar, el vídeo se queda donde estaba: nunca se borra.
                return None
            try:
                filenames.remove_output(out_dir, target)
            except OSError:
                pass
            print(i18n.tr("[-] Descartado por corto ({total} < {min}): {name}{moved}",
                          total=_fmt_dur(total), min=_fmt_dur(min_secs), name=target.name,
                          moved=f" -> {moved}" if moved else ""))
            if callable(self.notifier):
                note = i18n.tr(" Se guardó en {dest}.", dest=moved.parent) if moved else ""
                try:
                    self.notifier(
                        i18n.tr("Vídeo descartado"),
                        i18n.tr("{name} ({total} < {min}).", name=target.name,
                                total=_fmt_dur(total), min=_fmt_dur(min_secs)) + note,
                    )
                except Exception:
                    pass
            return None

        # Acción propia del usuario (mover, subir, avisar...): en segundo plano, sin frenar
        # la unión de los demás vídeos.
        try:
            from core import post_action
            model_key = str(chain[0].get("model") or "")
            plat_key, _, user_key = model_key.partition("::")
            post_action.run(
                str(self._settings.get("post_action_command") or ""),
                target, target.stem,
                Path(self._paths.get("temp_dir") or ".") / "logs",
                model=str(chain[0].get("username") or user_key),
                platform=str(chain[0].get("platform") or plat_key),
            )
        except Exception as exc:  # un comando mal escrito nunca debe romper el postproceso
            print(i18n.tr("[!] Acción al terminar: {exc}", exc=exc))

        extra = i18n.tr(" · {n} trozos unidos", n=len(chain)) if len(chain) > 1 else ""
        return f"{target.name} ({_fmt_dur(total)}{extra})"

    def _concat(self, files: list[Path], target: Path, job: dict | None = None) -> float | None:
        list_file = target.with_name(f".{target.stem}.concat.txt")
        tmp_out = target.with_name(f"{target.stem}.merging.tmp.mp4")
        lines = []
        for f in files:
            safe = f.resolve().as_posix().replace("'", "'\\''")
            lines.append(f"file '{safe}'")
        list_file.write_text("\n".join(lines), encoding="utf-8")
        try:
            proc = subprocess.Popen(
                [self._ffmpeg(), "-y", "-v", "error", "-f", "concat", "-safe", "0",
                 "-i", str(list_file), "-c", "copy", "-f", "mp4", str(tmp_out)],
                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
            )
            with self._procs_lock:
                self._procs.add(proc)
            try:
                proc.communicate(timeout=3600)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.communicate()
            finally:
                with self._procs_lock:
                    self._procs.discard(proc)
            if self.closing:
                return None
            if job is not None:
                job["stage"] = "probing"
            info = self.probe(tmp_out) if proc.returncode == 0 and tmp_out.exists() else None
            expected = sum((self.probe(f) or {}).get("duration", 0.0) for f in files)
            if not info or info["duration"] < expected * 0.9:
                tmp_out.unlink(missing_ok=True)
                return None
            tmp_out.replace(target)
            for f in files[1:]:
                f.unlink(missing_ok=True)
            return info["duration"]
        finally:
            list_file.unlink(missing_ok=True)
            tmp_out.unlink(missing_ok=True)
