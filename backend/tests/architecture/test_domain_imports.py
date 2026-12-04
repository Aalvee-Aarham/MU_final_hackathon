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


def _fixture_identifiers() -> set[str]:
    """Record IDs, commit SHAs, pod names and merchant IDs, harvested from the official fixtures themselves."""
    import json
    import re

    from ops.adapters.paths import FIXTURES_DIR

    found: set[str] = set()
    pat = re.compile(
        r"^(?:[A-Z]{3}-[A-Z0-9]*\d|[0-9a-f]{7}|M-\d{4}|[a-z-]+-[0-9a-f]{9}-[a-z0-9]{5}|CHG-\d+|EMERGENCY-\d+)$"
    )

    def walk(node: object) -> None:
        if isinstance(node, dict):
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
        elif isinstance(node, str) and pat.match(node):
            found.add(node)

    for p in FIXTURES_DIR.rglob("*.json"):
        walk(json.loads(p.read_text(encoding="utf-8")))
    return found


def test_src_contains_no_fixture_identifiers(fixtures_present):
    """D20 CI grep: no record ID, SHA, pod or merchant from the fixtures appears anywhere in backend/src."""
    ids = _fixture_identifiers()
    assert len(ids) > 50  # the harvest itself works
    hits = [f"{p.relative_to(SRC)}: {i}" for p in SRC.rglob("*.py") for i in ids if i in p.read_text(encoding="utf-8")]
    assert hits == []


def test_domain_and_application_never_name_datasets():
    """Only the fixture adapter may select files; decision logic never sees scenario letters or dataset names."""
    import re

    pat = re.compile(r"(?i:scenario|corrected/|advanced/|variants/)|^[A-R]$")  # a bare uppercase letter = scenario key
    for pkg in ("domain", "application"):
        for p in (SRC / pkg).rglob("*.py"):
            tree = ast.parse(p.read_text(encoding="utf-8"))
            docs = {
                id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)
            }
            # Evidence/candidate alias prefixes ("E" -> E1, "C" -> C1) are not scenario keys; they are allowed only as
            # module constants named *_ALIAS_PREFIX, so any other bare letter still fails.
            docs |= {
                id(n.value)
                for n in tree.body
                if isinstance(n, ast.Assign)
                and isinstance(n.value, ast.Constant)
                and all(isinstance(t, ast.Name) and t.id.endswith("_ALIAS_PREFIX") for t in n.targets)
            }
            literals = [
                n.value
                for n in ast.walk(tree)
                if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs
            ]
            assert not [s for s in literals if pat.search(s)], p  # string literals in code, docstrings excluded
