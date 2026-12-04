"""Re-seed the fixtures (plan.md Stream 1 task 6): a fresh deterministic set with every record ID renamed.

    uv run --project backend python scripts/reseed.py --seed 7

1. runs the organizer generator: reference/official/tools/make_fixtures.py --seed N --out runtime/fixtures-seedN
2. renames every record ID (MET-A1, LOG-E1, SPN-E1, CFG-009, ...) consistently across all files, so no code or
   test can depend on the published IDs; the map is written to rename-map.json next to the fixtures
3. the API then serves it with ?fixtures=seedN (or CHABAGAN_FIXTURES=runtime/fixtures-seedN for every reader)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GENERATOR = ROOT / "reference" / "official" / "tools" / "make_fixtures.py"
ID = re.compile(r"^[A-Z]{3}-[A-Z0-9]+[0-9]$")  # record IDs like MET-A1, LOG-E1, CFG-009; not commit SHAs


def collect_ids(node: object, found: set[str]) -> None:
    if isinstance(node, dict):
        if isinstance(node.get("id"), str) and ID.match(node["id"]):
            found.add(node["id"])
        for v in node.values():
            collect_ids(v, found)
    elif isinstance(node, list):
        for v in node:
            collect_ids(v, found)


def rename(node: object, mapping: dict[str, str]) -> object:
    if isinstance(node, dict):
        return {k: rename(v, mapping) for k, v in node.items()}
    if isinstance(node, list):
        return [rename(v, mapping) for v in node]
    if isinstance(node, str):
        return mapping.get(node, node)
    return node


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--keep-ids", action="store_true", help="skip the rename (debugging only)")
    a = ap.parse_args()
    out = ROOT / "runtime" / f"fixtures-seed{a.seed}"
    out.mkdir(parents=True, exist_ok=True)
    subprocess.run([sys.executable, "-I", str(GENERATOR), "--seed", str(a.seed), "--out", str(out)], check=True)

    files = sorted(out.rglob("*.json"))
    docs = {p: json.loads(p.read_text(encoding="utf-8")) for p in files if p.name != "rename-map.json"}
    ids: set[str] = set()
    for d in docs.values():
        collect_ids(d, ids)
    mapping = (
        {}
        if a.keep_ids
        else {
            old: f"{old[:3]}-S{a.seed}-{hashlib.sha256(f'{a.seed}:{old}'.encode()).hexdigest()[:6].upper()}"
            for old in sorted(ids)
        }
    )
    for p, d in docs.items():
        p.write_text(json.dumps(rename(d, mapping), indent=1), encoding="utf-8")
    (out / "rename-map.json").write_text(json.dumps({"seed": a.seed, "renamed": mapping}, indent=1), encoding="utf-8")
    print(f"{out.relative_to(ROOT)}: {len(docs)} files, {len(mapping)} IDs renamed; serve with ?fixtures=seed{a.seed}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
