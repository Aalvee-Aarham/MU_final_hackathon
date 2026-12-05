"""Validate this repo's skill convention, catalog paths and Markdown links.

Uses only the standard library and reads name/description scalar frontmatter.
This is not a general YAML/Agent Skills parser,
application acceptance test, secret scanner or proof of skill-following behavior.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

REQUIREMENTS = {f"R{number:02d}" for number in range(1, 18)}
SECTIONS = ("When to Use", "Procedure", "Pitfalls", "Verification")
NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
LINK = re.compile(r"\[[^\]]*\]\(([^)]+)\)")


def frontmatter(text: str) -> dict[str, str]:
    """Read required scalar fields, accepting folded text and other metadata.

    This limited index reader does not validate arbitrary nested YAML values.
    """
    lines = text.splitlines()
    if not lines or lines[0] != "---" or "---" not in lines[1:]:
        raise ValueError("missing frontmatter delimiters")
    result = {}
    header = lines[1 : lines[1:].index("---") + 1]
    for index, line in enumerate(header):
        if not line or line[0].isspace() or line.startswith("#"):
            continue
        key, separator, value = line.partition(":")
        if key not in {"name", "description"}:
            continue
        if not separator or key in result:
            raise ValueError("frontmatter must contain unique name/description scalars")
        value = value.strip()
        if value in {">", ">-", "|", "|-"}:
            parts = []
            for following in header[index + 1 :]:
                if following and not following[0].isspace():
                    break
                parts.append(following.strip())
            value = " ".join(parts).strip()
        elif value.startswith('"'):
            value = json.loads(value)
        elif value.startswith("'") and value.endswith("'"):
            value = value[1:-1].replace("''", "'")
        if not isinstance(value, str) or not value:
            raise ValueError(f"empty or non-string {key}")
        result[key] = value
    if set(result) != {"name", "description"}:
        raise ValueError("name and description are required")
    return result


def validate(root: Path) -> list[str]:
    """Return all discovered structural errors without reading application secrets."""
    root = root.resolve()
    base = root / ".claude/skills"
    errors: list[str] = []
    for alternate in (".agents/skills", ".hermes/skills", "docs/skills"):
        path = root / alternate
        if path.exists() or path.is_symlink():
            errors.append(f"duplicate skill location: {alternate}; use .claude/skills only")

    def check_path(value: object, owner: str, anchor: Path = root) -> None:
        if not isinstance(value, str) or not value or Path(value).is_absolute():
            errors.append(f"{owner}: expected a nonempty relative path")
            return
        target = (anchor / value).resolve()
        if not target.is_relative_to(root):
            errors.append(f"{owner}: path escapes repository: {value}")
        elif not target.exists():
            errors.append(f"{owner}: missing path: {value}")

    catalog_path = base / "chabagan-project/references/workflows.json"
    try:
        catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return [f"catalog: {exc}"]
    if not isinstance(catalog, dict) or catalog.get("schema_version") != 1:
        return ["catalog: expected object with schema_version 1"]
    workflows = catalog.get("workflows")
    if not isinstance(workflows, list) or not workflows:
        return ["catalog: nonempty workflows list required"]

    expected: set[str] = set()
    coverage: set[str] = set()
    for entry in workflows:
        if not isinstance(entry, dict) or not isinstance(entry.get("name"), str):
            errors.append("catalog: invalid workflow record")
            continue
        name = entry["name"]
        if not NAME.fullmatch(name):
            errors.append(f"catalog: invalid workflow name: {name}")
            continue
        if name in expected:
            errors.append(f"catalog: duplicate workflow: {name}")
        expected.add(name)
        requirements = entry.get("requirements")
        if (
            not isinstance(requirements, list)
            or not requirements
            or any(not isinstance(req, str) or req not in REQUIREMENTS for req in requirements)
        ):
            errors.append(f"{name}: invalid requirements")
        else:
            coverage.update(requirements)
            for requirement in requirements:
                check_path(f"docs/requirements/{requirement}.md", name)
        for key in ("repo_paths", "tests"):
            values = entry.get(key)
            if not isinstance(values, list) or not values:
                errors.append(f"{name}: nonempty {key} required")
            else:
                for value in values:
                    check_path(value, name)
    if missing := REQUIREMENTS - coverage:
        errors.append(f"catalog: uncovered requirements: {', '.join(sorted(missing))}")
    project_names = expected.copy()
    library = catalog.get("library_skills", [])
    if not isinstance(library, list) or any(not isinstance(n, str) or not NAME.fullmatch(n) for n in library):
        errors.append("catalog: invalid library_skills")
    else:
        if len(library) != len(set(library)) or expected.intersection(library):
            errors.append("catalog: duplicate library skill")
        expected.update(library)
    for key in ("common_sources", "support_files"):
        values = catalog.get(key)
        if not isinstance(values, list) or not values:
            errors.append(f"catalog: nonempty {key} required")
        else:
            for value in values:
                check_path(value, key)

    paths = sorted(base.rglob("SKILL.md"))
    found = {path.parent.name for path in paths}
    if found != expected or len(paths) != len(found):
        errors.append(
            f"catalog/discovery mismatch: missing={sorted(expected - found)}, extra={sorted(found - expected)}"
        )
    for path in paths:
        owner = path.relative_to(root).as_posix()
        if not path.resolve().is_relative_to(root):
            errors.append(f"{owner}: skill escapes repository")
            continue
        try:
            text = path.read_text(encoding="utf-8")
            fields = frontmatter(text)
        except (OSError, ValueError) as exc:
            errors.append(f"{owner}: {exc}")
            continue
        if fields["name"] != path.parent.name:
            errors.append(f"{owner}: frontmatter name must match directory")
        if len(fields["description"]) > 1024:
            errors.append(f"{owner}: description must be at most 1024 characters")
        for section in SECTIONS if fields["name"] in project_names else ():
            if f"## {section}" not in text.splitlines():
                errors.append(f"{owner}: missing section: {section}")
        for target in LINK.findall(text):
            if not re.match(r"[a-zA-Z][a-zA-Z0-9+.-]*:", target) and not target.startswith("#"):
                check_path(target.split("#", 1)[0], owner, path.parent)
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[4])
    root = parser.parse_args().root
    errors = validate(root)
    if errors:
        for error in errors:
            print(f"FAIL: {error}")
        return 1
    print("PASS: project skill frontmatter, sections, catalog, requirement associations, paths and links")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
