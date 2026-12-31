import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"
ARCH_WORKFLOW = WORKFLOWS / "arch-package.yml"
PKGBUILD = ROOT / "packaging" / "aur" / "streamrecorder-bin" / "PKGBUILD"


def test_arch_pkgbuild_uses_tag_for_url_and_deb_name():
    pkgbuild = PKGBUILD.read_text(encoding="utf-8")
    assert re.search(r"^_tag=\S+$", pkgbuild, re.M), "PKGBUILD must define _tag"
    source_line = next(
        line for line in pkgbuild.splitlines() if line.startswith("source_x86_64=")
    )
    assert "${_tag}" in source_line
    assert "${pkgver}" not in source_line

    package_block = pkgbuild.split("package()", 1)[1]
    assert "StreamRecorder_${_tag}_amd64.deb" in package_block
    assert "${pkgver}" not in package_block

    # Same substitution the workflow applies for a prerelease tag with hyphens.
    tag = "0.15.0-beta.12"
    pkgver = tag.replace("-", ".")
    rendered = re.sub(r"^pkgver=.*$", f"pkgver={pkgver}", pkgbuild, flags=re.M)
    rendered = re.sub(r"^_tag=.*$", f"_tag={tag}", rendered, flags=re.M)
    assert re.search(r"^pkgver=0\.15\.0\.beta\.12$", rendered, re.M)
    assert re.search(r"^_tag=0\.15\.0-beta\.12$", rendered, re.M)
    evaluated = rendered.replace("${_tag}", tag).replace("${pkgver}", pkgver)
    assert (
        f"StreamRecorder_{tag}_amd64.deb::https://github.com/StreamRecorderApp/StreamRecorder/"
        f"releases/download/{tag}/StreamRecorder_{tag}_amd64.deb"
    ) in evaluated
    assert f'bsdtar -xf "${{srcdir}}/StreamRecorder_{tag}_amd64.deb"' in evaluated
    assert re.fullmatch(r"[0-9A-Za-z._+]+", pkgver)
    assert tag not in pkgver


def test_arch_workflow_updates_real_tag_and_valid_pkgver():
    workflow = ARCH_WORKFLOW.read_text(encoding="utf-8")
    assert 'PKGVER="${TAG//-/.}"' in workflow
    assert 's/^pkgver=.*/pkgver=${PKGVER}/' in workflow
    assert 's/^_tag=.*/_tag=${TAG}/' in workflow
    assert "grep -q '^_tag=' PKGBUILD" in workflow
    assert "ref: ${{ github.event.repository.default_branch }}" in workflow


def test_only_arch_workflow_packages_the_aur_pkgbuild():
    for path in WORKFLOWS.glob("*.yml"):
        if path == ARCH_WORKFLOW:
            continue
        text = path.read_text(encoding="utf-8")
        assert "makepkg" not in text, path.name
        assert "PKGBUILD" not in text, path.name
