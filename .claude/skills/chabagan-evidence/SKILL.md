---
name: chabagan-evidence
description: "Use when tracing causes. Preserve real evidence and gaps."
---

# CHA-BAGAN telemetry and attribution workflow

## When to Use
Use for R2/R7/R9/R10: Collector pipelines, fixture/live adapters, normalized identities, cross-signal joins, change sources and mechanism-ranked attribution.

## Procedure
1. Follow `chabagan-project`; read R02/R07/R09/R10, the current adapter config and the catalog's source/test paths. Inspect typed ports before changing an adapter.
2. Preserve original records, exact identities, reporter, timestamps, scoped evidence IDs and query provenance. Bound each query by time, selectors, result count and adapter budget.
3. Align replay and backend query clocks explicitly. Show metrics through the real Collector receiver as well as logs/traces through OTLP; historical counter backfill alone is not collection proof.
4. Resolve joins using actual IDs and declared alias maps. Record sampling, orphan spans, missing headers, backend failures and absent signals as gaps, not negative evidence with certainty.
5. Search Git, GitOps, audit and flag sources. Rank by mechanism, affected field, caller/callee and effective timing; retain alternatives and contradictions. Never choose merely the newest change or a similarly named service.
6. Keep real-model interpretation behind `cha-bagan-guardrails` validation. If evidence does not support an exact cause, abstain or ask a targeted review question. Link every presented evidence item to a resolvable bounded query or retained source.

## Pitfalls
- A CLIENT span identifies the caller; a missing SERVER span may be sampling. Similar cache/service names are not interchangeable.
- Response code alone does not establish proxy mechanism. Source/destination series can overlap. Fixture fallback must be explicitly labelled, not claimed as live success.
- Dataset loading deletes prior demo series: inspect `infra/otel/load-dataset.sh` and confirm the local synthetic target before running it.

## Verification
Use the catalog's signal, adapter and attribution tests, then `backend/tests/contract/test_live_contract.py` with the real local stack and its expected dataset. Inspect backend query results for every affected signal. Record skips as blocked live coverage; retain source/query IDs and degraded behavior. Follow the safe setup gates in `docs/development/testing.md`.
