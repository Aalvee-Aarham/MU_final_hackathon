"""Re-seed (Stream 1 task 6): a seed-7 set with renamed IDs gives the same corrected A–E numbers."""

from __future__ import annotations

import subprocess
import sys

import pytest

from ops.adapters import config_yaml, paths
from ops.adapters.fixture import compact
from ops.domain import slo

RULES = config_yaml.exclusion_rules(config_yaml.load("slo"))


@pytest.fixture(scope="module")
def seed7(fixtures_present):
    if not (paths.RUNTIME_DIR / "fixtures-seed7" / "rename-map.json").exists():
        subprocess.run([sys.executable, str(paths.REPO_ROOT / "scripts" / "reseed.py"), "--seed", "7"], check=True)
    return paths.fixture_root("seed7")


@pytest.mark.parametrize("letter", "ABCDE")
def test_seed7_numbers_match_official(seed7, letter):
    def res(root):
        ds = compact.load(f"corrected/{letter}", root)
        r = slo.evaluate(ds.requests, RULES, 0.999, ds.edge_services)
        return r.eligible_errors, r.eligible, r.burn

    assert res(seed7) == res(paths.FIXTURES_DIR)


def test_seed7_ids_are_renamed(seed7):
    ids = {m.id for m in compact.load("corrected/A", seed7).metrics}
    official = {m.id for m in compact.load("corrected/A").metrics}
    assert ids and not ids & official
