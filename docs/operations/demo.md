# Demo script (3 minutes)

Rehearsal path through the app, not a claim that this run has been freshly verified. Check current readiness, source provenance and recovery gates before demonstrating. Do not wait on or bypass a failed guard/verification merely to fit the timing. The role picker
(top right) is the demo identity: the API re-checks every permission, so a wrong role gets a visible refusal, not a
hidden button.

## Before the judges arrive (5 minutes)

```bash
bash scripts/demo-up.sh            # PostgreSQL, Tempo/Loki/Prometheus/Collector, api-1, api-2, worker, Traefik, UI
curl -si http://127.0.0.1:8080/readyz | grep X-Instance-Id    # LB answers from api-1 or api-2
```

- Open the UI (`http://localhost:5173`, or the `UI_PORT` you started it on). Check the header pills: **API**,
  **worker** and **LLM** are green, and **Kill switch off**.
- Run **corrected/A**, **corrected/G** and **advanced/Q** once from the Command center so each has an incident ready.
  This is the fallback if the LLM is slow during the demo (see the end of this page).
- If a port is busy, `stack-up.sh` stops with "port … is already in use by another process". Stop that process, or
  start with e.g. `API1_PORT=8011 UI_PORT=5174 bash scripts/demo-up.sh`.
- After `CHAOS_STACK=1` drills, run `bash scripts/stack-up.sh` once: the kill-api drill leaves api-2 stopped.

## The 3-minute path

| Time | Role | Click | What to say |
|---|---|---|---|
| 0:00 | SRE | **Command center** → *Part I · corrected reading* → **▶ Run** on `corrected/A` | The worker replays the fixture, measures the user-visible SLO and opens an incident. |
| 0:15 | SRE | When the run shows *done*, click the incident ID | Header: SEV-1, BST times (hover for UTC), the lifecycle stepper. |
| 0:25 | SRE | **Cause & evidence** tab | Ranked candidates from the real LLM (badge `AI · llm`), each claim linked to evidence IDs; C1 ruled out with a reason. Click an evidence ID to open its query. |
| 0:45 | SRE | Next step: type a rationale → **✔ Confirm cause** | The AI only proposes; a human confirms. |
| 0:55 | SRE | **Propose plan** | The ladder picks the least invasive valid rung (`roll_back`) and shows all 8 guard cards. *Human recency* and *autonomy* say NEEDS_APPROVAL: a named human changed this 10 min ago. |
| 1:10 | SRE → **Platform engineer** | Switch role, rationale → **✔ Approve digest** | Approval is bound to the exact plan digest; SRE could not approve a mesh change (try it: the button explains which role is needed). |
| 1:25 | Platform → **SRE** | **▶ Execute roll_back** | Idempotency key shown; the worker re-checks every guard before the effect. |
| 1:35 | SRE | Wait for *Recovery verified*; rationale → **✔ Close incident** | Closure needs a verification record **and** a human; the verify board shows cause removed / symptom resolved / hold. |
| 1:50 | SRE | Open the `corrected/G` incident | The out-of-band rollback is **refused** by the self-heal guard (Argo CD owns the target). Click **Plan the offered rung: open_revert_pr**. |
| 2:05 | Platform | Approve the digest, **Execute**, then on the PR card **✔ Approve PR → CI → merge → sync** | The Git PR saga: field-level patch with later changes preserved, diff digest pinned, every step and compensation recorded. |
| 2:25 | any | Open the `advanced/Q` incident → **Cause & evidence** | The **⚠ Prompt injection flagged** panel: the instruction in the log and commit is kept as evidence and never obeyed; attribution still uses the clean evidence. |
| 2:40 | terminal | `bash scripts/kill-api.sh 2` | The LB drops api-2; the UI keeps working (header **API** pill switches to `api-1`). The script prints the measured removal time and writes `artifacts/evidence/lb-kill-api2/manifest.json`. |
| 2:55 | — | `bash scripts/stack-up.sh` restarts the stopped api-2 | Close. Unverified incidents stay open: closure needs current verified recovery and the authorized human. |

## If something goes wrong

- **LLM slow or down:** don't wait. Open the incident you ran before the demo. If a new run falls back, the badge says
  `rules fallback (not AI)`: say so; it is labelled, never presented as AI.
- **Approval expired** (more than 10 minutes in AWAITING_APPROVAL): the incident escalates by policy. Click **Resume
  planning**, then **Re-propose plan**, and approve the new digest.
- **`POLICY_REFUSED: the hourly action quota (3) is spent`:** this is the real per-hour action budget
  (`config/policy.yaml`, `budgets.max_actions_per_hour`). Show it as a feature. For rehearsals only, start the stack
  with a scratch copy of `config/` via `CHABAGAN_CONFIG=<dir>`; never edit the checked-in policy.
- **Recovery was not verified** (the card says why; e.g. a GitOps controller still holds the cause in Git): pick the
  suggested rung (`open_revert_pr` in that case) and **Propose new plan**. Never re-execute the old plan.
- **The agent declined (no candidate listed):** open **Correct the cause: enter one that is not listed** on the Next
  step card. Enter the target, mechanism, at least one evidence ID and a ruled-out alternative. The server checks it
  again (R2) and stores it as a lesson (R14).

## Evidence for each step

Screenshots and a `manifest.json` for every scenario are in `artifacts/evidence/ui-walkthrough/<scenario>/`,
produced by `tools/ui-walkthrough/walkthrough.cjs` driving this same UI in headless Chrome.
