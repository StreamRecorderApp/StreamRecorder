"""La matriz de CI debe cubrir todas las plataformas/versiones y bloquear cualquier release."""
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
