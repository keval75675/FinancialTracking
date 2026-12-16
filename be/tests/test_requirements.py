"""
requirements.txt / requirements-dev.txt: readable by pip on every
platform (UTF-8, pinned versions) and complete - every third-party
package imported by the application is listed (casparser was missing).
"""
import ast
import re
import sys
from importlib.metadata import packages_distributions
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parent.parent
REQUIREMENTS = BACKEND / "requirements.txt"
DEV_REQUIREMENTS = BACKEND / "requirements-dev.txt"
PIN = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==([0-9][A-Za-z0-9.+!-]*)$")


def normalize(name: str) -> str:
    """PEP 503 name: RapidFuzz / python_dateutil -> rapidfuzz / python-dateutil."""
    return re.sub(r"[-_.]+", "-", name).lower()


def requirement_lines(path: Path) -> list[str]:
    return [
        line.strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]


def pinned_packages(path: Path) -> dict[str, str]:
    packages = {}
    for line in requirement_lines(path):
        if line.startswith("-r "):
            continue
        match = PIN.match(line)
        assert match, f"{path.name}: '{line}' is not pinned as name==version"
        packages[normalize(match.group(1))] = match.group(2)
    return packages


def imported_top_level_modules() -> set[str]:
    modules = set()
    for path in (BACKEND / "app").rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                modules.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                modules.add(node.module.split(".")[0])
    return modules


@pytest.mark.parametrize("path", [REQUIREMENTS, DEV_REQUIREMENTS])
def test_files_are_plain_utf8(path):
    """The old file was UTF-16 - pip on Linux / macOS cannot read it."""
    data = path.read_bytes()
    assert not data.startswith((b"\xff\xfe", b"\xfe\xff", b"\xef\xbb\xbf")), "byte order mark"
    assert b"\x00" not in data
    data.decode("utf-8")


def test_every_requirement_is_pinned_once():
    lines = [line for line in requirement_lines(REQUIREMENTS)]
    packages = pinned_packages(REQUIREMENTS)
    assert len(packages) == len(lines), "a package is listed twice"


def test_dev_requirements_include_the_app_and_pytest():
    lines = requirement_lines(DEV_REQUIREMENTS)
    assert "-r requirements.txt" in lines
    assert "pytest" in pinned_packages(DEV_REQUIREMENTS)


@pytest.mark.parametrize("package", ["casparser", "httpx", "fastapi", "sqlalchemy", "psycopg2-binary"])
def test_needed_packages_are_listed(package):
    assert package in pinned_packages(REQUIREMENTS)


def test_every_imported_package_is_listed():
    listed = set(pinned_packages(REQUIREMENTS))
    distributions = packages_distributions()
    missing = {}
    for module in sorted(imported_top_level_modules()):
        if module == "app" or module in sys.stdlib_module_names:
            continue
        names = {normalize(name) for name in distributions.get(module, [])}
        assert names, f"'{module}' is imported by the app but not installed"
        if not names & listed:
            missing[module] = sorted(names)
    assert not missing, f"imported but not in requirements.txt: {missing}"
