import pytest

from ops.adapters.paths import FIXTURES_DIR


@pytest.fixture(scope="session")
def fixtures_present():
    if not (FIXTURES_DIR / "corrected" / "scenario-A.compact.json").exists():
        pytest.skip(f"organizer fixtures missing at {FIXTURES_DIR}; see plan.md §14.7")
