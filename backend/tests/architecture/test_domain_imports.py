"""§19: the build fails if the domain core imports anything but the stdlib (or itself)."""
from __future__ import annotations

import ast
import sys
from pathlib import Path

DOMAIN = Path(__file__).resolve().parents[2] / "src" / "ops" / "domain"
SRC = DOMAIN.parent


def violations(root: Path) -> list[str]:
    bad = []
    for path in root.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                names = [node.module or ""]
            else:
                continue  # relative imports stay inside the package
            for name in names:
                top = name.split(".")[0]
                if top not in sys.stdlib_module_names and not name.startswith("ops.domain"):
                    bad.append(f"{path.name}: {name}")
    return bad


def test_domain_imports_only_stdlib():
    assert violations(DOMAIN) == []


def test_check_catches_a_planted_violation(tmp_path):
    (tmp_path / "leak.py").write_text("import fastapi\nfrom ops.adapters import paths\n", encoding="utf-8")
    assert violations(tmp_path) == ["leak.py: fastapi", "leak.py: ops.adapters"]


def test_src_never_imports_eval_labels():
    for path in SRC.rglob("*.py"):
        assert "tests.eval" not in path.read_text(encoding="utf-8"), path
