"""Positive and refusal-path tests for maintained documentation checks."""

from __future__ import annotations

import importlib.util
import os
import tempfile
import unittest
from pathlib import Path

CHECKER = Path(__file__).resolve().parents[1] / "check_docs.py"


class DocumentationTests(unittest.TestCase):
    def setUp(self):
        self.assertTrue(CHECKER.is_file(), "documentation checker is not implemented")
        spec = importlib.util.spec_from_file_location("check_docs_under_test", CHECKER)
        assert spec is not None and spec.loader is not None
        self.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.module)
        scratch = Path(os.environ.get("TMPDIR") or Path.home() / ".hermes/cache/scratch")
        scratch.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(prefix="chabagan-docs-", dir=scratch)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        for relative in self.module.REQUIRED:
            path = self.root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("# Reference\n", encoding="utf-8")
        self.index = self.root / "docs/README.md"
        links = []
        for path in sorted((self.root / "docs").rglob("*.md")):
            if path != self.index:
                links.append(f"[page]({path.relative_to(self.root / 'docs').as_posix()})")
        self.index.write_text("# Handbook\n" + "\n".join(links) + "\n", encoding="utf-8")
        self.api = self.root / "backend/src/ops/entrypoints/api.py"
        self.api.parent.mkdir(parents=True)
        self.api.write_text('@app.get("/healthz")\ndef healthz():\n    pass\n', encoding="utf-8")
        self.contract = self.root / "docs/architecture/contracts.md"
        self.contract.write_text("# API\n\n| GET | `/healthz` | Liveness |\n", encoding="utf-8")

    def write(self, relative, text):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def append(self, path, text):
        path.write_text(path.read_text(encoding="utf-8") + text, encoding="utf-8")

    def errors(self):
        return self.module.validate(self.root)

    def assert_error(self, text):
        errors = self.errors()
        self.assertTrue(any(text in error for error in errors), errors)

    def test_complete_handbook(self):
        self.assertEqual(self.errors(), [])

    def test_missing_required_page(self):
        (self.root / "docs/requirements/R17.md").unlink()
        self.assert_error("required path missing")

    def test_missing_link_target(self):
        self.append(self.index, "\n[missing](not-here.md)\n")
        self.assert_error("missing link")

    def test_invalid_anchor(self):
        self.append(self.index, "\n[section](architecture/contracts.md#not-present)\n")
        self.assert_error("missing anchor")

    def test_existing_anchor(self):
        self.append(self.index, "\n[section](architecture/contracts.md#api)\n")
        self.assertEqual(self.errors(), [])

    def test_code_fence_example_links_are_ignored(self):
        self.append(self.index, "\n```markdown\n[example](not-a-real-file.md)\n```\n")
        self.assertEqual(self.errors(), [])

    def test_external_links_are_not_requested(self):
        self.append(self.index, "\n[external](https://example.invalid/no-network)\n")
        self.assertEqual(self.errors(), [])

    def test_root_entrypoint_links_are_checked(self):
        self.write("AGENTS.md", "# Rules\n[bad](docs/removed.md)\n")
        self.assert_error("missing link")

    def test_inline_repo_doc_paths_are_checked(self):
        self.append(self.index, "\nRead `docs/architecture/absent.md`.\n")
        self.assert_error("missing inline path")

    def test_unindexed_document(self):
        self.write("docs/project/orphan.md", "# Orphan\n")
        self.assert_error("unindexed document")

    def test_loose_top_level_document_is_rejected(self):
        self.write("docs/00-SOURCE-OF-TRUTH.md", "# Legacy source\n")
        self.append(self.index, "\n[legacy](00-SOURCE-OF-TRUTH.md)\n")
        self.assert_error("unclassified loose document")

    def test_inline_repo_source_path_is_checked(self):
        self.append(self.index, "\nSee `backend/src/ops/missing.py`.\n")
        self.assert_error("missing inline path")

    def test_inline_path_with_symbol_suffix_and_glob_is_accepted(self):
        self.append(
            self.index,
            "\nSee `backend/src/ops/entrypoints/api.py::healthz`, `backend/tests/test_*.py` and `docs/requirements/Rxx.md`.\n",
        )
        self.assertEqual(self.errors(), [])

    def test_project_skill_inline_paths_are_checked(self):
        self.write(".claude/skills/chabagan-demo/SKILL.md", "# Demo\nRun `scripts/absent.sh`.\n")
        self.assert_error("missing inline path")

    def test_vendor_skill_relative_paths_are_not_repo_checked(self):
        self.write(".claude/skills/vendor/SKILL.md", "# Vendor\nRun `scripts/with_server.py`.\n")
        self.assertEqual(self.errors(), [])

    def test_new_route_requires_documentation(self):
        self.append(self.api, '\n@app.post("/new")\ndef added():\n    pass\n')
        self.assert_error("route inventory drift")

    def test_removed_route_is_detected(self):
        self.append(self.contract, "| POST | `/old` | Removed |\n")
        self.assert_error("route inventory drift")

    def test_duplicate_documented_route_is_rejected(self):
        self.append(self.contract, "| GET | `/healthz` | Duplicate |\n")
        self.assert_error("duplicate documented route")

    def test_path_escape_is_rejected(self):
        self.append(self.index, "\n[escape](../../../outside.md)\n")
        self.assert_error("outside repository")

    def test_duplicate_skill_tree_is_rejected(self):
        (self.root / "docs/skills").mkdir()
        self.assert_error("duplicate skill location")

    def test_unhandled_router_prefix_fails_closed(self):
        self.write(
            "backend/src/ops/entrypoints/routes.py",
            'router = APIRouter(prefix="/prefix")\n@router.get("/x")\ndef x():\n    pass\n',
        )
        self.assert_error("unsupported route prefix")


if __name__ == "__main__":
    unittest.main()
