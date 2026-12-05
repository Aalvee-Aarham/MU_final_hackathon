---
name: chabagan-slo
description: "Use when changing SLO math. Verify coverage and impact."
---

# CHA-BAGAN SLO and impact workflow

## When to Use
Use for R1/R3/R8: request exclusions, counters, burn windows, error budgets, latency, merchant/route slices, blast radius and severity.

## Procedure
1. Follow `chabagan-project`; read R01/R03/R08 and the catalog's actual implementation/test paths. Inspect current config and caller expectations rather than copying a formula into a prompt.
2. Define the measured population, reporter, units, window and clock first. Keep edge logical requests distinct from internal/retried attempts; take the union of exclusions without double-counting overlapping groups.
3. Preserve raw/eligible denominators, per-rule removal and counterfactuals. Return explicit unknown/no-data for zero denominators, gaps or unsupported coverage; never silently call missing data healthy.
4. Handle counter resets, gauge kinds, overlapping series and histogram consistency explicitly. Evaluate each long/short tier independently. Separate measured history from a labelled provisional assumption.
5. Recompute from retained observations on config changes. Keep latency independent of availability, and scope impact using actual dependency edges rather than similar service names.
6. Add failing regression cases for the changed arithmetic and its boundary, then the minimal framework-free domain change. Test adapters independently when changing normalization or population selection.

## Pitfalls
- Case IDs and expected answers belong to test oracles only, not production math. Do not edit official fixture files.
- A five-minute sample does not prove a long window. A reset or scrape gap is not zero traffic. Do not add overlapping snapshots into consumed budget.
- Existing tests are starting points, not coverage guarantees; add missing boundary assertions rather than weakening them.

## Verification
Start with `backend/tests/unit/test_slo.py`, `test_counters.py` and `test_blast_severity.py` using the backend command pattern in `docs/development/testing.md`. Run architecture tests and affected acceptance tests. Changes to live population selection also need the real adapter contract gate; fixture-only success is insufficient. Report exact numerator/denominator, coverage and measured-versus-assumed status.
