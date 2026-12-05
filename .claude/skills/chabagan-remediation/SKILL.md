---
name: chabagan-remediation
description: "Use when changing actions. Enforce guards and human closure."
---

# CHA-BAGAN safe remediation workflow

## When to Use
Use for R4/R5/R6/R11/R12: ladder selection, guards, approval digests, command replay, simulated effects, Git PR Saga, recovery and human closure.

## Procedure
1. Follow `chabagan-project`; read R04/R05/R06/R11/R12, current policy, lifecycle, command/execution paths and existing tests. Change synthetic local targets only.
2. Describe the exact target/field/version, before/after values, scope, reversibility and required actor. Unknown evidence or reversibility blocks automatic execution.
3. Keep guard decisions in code. Evaluate recency with the injected replay clock, emergency protection, controller ownership, sync window, idempotency, blast radius, autonomy and exact approval. An approval cannot bypass a hard refusal.
4. Require dry-run, canonical payload digest and durable idempotency. Recheck policy, approval, kill switch and target preconditions immediately before the effect; fail closed on unavailable shared truth.
5. Route desired-state changes through the isolated synthetic Git PR Saga. Preserve later emergency fields, require named human review, inspect real diff/CI/receipts, and label simulated hosting/controller stages. Never auto-merge or write to the organizer repo.
6. On interrupted execution inspect external receipts before retrying. Persist each Saga step and safe compensation through the durable store; coordinate store/worker changes with `chabagan-runtime`.
7. Verify cause removed, symptom resolved and fresh-data hold independently. An action receipt is not recovery. Only an authorized human may close with current valid verification and rationale.

## Pitfalls
- Human recency is inclusive at 30:00 under the current spec; test both sides and the boundary. Do not use wall time for replay decisions.
- Editing a plan invalidates approval. Same key/different payload conflicts; same key/same payload must remain replay-safe even after lifecycle changes.
- Controller conflict differs from a deny sync window. Successful revert plus persistent symptoms must not cause an unbounded repeated revert or false closure.

## Verification
Run the catalog's guard, command, ladder, verification, Saga and plant tests; add both permitted and refused paths. Run PostgreSQL/concurrency/crash tests for durable effects on an explicitly disposable database. Read back target state and persisted receipt/events; inspect no-effect on refusal and fresh verification before human closure. Infrastructure gates and destructive-test warnings are in `docs/development/testing.md`; load `verification-before-completion` before claiming completion.
