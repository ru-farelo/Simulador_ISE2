"""La versión vive en tres sitios y el workflow de release los compara con la
etiqueta. Este test falla en el CI si alguien sube uno y olvida los otros."""

import json
import tomllib
from pathlib import Path

from app import __version__

ROOT = Path(__file__).resolve().parents[2]


def test_app_version_matches_pyproject():
    pyproject = tomllib.loads((ROOT / "backend" / "pyproject.toml").read_text(encoding="utf-8"))

    assert __version__ == pyproject["project"]["version"]


def test_frontend_version_matches_backend():
    package = json.loads((ROOT / "frontend" / "package.json").read_text(encoding="utf-8"))

    assert package["version"] == __version__
