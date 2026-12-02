"""Static architecture guard (standard section 9, ticket 164).

Reads source files only: no Postgres, Redis or network. Known violations are listed in
``tests/architecture_baseline.txt`` (one ``rule file`` per line). The test fails on a new
violation AND on a baseline line that is no longer a violation, so the list only shrinks.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "app_base"
MODULES = APP / "modules"
BASELINE = Path(__file__).with_name("architecture_baseline.txt")

MAX_LINES = 800
LAYERS_FORBIDDEN = {"infra", "presentation"}
FRAMEWORK_ROOTS = {"fastapi", "starlette", "sqlalchemy", "redis", "httpx", "requests", "pydantic_settings"}
REDIS_ALLOWED = {
    "app_base/core/redis.py",
    "app_base/core/lifespan.py",
}
REDIS_ALLOWED_PREFIXES = ("app_base/modules/events/infra/",)


def _rel(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def _py_files() -> list[Path]:
    return sorted(p for p in APP.rglob("*.py") if "__pycache__" not in p.parts)


def _imports(path: Path) -> list[tuple[str, int]]:
    """Return (dotted module, relative level) for every import statement."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: list[tuple[str, int]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.extend((alias.name, 0) for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level and not base:
                found.extend((alias.name, node.level) for alias in node.names)
            else:
                found.append((base, node.level))
    return found


def _is_layer_file(path: Path, single: str, folder: str) -> bool:
    parts = path.relative_to(MODULES).parts if MODULES in path.parents else ()
    if not parts:
        return False
    return parts[-1] == single or folder in parts[1:-1]


def _domain_violations() -> set[str]:
    out: set[str] = set()
    for path in _py_files():
        if not _is_layer_file(path, "domain.py", "domain"):
            continue
        for module, level in _imports(path):
            root = module.split(".")[0]
            is_settings = module == "app_base.core.settings" or module.startswith("app_base.core.settings.")
            if level == 0 and (root in FRAMEWORK_ROOTS or is_settings):
                out.add(f"domain-imports-framework {_rel(path)}")
    return out


def _application_violations() -> set[str]:
    out: set[str] = set()
    for path in _py_files():
        if not _is_layer_file(path, "application.py", "application"):
            continue
        for module, level in _imports(path):
            segments = module.split(".")
            relative_hit = level > 0 and segments[0] in LAYERS_FORBIDDEN
            absolute_hit = (
                level == 0 and module.startswith("app_base.modules.") and any(x in LAYERS_FORBIDDEN for x in segments)
            )
            if relative_hit or absolute_hit:
                out.add(f"application-imports-infra-or-presentation {_rel(path)}")
    return out


def _redis_violations() -> set[str]:
    out: set[str] = set()
    for path in _py_files():
        rel = _rel(path)
        if rel in REDIS_ALLOWED or rel.startswith(REDIS_ALLOWED_PREFIXES):
            continue
        if any(level == 0 and module.split(".")[0] == "redis" for module, level in _imports(path)):
            out.add(f"redis-outside-allowed-files {rel}")
    return out


def _size_violations() -> set[str]:
    return {
        f"file-over-{MAX_LINES}-lines {_rel(p)}"
        for p in _py_files()
        if len(p.read_text(encoding="utf-8").splitlines()) > MAX_LINES
    }


def _not_layered_violations() -> set[str]:
    return {
        f"module-not-layered {_rel(d)}"
        for d in sorted(MODULES.iterdir())
        if d.is_dir() and d.name != "__pycache__" and not (d / "infra").is_dir()
    }


def _current_violations() -> set[str]:
    return (
        _domain_violations()
        | _application_violations()
        | _redis_violations()
        | _size_violations()
        | _not_layered_violations()
    )


def _baseline() -> set[str]:
    lines = (line.strip() for line in BASELINE.read_text(encoding="utf-8").splitlines())
    return {line for line in lines if line and not line.startswith("#")}


def test_no_new_architecture_violation() -> None:
    new = sorted(_current_violations() - _baseline())
    message = "New architecture violation(s) (standard section 9). Fix the code, do not baseline:\n"
    assert not new, message + "\n".join(new)


def test_baseline_has_no_stale_line() -> None:
    stale = sorted(_baseline() - _current_violations())
    message = "Baseline line(s) no longer violations. Remove them from tests/architecture_baseline.txt:\n"
    assert not stale, message + "\n".join(stale)
