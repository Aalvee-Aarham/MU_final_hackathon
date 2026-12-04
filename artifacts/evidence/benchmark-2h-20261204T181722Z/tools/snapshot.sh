#!/usr/bin/env bash
# Experiment tooling (benchmark-2h): content identity of the checkout. Prints hashes only; never env values.
cd "$(dirname "$0")/../../../.." || exit 1
echo "utc=$(date -u +%FT%TZ)"
echo "head=$(git rev-parse HEAD)"
echo "branch=$(git branch --show-current)"
echo "tracked_diff_sha256=$(git diff HEAD | sha256sum | cut -d' ' -f1)"
echo "tracked_diff_files=$(git diff HEAD --name-only | tr '\n' ',')"
echo "untracked_list_sha256=$(git ls-files --others --exclude-standard | sha256sum | cut -d' ' -f1)"
h() { find "$@" -type f \( -name '*.json' -o -name '*.yaml' -o -name '*.py' -o -name '*.md' \) -not -path '*/__pycache__/*' -print0 | sort -z | xargs -0 sha256sum | sha256sum | cut -d' ' -f1; }
echo "fixtures_sha256=$(h reference/official/fixtures)"
echo "labels_sha256=$(sha256sum backend/tests/eval/labels.yaml | cut -d' ' -f1)"
echo "config_sha256=$(h config)"
echo "prompts_sha256=$(h backend/src/ops/adapters/reasoning/llm/prompts)"
echo "reasoning_adapters_sha256=$(h backend/src/ops/adapters/reasoning)"
echo "domain_sha256=$(h backend/src/ops/domain)"
echo "application_sha256=$(h backend/src/ops/application)"
echo "entrypoints_sha256=$(h backend/src/ops/entrypoints)"
echo "eval_runner_sha256=$(sha256sum backend/tests/eval/run_eval.py | cut -d' ' -f1)"
