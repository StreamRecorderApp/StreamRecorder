import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture()
def data_dir(tmp_path, monkeypatch):
    """Carpeta de datos aislada: varios módulos guardan sus JSON en el directorio actual."""
    monkeypatch.chdir(tmp_path)
    return tmp_path
