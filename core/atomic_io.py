"""Escritura atómica de JSON tolerante a bloqueos breves de Windows."""
from __future__ import annotations

import errno
import json
import os
from pathlib import Path
import tempfile
import time


def _replace_retryable(exc: OSError) -> bool:
    if isinstance(exc, PermissionError):
        return True
    if getattr(exc, "winerror", None) in (5, 32):
        return True
    return getattr(exc, "errno", None) in (errno.EACCES, errno.EBUSY)


def replace_with_retry(
    src: Path,
    dst: Path,
    *,
    attempts: int = 8,
    base_delay: float = 0.02,
) -> None:
    """Sustituye `dst` por `src`; en Windows reintenta si un lector/antivirus lo bloquea."""
    for attempt in range(attempts):
        try:
            os.replace(src, dst)
            return
        except OSError as exc:
            if not _replace_retryable(exc) or attempt == attempts - 1:
                raise
            time.sleep(min(0.25, base_delay * (2 ** attempt)))


def write_json_atomic(path: Path, data, *, indent: int | None = None) -> None:
    """Escribe JSON en un temporal único y lo publica con reintentos."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=path.name + ".", suffix=".tmp", dir=str(path.parent)
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=indent)
        replace_with_retry(Path(tmp_name), path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
