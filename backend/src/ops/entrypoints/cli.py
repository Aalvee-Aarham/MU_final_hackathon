"""Operator CLI (driving adapter). Reads DATABASE_URL.

uv run python -m ops.entrypoints.cli migrate            apply backend/migrations/*.sql in order, each once
uv run python -m ops.entrypoints.cli rebuild --verify   rebuild projections from events and compare checksums
uv run python -m ops.entrypoints.cli expire-approvals   escalate approval requests past their timeout
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from ops.application import projections
from ops.domain.errors import DomainError
from ops.entrypoints import bootstrap


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="ops", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("migrate")
    rb = sub.add_parser("rebuild")
    rb.add_argument("--verify", action="store_true", help="exit 1 unless rebuilt == stored")
    sub.add_parser("expire-approvals")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "migrate":
            from ops.adapters.store.postgres import PostgresStore

            url = os.environ.get("DATABASE_URL")
            if not url:
                print("DATABASE_URL is not set", file=sys.stderr)
                return 2
            print(json.dumps({"applied": PostgresStore(url).migrate()}))
            return 0
        svc = bootstrap.get()
        if args.cmd == "rebuild":
            report = projections.verify(svc.store)
            print(json.dumps(report, indent=2))
            return 0 if (report["equal"] or not args.verify) else 1
        expired = [
            r["incident_id"]
            for r in svc.store.incidents({"status": "AWAITING_APPROVAL", "limit": 500})
            if svc.commands.expire_if_due(r["incident_id"])
        ]
        print(json.dumps({"escalated": expired}))
        return 0
    except DomainError as exc:
        print(json.dumps(exc.body()), file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
