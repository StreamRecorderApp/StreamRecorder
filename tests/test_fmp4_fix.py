import struct
from pathlib import Path

from core.fmp4_fix import TimelineFixer, _boxes, _parse_traf, _unescape, merge_fragments


def _box(typ: bytes, payload: bytes = b"") -> bytes:
    return struct.pack(">I4s", 8 + len(payload), typ) + payload


def test_boxes_walks_top_level():
    data = _box(b"ftyp", b"iso6") + _box(b"moov")
    assert [(typ, end - start) for typ, start, end in _boxes(data, 0, len(data))] == [
        (b"ftyp", 4),
        (b"moov", 0),
    ]


def test_boxes_ignores_truncated_data():
    truncated = struct.pack(">I4s", 100, b"moof") + b"x"
    assert list(_boxes(truncated, 0, len(truncated))) == []


def test_boxes_handles_large_size():
    payload = b"hola"
    data = struct.pack(">I4sQ", 1, b"mdat", 16 + len(payload)) + payload
    assert list(_boxes(data, 0, len(data))) == [(b"mdat", 16, 20)]


def test_unescape_removes_emulation_bytes():
    assert _unescape(b"\x00\x00\x03\x00\x00\x03\x01") == b"\x00\x00\x00\x00\x01"
    assert _unescape(b"\x00\x00\x03\x03") == b"\x00\x00\x03"

def _moov(tracks):
    traks = b""
    for tid, scale in tracks:
        tkhd = _box(b"tkhd", b"\x00" * 12 + struct.pack(">I", tid))
        mdhd = _box(b"mdhd", b"\x00" * 12 + struct.pack(">I", scale))
        traks += _box(b"trak", tkhd + _box(b"mdia", mdhd))
    return _box(b"moov", traks)


def _init_fmp4(tracks=((1, 90000), (2, 48000))):
    return _box(b"ftyp", b"iso6" + b"\x00" * 12) + _moov(tracks)


def _fmp4_frag(samples, seq=1):
    """moof+mdat con un traf por (track_id, tfdt, [duraciones]) en su timescale."""
    trafs = b""
    for tid, tfdt, durations in samples:
        tfhd = _box(b"tfhd", struct.pack(">II", 0x00020000, tid))
        tfdt_box = _box(b"tfdt", b"\x01\x00\x00\x00" + struct.pack(">Q", tfdt))
        trun = b"\x00\x00\x03\x00" + struct.pack(">I", len(durations))
        for dur in durations:
            trun += struct.pack(">II", dur, 4)
        trafs += _box(b"traf", tfhd + tfdt_box + _box(b"trun", trun))
    moof = _box(b"moof", _box(b"mfhd", struct.pack(">II", 0, seq)) + trafs)
    return moof + _box(b"mdat", b"\x00" * 32)


def _tfdts(data):
    out = []
    for typ, b, e in _boxes(data, 0, len(data)):
        if typ != b"moof":
            continue
        for t2, b2, e2 in _boxes(data, b, e):
            if t2 != b"traf":
                continue
            info = _parse_traf(data, b2, e2, b - 8)
            if info is not None:
                out.append((info["track"], info["tfdt"]))
    return out


def test_reinicio_de_tiempo_hacia_atras_se_corrige_por_pista():
    fixer = TimelineFixer()
    fixer.process(_init_fmp4())
    fixer.process(_fmp4_frag([(1, 0, [90000]), (2, 0, [48000])]))
    fixer.process(_fmp4_frag([(1, 90000, [90000]), (2, 48000, [48000])]))
    out = fixer.process(_fmp4_frag([(1, 0, [90000]), (2, 0, [48000])]))

    assert fixer.jumps == 2
    assert fixer.gaps == []
    assert _tfdts(out) == [(1, 180000), (2, 96000)]
    assert fixer.duration() == 3.0


def test_hueco_coherente_en_video_y_audio_se_cierra_y_se_registra():
    fixer = TimelineFixer()
    fixer.process(_init_fmp4())
    fixer.process(_fmp4_frag([(1, 0, [90000]), (2, 0, [48000])]))
    out = fixer.process(_fmp4_frag([(1, 270000, [90000]), (2, 144000, [48000])]))

    assert _tfdts(out) == [(1, 90000), (2, 48000)]
    assert len(fixer.gaps) == 2
    assert all(g["closed"] for g in fixer.gaps)
    assert [g["track"] for g in fixer.gaps] == [1, 2]
    assert all(g["seconds"] == 2.0 and g["at"] == 1.0 for g in fixer.gaps)
    assert fixer.duration() == 2.0


def test_hueco_no_coherente_no_se_toca_para_no_desincronizar():
    fixer = TimelineFixer()
    fixer.process(_init_fmp4())
    fixer.process(_fmp4_frag([(1, 0, [90000]), (2, 0, [48000])]))
    # El vídeo salta 2 s pero el audio sigue continuo (1 s): no es un hueco común.
    out = fixer.process(_fmp4_frag([(1, 270000, [90000]), (2, 48000, [48000])]))

    assert _tfdts(out) == [(1, 270000), (2, 48000)]
    assert len(fixer.gaps) == 1
    assert fixer.gaps[0]["track"] == 1 and not fixer.gaps[0]["closed"]
    assert fixer.gaps[0]["seconds"] == 2.0


def test_hueco_en_pista_suelta_no_se_cierra_si_falta_la_otra_conocida():
    fixer = TimelineFixer()
    fixer.process(_init_fmp4())
    fixer.process(_fmp4_frag([(1, 0, [90000]), (2, 0, [48000])]))
    # Fragmento solo de vídeo con hueco mientras el audio aún no ha llegado: no se cierra.
    out_v = fixer.process(_fmp4_frag([(1, 270000, [90000])]))
    out_a = fixer.process(_fmp4_frag([(2, 48000, [48000])]))

    assert _tfdts(out_v) == [(1, 270000)]
    assert _tfdts(out_a) == [(2, 48000)]
    assert fixer.gaps and not any(g["closed"] for g in fixer.gaps)


def test_merge_fragments_cierra_hueco_y_devuelve_diagnostico(tmp_path):
    files = [tmp_path / "000000_init.mp4"]
    files[0].write_bytes(_init_fmp4())
    for i, (v, a) in enumerate([(0, 0), (270000, 144000)], start=1):
        p = tmp_path / f"{i:06d}.mp4"
        p.write_bytes(_fmp4_frag([(1, v, [90000]), (2, a, [48000])], seq=i))
        files.append(p)
    target = tmp_path / "merged.mp4"

    fixer = merge_fragments(files, target)
    merged = target.read_bytes()

    assert fixer.jumps == 0
    assert len(fixer.gaps) == 2 and all(g["closed"] for g in fixer.gaps)
    assert _tfdts(merged) == [(1, 0), (2, 0), (1, 90000), (2, 48000)]
    assert fixer.duration() == 2.0


def test_reporte_de_huecos_incluye_sesion_pista_y_si_se_cerro(capsys):
    from core.nvenc_worker import NvencWorker

    NvencWorker._report_timeline("Modelo-Stripchat-session", 2, [
        {"track": 1, "seconds": 2.0, "at": 5.0, "closed": True},
        {"track": 2, "seconds": 2.0, "at": 5.0, "closed": True},
    ], "vídeo")
    out = capsys.readouterr().out
    assert "Modelo-Stripchat-session (vídeo): corregidos 2 reinicio(s)" in out
    assert "[aviso] Modelo-Stripchat-session (vídeo): cerrado(s) 2 hueco(s)" in out
    assert "t=5.0s (~2.0s)" in out

    NvencWorker._report_timeline("Modelo-Chaturbate-session", 0, [
        {"track": 1, "seconds": 1.5, "at": 3.0, "closed": False},
    ], "audio")
    out = capsys.readouterr().out
    assert "[!] Modelo-Chaturbate-session (audio): hueco de tiempo de 1.50s en la pista 1 " \
           "en t=3.00s sin cerrar" in out
