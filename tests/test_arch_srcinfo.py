import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AUR_DIR = ROOT / "packaging" / "aur" / "streamrecorder-bin"
PKGBUILD = AUR_DIR / "PKGBUILD"
SRCINFO = AUR_DIR / ".SRCINFO"


def _pkgbuild_value(pkgbuild: str, name: str) -> str:
    match = re.search(rf"^{re.escape(name)}=(.*)$", pkgbuild, re.M)
    assert match, f"PKGBUILD must define {name}"
    return match.group(1).strip().strip("()'\"").strip("'\"")


def test_srcinfo_is_synchronized_with_pkgbuild():
    pkgbuild = PKGBUILD.read_text(encoding="utf-8")
    srcinfo = SRCINFO.read_text(encoding="utf-8")

    pkgname = _pkgbuild_value(pkgbuild, "pkgname")
    pkgver = _pkgbuild_value(pkgbuild, "pkgver")
    tag = _pkgbuild_value(pkgbuild, "_tag")
    sha256 = _pkgbuild_value(pkgbuild, "sha256sums_x86_64")

    assert re.search(r"^pkgbase = (.+)$", srcinfo, re.M).group(1) == pkgname
    assert re.search(r"^pkgname = (.+)$", srcinfo, re.M).group(1) == pkgname
    assert re.search(rf"^\tpkgver = {re.escape(pkgver)}$", srcinfo, re.M)
    assert re.search(rf"^\tinstall = {re.escape(pkgname)}\.install$", srcinfo, re.M)

    expected_source = (
        f"StreamRecorder_{tag}_amd64.deb::https://github.com/StreamRecorderApp/StreamRecorder/"
        f"releases/download/{tag}/StreamRecorder_{tag}_amd64.deb"
    )
    assert re.search(
        rf"^\tsource_x86_64 = {re.escape(expected_source)}$", srcinfo, re.M
    )
    assert re.search(
        rf"^\tsha256sums_x86_64 = {re.escape(sha256)}$", srcinfo, re.M
    )


def test_pkgver_has_no_hyphens_and_tracks_release_tag():
    pkgbuild = PKGBUILD.read_text(encoding="utf-8")

    pkgver = _pkgbuild_value(pkgbuild, "pkgver")
    tag = _pkgbuild_value(pkgbuild, "_tag")

    assert "-" not in pkgver
    assert re.fullmatch(r"[0-9A-Za-z._+]+", pkgver)
    assert pkgver == tag.replace("-", ".")
