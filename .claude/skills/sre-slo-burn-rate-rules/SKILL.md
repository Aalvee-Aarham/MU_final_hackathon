---
name: sre-slo-burn-rate-rules
description: "Author and validate local SLO rule files; never deploy them."
---

# SLO burn-rate rule authoring

Local adaptation of the upstream rule-authoring workflow. The unbundled generator/sibling dependencies have been replaced by this repo's real exporter. Follow [SLO workflow](../chabagan-slo/SKILL.md) and [safety gates](../sre-safety-gates/SKILL.md); do not use this as active-incident remediation.

1. Read `config/slo.yaml`, `backend/src/ops/adapters/rules_export.py` and its tests. Establish eligible bad/all populations, exact labels, objective, period and coverage; do not substitute a generic 5xx ratio for corrected exclusions.
2. With an already approved running local demo, read `GET /export/rules?kind=prometheus` or `kind=openslo`; retain the returned effective config version and YAML. To avoid starting services for file work, exercise the pure exporter via its existing unit tests.
3. Do not assume `sre-prometheus-grafana` or a generator/test YAML from another pack is installed. Author any extra fixture locally and declare the prerequisite if unavailable.
4. Validate exported YAML and, when the pinned `promtool` is installed, run `promtool check rules <rule-file>` and `promtool test rules <test-file>`. Do not claim either ran merely because Python exporter tests passed.
5. Cover healthy, each independent long/short tier, counter reset, missing/zero population and insufficient long history. Maximum burn is `1 / (1 - objective)` for an objective strictly between zero and one; compare each threshold to that bound. A 99% objective can reach 100x, so 14.4x is possible.
6. Report the rule/test files, actual command results, unavailable gates and routing/inhibition assumptions. Stop at files: never reload/deploy a live server, push Git changes or send alerts under this workflow.

See [testing](../../../docs/development/testing.md) and [current source semantics](../../../docs/project/sources.md). Generic examples do not override measured-versus-assumed coverage or project policy.
