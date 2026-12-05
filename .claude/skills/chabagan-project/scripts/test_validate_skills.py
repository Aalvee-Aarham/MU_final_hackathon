"""Positive and negative tests for the project skill validator; no app I/O."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from validate_skills import REQUIREMENTS, SECTIONS, frontmatter, validate


class SkillValidationTests(unittest.TestCase):
    def setUp(self):
        scratch = Path(os.environ.get("TMPDIR") or Path.home() / ".hermes/cache/scratch")
        scratch.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(prefix="chabagan-skills-", dir=scratch)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.base = self.root / ".claude/skills"
        self.skill = self.base / "chabagan-demo/SKILL.md"
        self.catalog = self.base / "chabagan-project/references/workflows.json"
        self.catalog.parent.mkdir(parents=True)
        self.skill.parent.mkdir(parents=True)
        self.text = (
            '---\nname: chabagan-demo\ndescription: "Use when testing. Check the validator."\n---\n\n'
            + "\n".join(f"## {section}\nA real procedure.\n" for section in SECTIONS)
        )
        self.skill.write_text(self.text, encoding="utf-8")
        for requirement in REQUIREMENTS:
            path = self.root / f"docs/requirements/{requirement}.md"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("Fixture requirement.\n", encoding="utf-8")
        (self.root / "sample.txt").write_text("Fixture source.\n", encoding="utf-8")
        self.data = {
            "schema_version": 1,
            "common_sources": ["sample.txt"],
            "support_files": ["sample.txt"],
            "workflows": [
                {
                    "name": "chabagan-demo",
                    "requirements": sorted(REQUIREMENTS),
                    "repo_paths": ["sample.txt"],
                    "tests": ["sample.txt"],
                }
            ],
        }
        self.save_catalog()

    def save_catalog(self):
        self.catalog.write_text(json.dumps(self.data), encoding="utf-8")

    def assert_error(self, text):
        self.assertTrue(any(text in error for error in validate(self.root)), validate(self.root))

    def test_valid_pack(self):
        self.assertEqual(validate(self.root), [])

    def test_missing_catalog_is_reported(self):
        self.catalog.unlink()
        self.assert_error("catalog:")

    def test_invalid_catalog_shape_is_reported(self):
        self.catalog.write_text("[]", encoding="utf-8")
        self.assert_error("schema_version")

    def test_frontmatter_name_must_match(self):
        self.skill.write_text(
            self.text.replace("name: chabagan-demo", "name: chabagan-wrong"),
            encoding="utf-8",
        )
        self.assert_error("name must match")

    def test_long_description_is_rejected(self):
        self.skill.write_text(self.text.replace("Use when testing. Check the validator.", "Use when " + "x" * 1025))
        self.assert_error("at most 1024")

    def test_missing_section_is_rejected(self):
        self.skill.write_text(self.text.replace("## Pitfalls", "## Removed"), encoding="utf-8")
        self.assert_error("missing section: Pitfalls")

    def test_missing_repo_path_is_rejected(self):
        self.data["workflows"][0]["repo_paths"] = ["does-not-exist.py"]
        self.save_catalog()
        self.assert_error("missing path")

    def test_escaping_repo_path_is_rejected(self):
        self.data["support_files"] = ["../outside"]
        self.save_catalog()
        self.assert_error("path escapes repository")

    def test_absolute_path_is_rejected(self):
        self.data["support_files"] = [str(self.root / "sample.txt")]
        self.save_catalog()
        self.assert_error("relative path")

    def test_broken_relative_link_is_rejected(self):
        self.skill.write_text(self.text + "\n[missing](references/missing.md)\n", encoding="utf-8")
        self.assert_error("missing path")

    def test_missing_requirement_association_is_rejected(self):
        self.data["workflows"][0]["requirements"].remove("R17")
        self.save_catalog()
        self.assert_error("uncovered requirements: R17")

    def test_unknown_requirement_is_rejected(self):
        self.data["workflows"][0]["requirements"].append("R99")
        self.save_catalog()
        self.assert_error("invalid requirements")

    def test_duplicate_catalog_entry_is_rejected(self):
        self.data["workflows"].append(self.data["workflows"][0])
        self.save_catalog()
        self.assert_error("duplicate workflow")

    def test_uncatalogued_skill_is_rejected(self):
        extra = self.base / "chabagan-extra/SKILL.md"
        extra.parent.mkdir()
        extra.write_text(self.text.replace("chabagan-demo", "chabagan-extra"), encoding="utf-8")
        self.assert_error("catalog/discovery mismatch")

    def test_duplicate_frontmatter_scalar_is_rejected(self):
        with self.assertRaises(ValueError):
            frontmatter(self.text.replace("name: chabagan-demo", "name: chabagan-demo\nname: chabagan-demo"))

    def test_folded_description_and_metadata_are_supported(self):
        fields = frontmatter(
            "---\nname: sample\ndescription: >\n  First line\n  second line\n"
            "user-invocable: false\nmetadata:\n  name: nested\n---\n"
        )
        self.assertEqual(fields, {"name": "sample", "description": "First line second line"})

    def test_alternative_skill_root_is_rejected(self):
        (self.root / "docs/skills").mkdir()
        self.assert_error("duplicate skill location")

    def test_general_library_does_not_need_project_sections(self):
        path = self.base / "general-helper/SKILL.md"
        path.parent.mkdir()
        path.write_text('---\nname: general-helper\ndescription: "General reference."\n---\n')
        self.data["library_skills"] = ["general-helper"]
        self.save_catalog()
        self.assertEqual(validate(self.root), [])

    def test_missing_general_library_skill_is_rejected(self):
        self.data["library_skills"] = ["missing-helper"]
        self.save_catalog()
        self.assert_error("catalog/discovery mismatch")

    def test_duplicate_general_library_entry_is_rejected(self):
        self.data["library_skills"] = ["chabagan-demo"]
        self.save_catalog()
        self.assert_error("duplicate library skill")

    def test_symlinked_skill_outside_repo_is_rejected(self):
        outside = self.root.parent / f"{self.root.name}-outside.md"
        outside.write_text(self.text, encoding="utf-8")
        self.addCleanup(outside.unlink)
        self.skill.unlink()
        try:
            self.skill.symlink_to(outside)
        except OSError as exc:
            self.skipTest(f"symlinks unavailable: {exc}")
        self.assert_error("skill escapes repository")


if __name__ == "__main__":
    unittest.main()
