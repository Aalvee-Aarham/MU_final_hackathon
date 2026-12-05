import os
import tempfile

import pytest

from ops.adapters.paths import FIXTURES_DIR

# Tests are hermetic: the worker's pipeline uses the deterministic rules adapter, never a paid provider.
# Real-model runs are the CLI `llm-smoke` / `attribute --adapter llm` and the live app, recorded as evidence.
os.environ["CHABAGAN_REASONING"] = "rules"
# The demo .env (LLM keys, the demo DATABASE_URL) is never loaded by tests: DB tests use an explicit DATABASE_URL.
os.environ["CHABAGAN_NO_DOTENV"] = "1"
# Scenarios saved from the UI (runtime/scenarios) are operator state, not test input: start from an empty directory.
os.environ.setdefault("CHABAGAN_SCENARIOS", tempfile.mkdtemp(prefix="cha-scenarios-"))


@pytest.fixture(scope="session")
def fixtures_present():
    if not (FIXTURES_DIR / "corrected" / "scenario-A.compact.json").exists():
        pytest.skip(f"organizer fixtures missing at {FIXTURES_DIR}; see plan.md §14.7")
