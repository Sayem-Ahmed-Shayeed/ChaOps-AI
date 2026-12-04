"""The hexagonal rule: cha_bagan/core imports only the standard library and itself.

If this test fails, move the outside dependency behind a port (cha_bagan/core/ports.py) and
implement it in cha_bagan/adapters/.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest

CORE = Path(__file__).resolve().parents[2] / "cha_bagan" / "core"
MODULES = sorted(CORE.rglob("*.py"))


def outside_imports(path: Path) -> list[str]:
    bad: list[str] = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), filename=str(path))):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level > 0:
                continue  # a relative import stays inside the core package
            names = [node.module or ""]
        else:
            continue
        for name in names:
            top = name.split(".")[0]
            inside_core = name == "cha_bagan.core" or name.startswith("cha_bagan.core.")
            if not inside_core and top not in sys.stdlib_module_names:
                bad.append(f"line {node.lineno}: {name}")
    return bad


def test_the_core_has_modules() -> None:
    assert MODULES, f"no modules found in {CORE}"


@pytest.mark.parametrize("path", MODULES, ids=lambda path: path.name)
def test_core_module_imports_only_stdlib_and_core(path: Path) -> None:
    assert outside_imports(path) == []
