"""What a release needs to agree on: one version everywhere and every dependency declared."""

from __future__ import annotations

import ast
import re
import sys
import tomllib
from pathlib import Path

from config.settings import APP_VERSION

ROOT = Path(__file__).resolve().parent.parent
PROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
# Import name -> package name, where they differ.
PACKAGES = {
    "docx": "python-docx",
    "PIL": "pillow",
    "piper": "piper-tts",
    "pynvml": "nvidia-ml-py",
    "markdown_it": "markdown-it-py",
    "sqlalchemy": "SQLAlchemy",
    "shiboken6": "PySide6",
}


def _names(requirements: list[str]) -> set[str]:
    return {re.split(r"[<>=~!\s\[;]", line, maxsplit=1)[0].lower().replace("_", "-") for line in requirements}


def test_the_version_is_the_same_everywhere() -> None:
    assert PROJECT["version"] == APP_VERSION
    installer = (ROOT / "packaging" / "installer.iss").read_text(encoding="utf-8")
    assert f'#define AppVersion "{APP_VERSION}"' in installer


def test_every_imported_package_is_declared() -> None:
    declared = _names(PROJECT["dependencies"]).union(*map(_names, PROJECT["optional-dependencies"].values()))
    ours = {path.name for path in ROOT.iterdir() if path.is_dir()} | {"main"}
    missing = set()
    for folder in ("ai", "config", "core", "interface", "knowledge", "localization", "memory", "monitoring", "tools"):
        for source in (ROOT / folder).rglob("*.py"):
            for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
                names = [a.name for a in node.names] if isinstance(node, ast.Import) else []
                if isinstance(node, ast.ImportFrom) and node.module and not node.level:
                    names = [node.module]
                for top in {name.split(".")[0] for name in names} - ours - sys.stdlib_module_names:
                    package = PACKAGES.get(top, top).lower().replace("_", "-")
                    if package not in declared:
                        missing.add(f"{package} ({source.relative_to(ROOT).as_posix()})")
    assert not missing


def test_requirements_txt_matches_the_core_dependencies() -> None:
    lines = (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
    listed = _names([line for line in lines if line.strip() and not line.startswith("#")])
    assert listed - {"nvidia-ml-py"} == _names(PROJECT["dependencies"])


def test_the_build_recipe_is_in_the_repository() -> None:
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert (ROOT / "packaging" / "bardo.spec").is_file() and "!packaging/bardo.spec" in ignored
