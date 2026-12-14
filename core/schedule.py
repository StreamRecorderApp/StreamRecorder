# core/schedule.py
"""Horario de grabación: decide si ahora toca grabar.

La ventana puede cruzar la medianoche (23:00–08:00). Fuera de ella no se empiezan
grabaciones nuevas; las que ya están en marcha siguen hasta que la emisión termina.
"""
from datetime import time as dtime


def parse_hhmm(value: str) -> dtime | None:
    """'23:30' -> time(23, 30). None si el texto no es una hora válida."""
    parts = str(value or "").strip().split(":")
    if len(parts) != 2:
        return None
    try:
        hour, minute = int(parts[0]), int(parts[1])
    except ValueError:
        return None
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return dtime(hour, minute)


def in_window(now: dtime, start: dtime, end: dtime) -> bool:
    """True si `now` cae en [start, end); la ventana puede cruzar la medianoche."""
    if start == end:
        return True  # ventana de 24 h
    if start < end:
        return start <= now < end
    return now >= start or now < end


def schedule_state(settings: dict, now: dtime) -> tuple[bool, str | None]:
    """(¿se puede grabar ahora?, motivo si no).

    Sin horario activo, o con horas incompletas, no se bloquea nada: un ajuste a
    medias nunca debe dejar la app sin grabar.
    """
    if not settings.get("record_schedule_enabled"):
        return True, None
    start = parse_hhmm(settings.get("record_schedule_from", ""))
    end = parse_hhmm(settings.get("record_schedule_to", ""))
    if start is None or end is None:
        return True, None
    if in_window(now, start, end):
        return True, None
    return False, f"fuera del horario de grabación ({start.strftime('%H:%M')}–{end.strftime('%H:%M')})"
