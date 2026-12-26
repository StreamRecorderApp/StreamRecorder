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


def _parse_traf(buf, b: int, e: int, moof_start: int = 0) -> dict | None:
    """track_id, posición/versión del tfdt, valor y duración del fragmento (si se puede saber),
    y posición/tamaño de su primera muestra (first_off/first_size)."""
    info = {"track": None, "tfdt_pos": None, "tfdt_ver": 0, "tfdt": None, "dur": None,
            "first_off": None, "first_size": None, "first_cto": 0}
    default_dur = None
    default_size = None
    base = moof_start
    trun_total = 0
    trun_ok = False
    for typ, cb, ce in _boxes(buf, b, e):
        if typ == b"tfhd":
            flags = int.from_bytes(buf[cb + 1:cb + 4], "big")
            info["track"] = struct.unpack_from(">I", buf, cb + 4)[0]
            off = cb + 8
            if flags & 0x01:
                base = struct.unpack_from(">Q", buf, off)[0]  # base-data-offset
                off += 8
            if flags & 0x02:
                off += 4  # sample-description-index
            if flags & 0x08:
                default_dur = struct.unpack_from(">I", buf, off)[0]
                off += 4
            if flags & 0x10:
                default_size = struct.unpack_from(">I", buf, off)[0]
        elif typ == b"tfdt":
            ver = buf[cb]
            info["tfdt_ver"] = ver
            info["tfdt_pos"] = cb + 4
            info["tfdt"] = struct.unpack_from(">Q" if ver == 1 else ">I", buf, cb + 4)[0]
        elif typ == b"trun":
            version = buf[cb]
            flags = int.from_bytes(buf[cb + 1:cb + 4], "big")
            count = struct.unpack_from(">I", buf, cb + 4)[0]
            off = cb + 8
            data_off = 0
            if flags & 0x01:
                data_off = struct.unpack_from(">i", buf, off)[0]  # data-offset
                off += 4
            if flags & 0x04:
                off += 4  # first-sample-flags
            per = 4 * sum(bool(flags & f) for f in (0x100, 0x200, 0x400, 0x800))
            if flags & 0x800 and count:
                # El primer PTS es tfdt + composición de la primera muestra (no solo tfdt).
                cto_pos = off + 4 * sum(bool(flags & f) for f in (0x100, 0x200, 0x400))
                cto_fmt = ">i" if version == 1 else ">I"
                info["first_cto"] = struct.unpack_from(cto_fmt, buf, cto_pos)[0]
            if info["first_off"] is None and count:
                if flags & 0x200:
                    size_pos = off + (4 if flags & 0x100 else 0)
                    info["first_size"] = struct.unpack_from(">I", buf, size_pos)[0]
                else:
                    info["first_size"] = default_size
                info["first_off"] = base + data_off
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
    """Recorre los fragmentos en orden y corrige discontinuidades de tiempo por pista.

    - Un salto atrás de más de 1 s respecto a lo esperado es un reinicio de la emisión:
      se desplaza esa pista para que continúe donde iba (`.jumps`).
    - Un salto adelante de más de 1 s es un hueco (faltan fragmentos): se anota siempre en
      `.gaps`. Con `close_gaps`, si todas las pistas conocidas tienen el mismo hueco en el
      mismo fragmento, se cierra desplazándolas a la vez: así no se desincroniza el audio
      y el vídeo, y el reproductor no se queda congelado mientras el tiempo sigue avanzando.
    """

    def __init__(self, close_gaps: bool = True) -> None:
        self.close_gaps = close_gaps
        self.offset: dict[int, int] = {}      # desplazamiento acumulado por pista
        self.next_expected: dict[int, int] = {}
        self.valid_expected: dict[int, bool] = {}
        self.first: dict[int, int] = {}
        self.first_pts: dict[int, int] = {}
        self.last_dur: dict[int, int] = {}
        self.timescale: dict[int, int] = {}
        self.jumps = 0
        self.gaps: list[dict] = []  # {track, seconds, at, closed} por cada hueco detectado
        self.frags: list[tuple[int, int, int | None, int | None]] = []  # del último process()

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
        self.frags = []
        for typ, b, e in _boxes(src, 0, len(src)):
            if typ == b"moov":
                self.timescale.update(_timescales(src))
            if typ != b"moof":
                continue
            moof_start = b - 8
            infos: list[dict] = []
            for t2, b2, e2 in _boxes(src, b, e):
                if t2 != b"traf":
                    continue
                info = _parse_traf(src, b2, e2, moof_start)
                if info is not None:
                    infos.append(info)
            if not infos:
                continue

            # 1. Ajuste por pista de los reinicios hacia atrás.
            work: list[dict] = []
            for info in infos:
                tid, raw = info["track"], info["tfdt"]
                scale = int(self.timescale.get(tid) or 90000)
                offset = self.offset.get(tid, 0)
                adj = raw + offset
                exp = self.next_expected.get(tid)
                if exp is not None and adj < exp - scale and adj < exp:
                    self.offset[tid] = offset + (exp - adj)
                    adj = exp
                    self.jumps += 1
                work.append({"info": info, "tid": tid, "scale": scale, "raw": raw,
                             "adj": adj, "exp": exp})

            # 2. Huecos hacia delante: se detectan siempre y se cierran solo si son coherentes.
            gap_work = [
                w for w in work
                if w["exp"] is not None and self.valid_expected.get(w["tid"])
                and w["adj"] > w["exp"] + w["scale"]
            ]
            if gap_work:
                close_all = False
                if self.close_gaps:
                    # Solo pistas ya observadas en fragmentos (no pistas declaradas en el init
                    # que nunca llegan): si falta alguna de ellas en este fragmento no se
                    # cierra, porque hacerlo desincronizaría audio y vídeo.
                    known = set(self.first) | {w["tid"] for w in work}
                    secs_by_track = {
                        w["tid"]: (w["adj"] - w["exp"]) / w["scale"] for w in gap_work
                    }
                    if known and known <= set(secs_by_track):
                        secs = [secs_by_track[t] for t in known]
                        close_all = max(secs) - min(secs) <= 0.25
                for w in gap_work:
                    gap_ticks = w["adj"] - w["exp"]
                    closed = close_all
                    if closed:
                        self.offset[w["tid"]] = self.offset.get(w["tid"], 0) - gap_ticks
                        w["adj"] = w["exp"]
                    first = self.first.get(w["tid"], w["exp"])
                    self.gaps.append({
                        "track": w["tid"],
                        "seconds": gap_ticks / w["scale"],
                        "at": (w["exp"] - first) / w["scale"],
                        "closed": closed,
                    })

            # 3. Escribir los tfdt corregidos y actualizar el estado por pista.
            for w in work:
                info, tid, adj = w["info"], w["tid"], w["adj"]
                if adj != w["raw"]:
                    if buf is None:
                        buf = bytearray(src)
                    if info["tfdt_ver"] == 1:
                        struct.pack_into(">Q", buf, info["tfdt_pos"], adj)
                    elif 0 <= adj < 2 ** 32:
                        struct.pack_into(">I", buf, info["tfdt_pos"], adj)
                self.first.setdefault(tid, adj)
                self.first_pts.setdefault(tid, adj + (info["first_cto"] or 0))
                self.frags.append((tid, adj, info["first_off"], info["first_size"]))
                dur = info["dur"] or self.last_dur.get(tid, 0)
                if info["dur"]:
                    self.last_dur[tid] = info["dur"]
                self.next_expected[tid] = adj + dur
                self.valid_expected[tid] = bool(dur and dur > 0)
        return bytes(buf) if buf is not None else data


def merge_fragments(files: list[Path], target: Path, close_gaps: bool = True) -> TimelineFixer:
    """Une los fragmentos (init primero) corrigiendo reinicios de tiempo y huecos coherentes.
    Devuelve el TimelineFixer: .jumps (saltos corregidos), .gaps (huecos) y .duration()."""
    fixer = TimelineFixer(close_gaps=close_gaps)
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


# ---------------------------------------------------------------- análisis sin decodificar

class _Bits:
    def __init__(self, data: bytes) -> None:
        self.d = data
        self.p = 0

    def u(self, n: int) -> int:
        v = 0
        for _ in range(n):
            byte = self.d[self.p >> 3]  # IndexError si se acaba: se trata como SPS ilegible
            v = (v << 1) | ((byte >> (7 - (self.p & 7))) & 1)
            self.p += 1
        return v

    def ue(self) -> int:
        zeros = 0
        while self.u(1) == 0:
            zeros += 1
            if zeros > 31:
                raise ValueError("exp-golomb inválido")
        return (1 << zeros) - 1 + self.u(zeros)

    def se(self) -> int:
        k = self.ue()
        return (k + 1) // 2 if k & 1 else -(k // 2)


def _unescape(nal: bytes) -> bytes:
    out = bytearray()
    zeros = 0
    for byte in nal:
        if zeros >= 2 and byte == 3:
            zeros = 0
            continue
        out.append(byte)
        zeros = zeros + 1 if byte == 0 else 0
    return bytes(out)


def sps_resolution(sps: bytes) -> tuple[int, int] | None:
    """Ancho y alto (con recorte) de un SPS H.264 (NAL completo, cabecera incluida)."""
    try:
        b = _Bits(_unescape(sps[1:]))
        profile = b.u(8)
        b.u(16)
        b.ue()
        chroma, separate = 1, 0
        if profile in (100, 110, 122, 244, 44, 83, 86, 118, 128, 138, 139, 134, 135):
            chroma = b.ue()
            if chroma == 3:
                separate = b.u(1)
            b.ue()
            b.ue()
            b.u(1)
            if b.u(1):  # matrices de escalado
                for i in range(8 if chroma != 3 else 12):
                    if b.u(1):
                        last = nxt = 8
                        for _ in range(16 if i < 6 else 64):
                            if nxt != 0:
                                nxt = (last + b.se() + 256) % 256
                            last = last if nxt == 0 else nxt
        b.ue()  # log2_max_frame_num
        poc = b.ue()
        if poc == 0:
            b.ue()
        elif poc == 1:
            b.u(1)
            b.se()
            b.se()
            for _ in range(b.ue()):
                b.se()
        b.ue()
        b.u(1)
        w_mbs = b.ue() + 1
        h_units = b.ue() + 1
        frame_mbs_only = b.u(1)
        if not frame_mbs_only:
            b.u(1)
        b.u(1)
        crop = (0, 0, 0, 0)
        if b.u(1):
            crop = (b.ue(), b.ue(), b.ue(), b.ue())
        width = w_mbs * 16
        height = (2 - frame_mbs_only) * h_units * 16
        if chroma == 0 or separate:
            cx, cy = 1, 2 - frame_mbs_only
        else:
            cx = 2 if chroma in (1, 2) else 1
            cy = (2 if chroma == 1 else 1) * (2 - frame_mbs_only)
        width -= (crop[0] + crop[1]) * cx
        height -= (crop[2] + crop[3]) * cy
        return (width, height) if width > 0 and height > 0 else None
    except (IndexError, ValueError):
        return None


def has_video(init: bytes) -> bool:
    """True si el segmento de inicio trae una pista de vídeo.

    EasyStream a veces manda un inicio solo de audio (cámara apagada o capa sin vídeo):
    sus fragmentos no se pueden unir con el vídeo de antes.
    """
    for typ, b, e in _boxes(init, 0, len(init)):
        if typ != b"moov":
            continue
        for t2, b2, e2 in _boxes(init, b, e):
            if t2 != b"trak":
                continue
            for t3, b3, e3 in _boxes(init, b2, e2):
                if t3 != b"mdia":
                    continue
                for t4, b4, e4 in _boxes(init, b3, e3):
                    # hdlr: versión+flags (4) + predefinido (4) + tipo de manejador (4)
                    if t4 == b"hdlr" and init[b4 + 8:b4 + 12] == b"vide":
                        return True
    return False


def _video_track(init: bytes) -> dict | None:
    """Pista de vídeo H.264 del segmento de inicio: id, longitud de NAL, SPS inicial y resolución."""
    for typ, b, e in _boxes(init, 0, len(init)):
        if typ != b"moov":
            continue
        for t2, b2, e2 in _boxes(init, b, e):
            if t2 != b"trak":
                continue
            tid = None
            handler = None
            entry = None
            for t3, b3, e3 in _boxes(init, b2, e2):
                if t3 == b"tkhd":
                    ver = init[b3]
                    tid = struct.unpack_from(">I", init, b3 + (20 if ver == 1 else 12))[0]
                elif t3 == b"mdia":
                    for t4, b4, e4 in _boxes(init, b3, e3):
                        if t4 == b"hdlr":
                            handler = init[b4 + 8:b4 + 12]
                        elif t4 == b"minf":
                            for t5, b5, e5 in _boxes(init, b4, e4):
                                if t5 != b"stbl":
                                    continue
                                for t6, b6, e6 in _boxes(init, b5, e5):
                                    if t6 == b"stsd":
                                        # versión/flags (4) + nº de entradas (4) y luego la entrada
                                        for t7, b7, e7 in _boxes(init, b6 + 8, e6):
                                            entry = (t7, b7, e7)
                                            break
            if handler != b"vide" or tid is None or entry is None:
                continue
            kind, eb, ee = entry
            if kind not in (b"avc1", b"avc3"):
                return None  # otro códec (p. ej. HEVC): se usa el método lento
            width, height = struct.unpack_from(">HH", init, eb + 24)
            nal_len, sps = 4, None
            for t8, b8, e8 in _boxes(init, eb + 78, ee):
                if t8 == b"avcC":
                    nal_len = (init[b8 + 4] & 3) + 1
                    if init[b8 + 5] & 0x1F:
                        n = struct.unpack_from(">H", init, b8 + 6)[0]
                        sps = bytes(init[b8 + 8:b8 + 8 + n])
            res = sps_resolution(sps) if sps else None
            return {"track": tid, "nal_len": nal_len, "sps": sps, "res": res or (width, height)}
    return None


def init_resolution(init: bytes) -> tuple[int, int] | None:
    """Resolución real de la pista de vídeo de un segmento de inicio fMP4."""
    track = _video_track(init)
    return tuple(track["res"]) if track and track.get("res") else None


def _first_sps(data: bytes, off: int | None, size: int | None, nal_len: int) -> bytes | None:
    """SPS que lleve la primera muestra del fragmento (si la lleva)."""
    if off is None or size is None or off < 0 or off + size > len(data):
        return None
    i, end = off, off + size
    while i + nal_len <= end:
        n = int.from_bytes(data[i:i + nal_len], "big")
        i += nal_len
        if n <= 0 or i + n > end:
            return None
        if data[i] & 0x1F == 7:
            return bytes(data[i:i + n])
        i += n
    return None


def fixed_bytes(path: Path, fixer: TimelineFixer) -> bytes:
    """Contenido de un trozo con los tiempos corregidos (para mandarlo a ffmpeg sin archivo intermedio)."""
    data = path.read_bytes()
    if path.suffix.lower() in (".mp4", ".m4s"):
        try:
            data = fixer.process(data)
        except (struct.error, IndexError):
            pass
    return data


def scan_fragments(files: list[Path], close_gaps: bool = True) -> dict | None:
    """Recorre los trozos fMP4 sin decodificar: tramos de resolución constante
    [(inicio, fin, ancho, alto)] en segundos desde el principio, duración, reinicios corregidos
    y huecos detectados. None si no son fMP4 H.264 con segmento de inicio (entonces se usa el
    método lento)."""
    if not files or files[0].suffix.lower() not in (".mp4", ".m4s"):
        return None
    fixer = TimelineFixer(close_gaps=close_gaps)
    video = None
    runs: list[list] = []
    last_sps = None
    for f in files:
        data = f.read_bytes()
        try:
            fixer.process(data)
        except (struct.error, IndexError):
            continue
        if video is None:
            if b"moov" in data[:64]:
                video = _video_track(data)
                if video is None:
                    return None
                last_sps = video["sps"]
                runs.append([0.0, None, *video["res"]])
            continue
        scale = fixer.timescale.get(video["track"])
        for tid, adj, off, size in fixer.frags:
            if tid != video["track"]:
                continue
            sps = _first_sps(data, off, size, video["nal_len"])
            if sps is None or sps == last_sps:
                continue
            last_sps = sps
            res = sps_resolution(sps)
            if res and tuple(res) != (runs[-1][2], runs[-1][3]) and scale:
                t = (adj - fixer.first[tid]) / scale
                if t - runs[-1][0] < 0.5:
                    runs[-1][2:] = list(res)  # el tramo anterior no llegó a durar: se corrige
                else:
                    runs[-1][1] = t
                    runs.append([t, None, *res])
    if video is None:
        return None
    video_start = None
    vid = video["track"]
    if vid in fixer.first_pts:
        scale = fixer.timescale.get(vid)
        if scale:
            video_start = fixer.first_pts[vid] / scale
    return {"runs": [tuple(r) for r in runs], "duration": fixer.duration(),
            "jumps": fixer.jumps, "gaps": fixer.gaps, "video_start": video_start}
