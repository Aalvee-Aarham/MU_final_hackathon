"""Check maintained handbook/skill links, reachability and source route inventory.

Standard-library-only, offline and read-only. Historical root plans/evidence and
immutable organizer snapshots are not recursively audited or modified. This is a
simple Markdown/link reader, not a general Markdown/YAML parser or runtime test.
"""

from __future__ import annotations

import argparse
import ast
import re
from collections import Counter
from pathlib import Path
from urllib.parse import unquote, urlsplit

REQUIRED = (
    "README.md",
    "AGENTS.md",
    "docs/README.md",
    "docs/project/sources.md",
    "docs/architecture/overview.md",
    "docs/architecture/contracts.md",
    "docs/requirements/README.md",
    "docs/development/skills.md",
    "docs/development/testing.md",
    *(f"docs/requirements/R{number:02d}.md" for number in range(1, 18)),
)
LINK = re.compile(r"!?\[[^\]]*\]\(([^\s)]+)(?:\s+\"[^\"]*\")?\)")
INLINE_CODE = re.compile(r"`([^`\s]+)`")
# Repo-relative source roots checked when they appear as inline code. Generated outputs (artifacts/, runtime/)
# are excluded because a document may legitimately name a file that a command will create.
INLINE_ROOTS = ("backend/", "frontend/", "config/", "scripts/", "infra/", "docs/", ".claude/", "tools/", "reference/")
TEMPLATE = re.compile(r"[*{}<>$|…]|xx")  # globs and placeholders such as `docs/requirements/Rxx.md`
ROUTE_ROW = re.compile(
    r"^\|\s*(GET|POST|PATCH|PUT|DELETE|OPTIONS|HEAD)\s*\|\s*`([^`]+)`\s*\|",
    re.MULTILINE,
)
METHODS = {"get", "post", "patch", "put", "delete", "options", "head"}


def prose(text: str) -> str:
    """Exclude fenced examples; preserve line positions for useful diagnostics."""
    output = []
    fence = None
    for line in text.splitlines():
        stripped = line.lstrip()
        if stripped.startswith(("```", "~~~")):
            marker = stripped[:3]
            if fence is None:
                fence = marker
            elif fence == marker:
                fence = None
            output.append("")
        else:
            output.append(line if fence is None else "")
    return "\n".join(output)


def anchors(text: str) -> set[str]:
    seen: Counter[str] = Counter()
    found = set()
    for line in prose(text).splitlines():
        match = re.match(r"^#{1,6}\s+(.+?)\s*#*\s*$", line)
        if match:
            slug = re.sub(r"[^\w\s-]", "", match[1].lower())
            slug = re.sub(r"\s", "-", slug)
            suffix = f"-{seen[slug]}" if seen[slug] else ""
            found.add(slug + suffix)
            seen[slug] += 1
    return found


def inline_paths(text: str) -> list[str]:
    """Repo paths named as inline code, minus `::symbol`/`:line` suffixes; globs and templates are skipped."""
    found = []
    for match in INLINE_CODE.finditer(text):
        token = re.sub(r":\d+(?:-\d+)?$", "", match[1].split("::", 1)[0]).rstrip(".,;:)")
        if token.startswith(INLINE_ROOTS) and not TEMPLATE.search(token):
            found.append(token)
    return found


def is_project_skill(root: Path, path: Path) -> bool:
    """Project-authored skills name repo paths; vendored skills name paths relative to their own bundle."""
    relative = path.relative_to(root).parts
    return (
        relative[:2] == (".claude", "skills")
        and len(relative) > 3
        and relative[2].startswith(("chabagan-", "cha-bagan-"))
    )


def source_routes(root: Path) -> set[tuple[str, str]]:
    """Inspect literal decorated routes without importing app/config/credentials.

    Current routers have no mount prefixes. Fail closed if that assumption changes
    rather than silently documenting an incorrect path.
    """
    result = set()
    for path in sorted((root / "backend/src/ops/entrypoints").glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                label = getattr(node.func, "id", None) or getattr(node.func, "attr", None)
                if label in {"APIRouter", "include_router"}:
                    for keyword in node.keywords:
                        if keyword.arg == "prefix" and (
                            not isinstance(keyword.value, ast.Constant) or keyword.value.value
                        ):
                            raise ValueError(f"unsupported route prefix in {path.relative_to(root)}")
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for decorator in node.decorator_list:
                if (
                    isinstance(decorator, ast.Call)
                    and isinstance(decorator.func, ast.Attribute)
                    and decorator.func.attr in METHODS
                    and decorator.args
                    and isinstance(decorator.args[0], ast.Constant)
                    and isinstance(decorator.args[0].value, str)
                ):
                    result.add((decorator.func.attr.upper(), decorator.args[0].value))
    return result


def validate(root: Path) -> list[str]:
    root = root.resolve()
    errors = []
    for relative in REQUIRED:
        if not (root / relative).is_file():
            errors.append(f"required path missing: {relative}")
    for alternate in (".agents/skills", ".hermes/skills", "docs/skills"):
        path = root / alternate
        if path.exists() or path.is_symlink():
            errors.append(f"duplicate skill location: {alternate}")
    for path in (root / "docs").glob("*.md"):
        if path.name != "README.md":
            errors.append(f"unclassified loose document: {path.relative_to(root)}")
    docs = sorted((root / "docs").rglob("*.md"))
    skills = sorted((root / ".claude/skills").rglob("*.md"))
    paths = docs + skills + [root / "README.md", root / "AGENTS.md"]
    graph: dict[Path, set[Path]] = {}
    for path in paths:
        if not path.is_file():
            continue
        if not path.resolve().is_relative_to(root):
            errors.append(f"outside repository: {path}")
            continue
        text = prose(path.read_text(encoding="utf-8"))
        edges = graph.setdefault(path.resolve(), set())
        for match in LINK.finditer(text):
            target = urlsplit(match[1])
            if target.scheme or target.netloc:
                continue  # No external requests, ever.
            resolved = (path.parent / unquote(target.path)).resolve() if target.path else path.resolve()
            owner = path.relative_to(root)
            if not resolved.is_relative_to(root):
                errors.append(f"{owner}: link outside repository: {match[1]}")
            elif not resolved.exists():
                errors.append(f"{owner}: missing link: {match[1]}")
            else:
                edges.add(resolved)
                if (
                    target.fragment
                    and resolved.suffix == ".md"
                    and unquote(target.fragment) not in anchors(resolved.read_text(encoding="utf-8"))
                ):
                    errors.append(f"{owner}: missing anchor: {match[1]}")
        checked = path.is_relative_to(root / "docs") or is_project_skill(root, path) or path.parent == root
        for token in inline_paths(text) if checked else ():
            if not ((root / token).exists() or (path.parent / token).exists()):
                errors.append(f"{path.relative_to(root)}: missing inline path: {token}")
    reachable = set()
    todo = [(root / "docs/README.md").resolve()]
    while todo:
        current = todo.pop()
        if current not in reachable:
            reachable.add(current)
            todo.extend(graph.get(current, ()))
    for path in docs:
        if path.resolve() not in reachable:
            errors.append(f"unindexed document: {path.relative_to(root)}")
    contract = root / "docs/architecture/contracts.md"
    if contract.is_file():
        rows = ROUTE_ROW.findall(prose(contract.read_text(encoding="utf-8")))
        if len(rows) != len(set(rows)):
            errors.append("duplicate documented route")
        try:
            actual = source_routes(root)
            documented = set(rows)
            if actual != documented:
                errors.append(
                    f"route inventory drift: missing={sorted(actual - documented)}, obsolete={sorted(documented - actual)}"
                )
        except (OSError, SyntaxError, ValueError) as exc:
            errors.append(str(exc))
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    root = parser.parse_args().root
    errors = validate(root)
    if errors:
        for error in errors:
            print(f"FAIL: {error}")
        return 1
    print(
        "PASS: handbook/skill links, anchors, required docs, reachability, canonical skill root and source API inventory"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
