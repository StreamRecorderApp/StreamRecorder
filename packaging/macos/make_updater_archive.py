#!/usr/bin/env python3
"""Crea el .app.tar.gz del updater de Tauri a partir del zip macOS del release.

El zip lo hace `ditto` en el Mac y guarda los permisos Unix de cada entrada, así
que se reconstruye el tar.gz directamente desde el zip (sin extraer) conservando
los modos: el updater sustituye el .app entero y los binarios deben seguir
siendo ejecutables. Se saltan los ficheros AppleDouble (`._*`, `__MACOSX`).

Uso: python make_updater_archive.py <StreamRecorder-...-macos-arm64.zip> <salida.app.tar.gz>
"""
import datetime
import io
import stat
import sys
import tarfile
import zipfile


def is_appledouble(name: str) -> bool:
    return name.startswith("__MACOSX/") or name.rsplit("/", 1)[-1].startswith("._")


def make_archive(zip_path: str, out_path: str) -> None:
    with zipfile.ZipFile(zip_path) as zf, tarfile.open(out_path, "w:gz") as tar:
        for info in zf.infolist():
            name = info.filename.rstrip("/")
            if not name or is_appledouble(name):
                continue
            mode = info.external_attr >> 16
            kind = stat.S_IFMT(mode)
            if "/Contents/MacOS/" in name and kind != stat.S_IFDIR and not (stat.S_IMODE(mode) & 0o111):
                raise SystemExit(f"[X] El binario {name} no tiene permiso de ejecución en el zip")
            entry = tarfile.TarInfo(name)
            entry.mode = stat.S_IMODE(mode) or 0o644
            entry.mtime = datetime.datetime(*info.date_time, tzinfo=datetime.timezone.utc).timestamp()
            if kind == stat.S_IFDIR:
                entry.type = tarfile.DIRTYPE
                tar.addfile(entry)
            elif kind == stat.S_IFLNK:
                entry.type = tarfile.SYMTYPE
                entry.linkname = zf.read(info).decode()
                tar.addfile(entry)
            else:
                data = zf.read(info)
                entry.size = len(data)
                tar.addfile(entry, io.BytesIO(data))


def main() -> int:
    if len(sys.argv) != 3:
        print(__doc__)
        return 2
    make_archive(sys.argv[1], sys.argv[2])
    print(f"ok: {sys.argv[2]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
