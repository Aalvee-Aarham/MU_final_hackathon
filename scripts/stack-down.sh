#!/usr/bin/env bash
# Stop every process started by stack-up.sh, by recorded PID (LB first, stores last).
source "$(dirname "$0")/_lib.sh"
for n in traefik worker api-1 api-2 collector prometheus loki tempo; do stop "$n"; done
