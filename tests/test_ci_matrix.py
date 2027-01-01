"""La matriz de CI debe cubrir todas las plataformas/versiones y bloquear cualquier release."""
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"


def _load(name: str) -> dict:
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))


def test_matriz_cubre_so_python_node_y_rust():
    data = _load("tests.yml")
    jobs = data["jobs"]
    py_matrix = jobs["python"]["strategy"]["matrix"]
    node_matrix = jobs["app"]["strategy"]["matrix"]
    rust_matrix = jobs["rust"]["strategy"]["matrix"]

    expected_os = {
        "ubuntu-22.04", "ubuntu-24.04", "ubuntu-26.04",
        "windows-2022", "windows-2025",
    }
    assert set(py_matrix["os"]) == expected_os
    assert set(node_matrix["os"]) == expected_os
    assert set(rust_matrix["os"]) == expected_os
    # Los runners Mac se reservan para el Mac local (build.sh); no se gastan en CI.
    for matrix in (py_matrix, node_matrix, rust_matrix):
        assert all(not str(os_name).startswith("macos") for os_name in matrix["os"])
    assert {str(v) for v in py_matrix["python"]} == {"3.12", "3.13", "3.14", "3.15"}
    assert {str(v) for v in node_matrix["node"]} == {"20", "22", "24", "26"}
    assert "stable" in rust_matrix["rust"]
    for job in ("python", "app", "rust"):
        assert jobs[job]["strategy"]["fail-fast"] is False
    assert "pytest" in " ".join(
        str(step.get("run", "")) for step in jobs["python"]["steps"]
    )


def test_checks_build_docker_y_arch_llaman_a_la_matriz():
    checks = _load("checks.yml")
    assert checks["jobs"]["tests"]["uses"] == "./.github/workflows/tests.yml"

    build = _load("build.yml")
    jobs = build["jobs"]
    assert jobs["tests"]["uses"] == "./.github/workflows/tests.yml"
    assert "tests" in jobs["build"]["needs"]
    assert "release_check" in jobs["build"]["needs"]
    assert "tests" in jobs["docker"]["needs"]
    assert jobs["notas"]["needs"] == "build"

    docker = _load("docker.yml")
    assert docker["jobs"]["tests"]["uses"] == "./.github/workflows/tests.yml"
    assert "tests" in docker["jobs"]["image"]["needs"]

    arch = _load("arch-package.yml")
    assert arch["jobs"]["tests"]["uses"] == "./.github/workflows/tests.yml"
    assert "tests" in arch["jobs"]["package"]["needs"]


def test_arch_prerelease_usa_tag_real_en_url_y_deb_y_pkgver_valido():
    arch = _load("arch-package.yml")
    jobs = arch["jobs"]
    # Decisión: las betas también generan paquete Arch; el workflow no debe saltárselas.
    for job in ("tests", "package"):
        condicion = str(jobs[job].get("if", ""))
        assert "prerelease" not in condicion

    pasos = jobs["package"]["steps"]
    descarga = next(s["run"] for s in pasos if "curl -fL" in s.get("run", ""))
    assert 'StreamRecorder_${TAG}_amd64.deb' in descarga
    assert "releases/download/${TAG}/StreamRecorder_${TAG}_amd64.deb" in descarga

    ajuste = next(
        s["run"] for s in pasos
        if "pkgver=" in s.get("run", "") and "sha256sums_x86_64=" in s.get("run", "")
    )
    assert 'PKGVER="${TAG//-/.}"' in ajuste
    assert 's/^pkgver=.*/pkgver=${PKGVER}/' in ajuste
    assert 's/^_tag=.*/_tag=${TAG}/' in ajuste

    pkgbuild_path = ROOT / "packaging" / "aur" / "streamrecorder-bin" / "PKGBUILD"
    pkgbuild = pkgbuild_path.read_text(encoding="utf-8")
    assert re.search(r"^_tag=\S+$", pkgbuild, re.M)
    source_line = next(
        linea for linea in pkgbuild.splitlines() if linea.startswith("source_x86_64=")
    )
    assert "${_tag}" in source_line
    assert "${pkgver}" not in source_line
    package_block = pkgbuild.split("package()", 1)[1]
    assert "StreamRecorder_${_tag}_amd64.deb" in package_block

    tag = "0.15.0-beta.10"
    pkgver = tag.replace("-", ".")
    rendered = re.sub(r"^pkgver=.*$", f"pkgver={pkgver}", pkgbuild, flags=re.M)
    rendered = re.sub(r"^_tag=.*$", f"_tag={tag}", rendered, flags=re.M)
    assert re.search(r"^pkgver=0\.15\.0\.beta\.10$", rendered, re.M)
    assert re.search(r"^_tag=0\.15\.0-beta\.10$", rendered, re.M)
    evaluated = rendered.replace("${_tag}", tag).replace("${pkgver}", pkgver)
    assert f"StreamRecorder_{tag}_amd64.deb::https://github.com/" in evaluated
    assert f"/releases/download/{tag}/StreamRecorder_{tag}_amd64.deb" in evaluated
    assert f'bsdtar -xf "${{srcdir}}/StreamRecorder_{tag}_amd64.deb"' in evaluated
    assert re.fullmatch(r"[0-9A-Za-z._+]+", pkgver)
    assert tag not in pkgver


def test_build_ref_se_propaga_a_todos_los_jobs_y_por_defecto_no_cambia():
    ref_expr = "${{ inputs.build_ref || github.ref }}"

    tests = _load("tests.yml")
    # PyYAML interpreta la clave `on` como True booleano.
    tests_on = tests.get("on", tests.get(True))
    for evento in ("workflow_call", "workflow_dispatch"):
        inputs = (tests_on.get(evento) or {}).get("inputs") or {}
        assert "build_ref" in inputs, evento
        assert not inputs["build_ref"].get("required", False), evento

    # Todos los checkouts de la matriz usan el mismo ref (o github.ref por defecto).
    for job_name, job in tests["jobs"].items():
        for step in job["steps"]:
            if str(step.get("uses", "")).startswith("actions/checkout@"):
                assert step["with"]["ref"] == ref_expr, job_name

    build = _load("build.yml")
    jobs = build["jobs"]

    # El job de tests de build.yml le pasa el build_ref elegido a la matriz.
    assert jobs["tests"]["with"]["build_ref"] == ref_expr

    # release_check, build y notas hacen checkout del mismo ref que se compila.
    for job_name in ("release_check", "build", "notas"):
        checkouts = [
            s for s in jobs[job_name]["steps"]
            if str(s.get("uses", "")).startswith("actions/checkout@")
        ]
        assert checkouts, job_name
        for step in checkouts:
            assert step["with"]["ref"] == ref_expr, job_name

    # Sin input, `inputs.build_ref` está vacío y el `||` usa `github.ref` (comportamiento previo).
    assert "github.ref" in ref_expr


def test_docker_latest_solo_se_genera_desde_ref_estable():
    docker = _load("docker.yml")
    pasos = docker["jobs"]["image"]["steps"]
    meta = next(
        s for s in pasos
        if str(s.get("uses", "")).startswith("docker/metadata-action@")
    )
    tags = [line.strip() for line in meta["with"]["tags"].splitlines() if line.strip()]
    assert "type=ref,event=branch" in tags
    assert "type=sha" in tags

    latest = [line for line in tags if ",value=latest" in line]
    assert len(latest) == 1
    assert "enable=" in latest[0], "latest debe estar condicionado a una ref estable"
    condicion = latest[0].split("enable=", 1)[1].strip()
    assert condicion.startswith("${{") and condicion.endswith("}}")

    expr = condicion[3:-2].strip()
    m = re.fullmatch(r"github\.ref\s*==\s*'([^']+)'", expr)
    assert m, f"expresión enable no reconocida: {expr}"
    ref_estable = m.group(1)
    assert ref_estable == "refs/heads/main"

    for ref in (
        "refs/heads/main",
        "refs/heads/beta",
        "refs/heads/dev",
        "refs/tags/0.15.0-beta.11",
        "refs/tags/0.15.0",
    ):
        assert (ref == ref_estable) is ref.startswith("refs/heads/main"), ref


def _concurrency(workflow_name: str) -> dict:
    data = _load(workflow_name)
    concurrency = data.get("concurrency")
    if concurrency is None:
        for job in data["jobs"].values():
            if "concurrency" in job:
                concurrency = job["concurrency"]
                break
    assert isinstance(concurrency, dict), workflow_name
    return concurrency


def _evaluate_concurrency_group(expr: str, *, dispatch_tag: str = "", release_tag: str = "") -> str:
    values = {
        "inputs.tag": dispatch_tag,
        "github.event.release.tag_name": release_tag,
    }

    def replace(match):
        # Emula el operador lógico || de GitHub Actions: cadena vacía es falso.
        for atom in match.group(1).split("||"):
            key = atom.strip()
            assert key in values, f"expresión no soportada por el test: {key}"
            if values[key]:
                return values[key]
        return ""

    return re.sub(r"\$\{\{\s*(.*?)\s*\}\}", replace, expr)


def test_workflows_que_tocan_latest_json_comparten_grupo_de_concurrencia_por_tag():
    tag = "0.15.0-beta.11"
    workflows = (
        "sign-windows.yml",
        "sign-macos.yml",
        "arch-package.yml",
        "checksums.yml",
    )
    groups = {}
    for name in workflows:
        concurrency = _concurrency(name)
        assert "group" in concurrency, name
        assert concurrency.get("cancel-in-progress") is False, name
        expr = str(concurrency["group"])
        assert expr.startswith("checksums-"), f"{name}: grupo sin prefijo común: {expr}"
        assert _evaluate_concurrency_group(expr, dispatch_tag=tag) == f"checksums-{tag}", name
        assert _evaluate_concurrency_group(expr, release_tag=tag) == f"checksums-{tag}", name
        groups[name] = expr
    assert len(set(groups.values())) == 1, groups


def test_un_solo_script_de_build_en_mac_hace_tests_y_compila():
    build = (ROOT / "packaging" / "macos" / "build.sh").read_text(encoding="utf-8")
    for version in ("3.12", "3.13", "3.14", "3.15"):
        assert f'"{version}"' in build
    for version in ("20", "22", "24", "26"):
        assert f'"{version}"' in build
    assert "matriz de tests del Mac" in build
    assert "--dry-run" in build
    assert "Si un solo test falla, no compila" in build
    assert not (ROOT / "scripts" / "macos_test_matrix.sh").exists()
    assert not (ROOT / "scripts" / "ui.sh").exists()
