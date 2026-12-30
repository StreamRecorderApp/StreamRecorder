#!/usr/bin/env python3
"""Comprueba que el .app.tar.gz del updater conserva el permiso +x en los binarios.

Uso: python verify_updater_archive.py <StreamRecorder-...app.tar.gz>
"""
import stat
import sys
import tarfile


def check_archive(path: str) -> list[str]:
    bad: list[str] = []
    with tarfile.open(path, "r:gz") as tf:
        for member in tf.getmembers():
            if "/Contents/MacOS/" in member.name and not member.isdir():
                if not stat.S_IMODE(member.mode) & 0o111:
                    bad.append(member.name)
    return bad


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print(__doc__)
        return 2
    bad = check_archive(args[0])
    if bad:
        print(
            f"El binario {bad[0]} no tiene permiso de ejecución en el .app.tar.gz",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
