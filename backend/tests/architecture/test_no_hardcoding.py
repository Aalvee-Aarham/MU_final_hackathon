"""AGENTS.md / D20: the core decides from evidence, never from which dataset it is looking at.

1. The application layer imports only the domain and the stdlib (adapters are injected, never imported).
2. No string literal in domain/ or application/ (docstrings excluded) names a dataset, scenario, fixture record ID or
   a fixture commit/flag/image reference. A re-seeded fixture set with new IDs must produce the same verdicts.
"""

from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src" / "ops"
CORE = (SRC / "domain", SRC / "application")
FIXTURES = Path(__file__).resolve().parents[3] / "reference" / "official" / "fixtures"

_ID_SHAPES = re.compile(r"\b(MET|LOG|SPN|CFG|CHG|COR|INC)-[A-Z0-9]+\b|scenario-[A-Z]\b|\b(advanced|corrected|variant)/")


def _fixture_refs() -> set[str]:
    """Every commit SHA, flag, image and revision that appears in a Part II change event."""
    refs: set[str] = set()
    for path in (FIXTURES / "advanced").rglob("*.json"):
        doc = json.loads(path.read_text(encoding="utf-8"))
        for c in doc.get("change_events", []):
            refs.update(str(c[k]) for k in ("sha", "flag", "image", "revision") if c.get(k))
    for path in (FIXTURES / "corrected").glob("*.json"):
        doc = json.loads(path.read_text(encoding="utf-8"))
        refs.update(str(c["commit_sha"]) for c in doc.get("config_revisions", []) if c.get("commit_sha"))
    return {r for r in refs if r.lower() not in {"unknown", "none", "null"}}  # placeholders, not identifiers


def _literals(path: Path) -> list[tuple[int, str]]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                docstrings.add(id(first.value))
    return [
        (n.lineno, n.value)
        for n in ast.walk(tree)
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docstrings
    ]


def hardcoded(roots, refs: set[str]) -> list[str]:
    bad = []
    for root in roots:
        for path in Path(root).rglob("*.py"):
            for line, text in _literals(path):
                if _ID_SHAPES.search(text) or any(r in text for r in refs if len(r) >= 6):
                    bad.append(f"{path.name}:{line}: {text[:60]!r}")
    return bad


# Known debt, recorded rather than hidden: Stream 1's observe use cases read config and fixtures through adapters
# directly instead of receiving them (plan §5.2). The test fails on any *new* violation, and also when this entry goes
# stale, so fixing observe.py forces its removal here.
KNOWN_APPLICATION_IMPORT_DEBT = {"observe.py: ops.adapters", "observe.py: ops.adapters.fixture"}


def test_application_imports_only_domain_and_stdlib():
    bad = set()
    for path in (SRC / "application").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = (
                [a.name for a in node.names]
                if isinstance(node, ast.Import)
                else [node.module or ""]
                if isinstance(node, ast.ImportFrom) and node.level == 0
                else []
            )
            bad |= {
                f"{path.name}: {n}"
                for n in names
                if n.split(".")[0] not in sys.stdlib_module_names
                and not n.startswith(("ops.domain", "ops.application"))
            }  # same layer is fine
    assert bad - KNOWN_APPLICATION_IMPORT_DEBT == set(), "new application -> adapter import"
    assert KNOWN_APPLICATION_IMPORT_DEBT <= bad, "debt entry is stale: remove it from KNOWN_APPLICATION_IMPORT_DEBT"


def test_core_has_no_dataset_or_fixture_identifiers():
    refs = _fixture_refs()
    assert refs, "fixture references not found; the check would be vacuous"
    assert hardcoded(CORE, refs) == []


def test_identifier_check_catches_a_planted_shortcut(tmp_path):
    (tmp_path / "cheat.py").write_text(
        '"""docstring may mention MET-A4 and a41f9c2"""\nif sha == "a41f9c2":\n    pass\nX = "LOG-A1"\n',
        encoding="utf-8",
    )
    found = hardcoded([tmp_path], {"a41f9c2"})
    assert len(found) == 2 and all("cheat.py" in f for f in found)
