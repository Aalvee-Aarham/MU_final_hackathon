---
name: chabagan-operator-ui
description: "Use when changing operator UI. Exercise real endpoints."
---

# CHA-BAGAN operator interface workflow

## When to Use
Use for frontend changes to R4/R5/R6/R13/R14/R15/R17: attribution review, plans/approval, execution, verification, closure, control, platform health and history.

## Procedure
1. Follow `chabagan-project`; read `docs/architecture/operator-ui.md`, `docs/architecture/contracts.md`, relevant requirements and the catalog's real frontend/API paths. Inspect `frontend/package.json` before choosing tools.
2. Trace a screen through `frontend/src/api.ts` to its actual route, DTO, role check and lifecycle command. Coordinate contract changes; do not invent endpoints or accept a button's visibility as server authorization.
3. Use real endpoints behind the LB. Render loading, errors, unavailable/missing data, stale/degraded status, proposed/confirmed attribution and held/refused actions distinctly. No fabricated runtime cards, counts or evidence.
4. Preserve raw versus filtered denominators, cause versus symptom verification, replay-clock hold and UTC storage with Asia/Dhaka display. Label synthetic target effects separately from measured platform telemetry.
5. Human controls must support correction (including zero-candidate decline), exact-plan approval/edit/rejection, takeover, autonomy/kill switch and verified closure. Plan edits must show invalidated approvals, and errors must preserve the user's context.
6. Keep credentials server-side. Check keyboard focus, readable contrast, desktop/mobile layouts and adversarial long/empty/unknown data with the existing component conventions. Load a general design skill only when visual redesign is actually requested.

## Pitfalls
- The old planning docs proposed a features/components tree that was never built; pages live in `frontend/src/pages/`. Inspect the implementation first.
- Typecheck/build success does not prove interactions or live API wiring. Do not add a fictional frontend test/lint command absent from the manifest.
- Polling an accepted request is necessary; do not show success merely from HTTP acceptance. Independently inspect the target state and event history.

## Verification
Run `npm --prefix frontend run typecheck` and `npm --prefix frontend run build`, then affected API tests. Exercise the changed workflow in a real browser against local synthetic data, including one denied/error path; inspect requests, persisted result and displayed state. Record screenshots only as supplementary evidence, not a substitute for domain/integration assertions.
