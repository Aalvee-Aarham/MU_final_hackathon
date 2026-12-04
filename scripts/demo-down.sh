#!/usr/bin/env bash
# Stop everything demo-up.sh started (UI, stack, demo PostgreSQL). Data in runtime/ is kept.
source "$(dirname "$0")/_lib.sh"
stop ui
bash "$ROOT/scripts/stack-down.sh"
bash "$ROOT/scripts/pg-local.sh" stop || true
