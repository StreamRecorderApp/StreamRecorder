"""Corrección de tiempos al unir fragmentos fMP4 de un directo.

Si la plataforma reinicia la emisión a mitad de grabación, el tiempo de los fragmentos
(tfdt) vuelve a empezar desde 0. Al unirlos tal cual, el vídeo resultante "va hacia atrás"
y ffmpeg se atasca descartando fotogramas. Aquí se detectan esos saltos atrás por pista y se
desplaza el tiempo de los fragmentos siguientes para que continúe donde iba.

Los fragmentos normales (sin saltos) se copian sin tocar ni un byte.
"""
from __future__ import annotations

import struct
from pathlib import Path


def _boxes(buf: bytes | bytearray, start: int, end: int):
    i = start
    while i + 8 <= end:
        size, typ = struct.unpack_from(">I4s", buf, i)
        hdr = 8
        if size == 1:
            if i + 16 > end:
                return
            size = struct.unpack_from(">Q", buf, i + 8)[0]
            hdr = 16
        elif size == 0:
            size = end - i
        if size < hdr or i + size > end:
            return
        yield typ, i + hdr, i + size
        i += size


def _parse_traf(buf, b: int, e: int) -> dict | None:
    """track_id, posición/versión del tfdt, valor y duración del fragmento (si se puede saber)."""
    info = {"track": None, "tfdt_pos": None, "tfdt_ver": 0, "tfdt": None, "dur": None}
    default_dur = None
    trun_total = 0
    trun_ok = False
    for typ, cb, ce in _boxes(buf, b, e):
        if typ == b"tfhd":
            flags = int.from_bytes(buf[cb + 1:cb + 4], "big")
            info["track"] = struct.unpack_from(">I", buf, cb + 4)[0]
            off = cb + 8
            if flags & 0x01:
                off += 8  # base-data-offset
            if flags & 0x02:
                off += 4  # sample-description-index
            if flags & 0x08:
                default_dur = struct.unpack_from(">I", buf, off)[0]
        elif typ == b"tfdt":
            ver = buf[cb]
            info["tfdt_ver"] = ver
            info["tfdt_pos"] = cb + 4
            info["tfdt"] = struct.unpack_from(">Q" if ver == 1 else ">I", buf, cb + 4)[0]
        elif typ == b"trun":
            flags = int.from_bytes(buf[cb + 1:cb + 4], "big")
            count = struct.unpack_from(">I", buf, cb + 4)[0]
            off = cb + 8
            if flags & 0x01:
                off += 4  # data-offset
            if flags & 0x04:
                off += 4  # first-sample-flags
            per = 4 * sum(bool(flags & f) for f in (0x100, 0x200, 0x400, 0x800))
            if flags & 0x100:
                total = 0
                for k in range(count):
                    total += struct.unpack_from(">I", buf, off + k * per)[0]
                trun_total += total
                trun_ok = True
            elif default_dur is not None:
                trun_total += default_dur * count
                trun_ok = True
    if info["track"] is None or info["tfdt_pos"] is None:
        return None
    info["dur"] = trun_total if trun_ok and trun_total > 0 else None
    return info


def _timescales(init: bytes) -> dict[int, int]:
    """{track_id: timescale} leído del moov del segmento de inicio."""
    out: dict[int, int] = {}
    for typ, b, e in _boxes(init, 0, len(init)):
        if typ != b"moov":
            continue
        for t2, b2, e2 in _boxes(init, b, e):
            if t2 != b"trak":
                continue
            tid = scale = None
            for t3, b3, e3 in _boxes(init, b2, e2):
                if t3 == b"tkhd":
                    ver = init[b3]
                    tid = struct.unpack_from(">I", init, b3 + (20 if ver == 1 else 12))[0]
                elif t3 == b"mdia":
                    for t4, b4, e4 in _boxes(init, b3, e3):
                        if t4 == b"mdhd":
                            ver = init[b4]
                            scale = struct.unpack_from(">I", init, b4 + (20 if ver == 1 else 12))[0]
            if tid is not None and scale:
                out[tid] = scale
    return out


class TimelineFixer:
    """Recorre los fragmentos en orden y corrige los saltos atrás de cada pista."""

    def __init__(self) -> None:
        self.offset: dict[int, int] = {}      # desplazamiento acumulado por pista
        self.next_expected: dict[int, int] = {}
        self.first: dict[int, int] = {}
        self.last_dur: dict[int, int] = {}
        self.timescale: dict[int, int] = {}
        self.jumps = 0

    def duration(self) -> float | None:
        """Segundos que abarca la grabación (la pista más larga), o None si no se sabe."""
        best = None
        for tid, end in self.next_expected.items():
            scale = self.timescale.get(tid)
            if scale and tid in self.first:
                secs = (end - self.first[tid]) / scale
                best = secs if best is None else max(best, secs)
        return best

    def process(self, data: bytes) -> bytes:
        buf = None  # se copia solo si hay que tocar algo
        src = data
        for typ, b, e in _boxes(src, 0, len(src)):
            if typ == b"moov":
                self.timescale.update(_timescales(src))
            if typ != b"moof":
                continue
            for t2, b2, e2 in _boxes(src, b, e):
                if t2 != b"traf":
                    continue
                info = _parse_traf(src, b2, e2)
                if info is None:
                    continue
                tid, raw = info["track"], info["tfdt"]
                adj = raw + self.offset.get(tid, 0)
                exp = self.next_expected.get(tid)
                # Salto atrás de más de 1 s (a 90 kHz) respecto a lo esperado: la emisión se reinició
                if exp is not None and adj < exp - 90000 and adj < exp:
                    self.offset[tid] = self.offset.get(tid, 0) + (exp - adj)
                    adj = exp
                    self.jumps += 1
                if adj != raw:
                    if buf is None:
                        buf = bytearray(src)
                    if info["tfdt_ver"] == 1:
                        struct.pack_into(">Q", buf, info["tfdt_pos"], adj)
                    elif adj < 2 ** 32:
                        struct.pack_into(">I", buf, info["tfdt_pos"], adj)
                self.first.setdefault(tid, adj)
                dur = info["dur"] or self.last_dur.get(tid, 0)
                if info["dur"]:
                    self.last_dur[tid] = info["dur"]
                self.next_expected[tid] = adj + dur
        return bytes(buf) if buf is not None else data


def merge_fragments(files: list[Path], target: Path) -> TimelineFixer:
    """Une los fragmentos (init primero) corrigiendo reinicios de tiempo.
    Devuelve el TimelineFixer: .jumps (saltos corregidos) y .duration() (segundos)."""
    fixer = TimelineFixer()
    with open(target, "wb") as out:
        for f in files:
            data = f.read_bytes()
            if f.suffix.lower() in (".mp4", ".m4s"):
                try:
                    data = fixer.process(data)
                except (struct.error, IndexError):
                    pass  # fragmento raro: se copia tal cual
            out.write(data)
    return fixer
