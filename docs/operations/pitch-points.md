# CHA-BAGAN Ops AI: problems solved, why use it, novelty

Every number was measured on our running stack (dev laptop, 2026-12-05) and has an evidence file in
`artifacts/evidence/` or a line in `PROGRESS.md`.

## 1. Real-world problems we solve

### Finding the cause

| Problem on a real on-call night | What CHA-BAGAN does |
|---|---|
| **Slow diagnosis.** Evidence is spread across metrics, logs, traces and deploy history in different tools. | One investigation pulls all four, correlates them, and returns ranked causes. Every claim links to an evidence ID you can click and re-query. |
| **"What changed?"** Most outages follow a change, but changes live in Git, GitOps, feature flags and audit logs. | Changes from all sources are joined to the incident timeline and attributed down to the exact field (for example a canary label or a pool size). |
| **Alert noise.** Pages fire on CPU spikes nobody feels. | Pages only on user-visible SLO burn with dual-window burn-rate math. Normal data opens no incident. Severity separates real user impact (SEV-1) from a single bad pod or canary (SEV-2). |
| **Missing data looks healthy.** A dashboard shows 0 errors because the collector is down. | No data is shown as *unknown*, never as zero. Error-budget values that can't be computed are `null`. |
| **A second hidden fault.** The team fixes one cause and misses another. | A second-fault check asks whether the confirmed cause explains every failing service on the call graph. Leftovers are flagged for a human. On 27 datasets: 0 false alarms. |
| **Timezone confusion during incidents.** | Stored in UTC, shown in local time (BST), with UTC on hover. Replay time is kept separate from real time. |

### Fixing it safely

| Problem | What CHA-BAGAN does |
|---|---|
| **The fix makes it worse.** Someone restarts everything when a rollback of one field would do. | A remediation ladder picks the **least invasive** fix that fits the cause, then runs it past **9 safety guards** in code. |
| **Stepping on a teammate.** Someone changed this object 10 minutes ago and is still working on it. | The *human recency* guard sees it and requires approval. |
| **GitOps undoes your fix.** You roll back by hand, then Argo CD syncs the bad config back from Git. | The self-heal guard refuses the manual rollback and offers a **revert PR** instead: a field-level patch that keeps later changes, then approve, CI, merge, sync. "Synced" is recorded only when Argo CD reports that exact commit. |
| **The wrong person approves, or approves something different.** | Role-based approval, bound to a **digest of the exact plan**. Change one byte and the approval no longer applies. |
| **"It returned 200, so it's fixed."** | Verification checks three things separately: the cause is gone, users recovered, and recovery holds. Execution success is not counted as recovery. |
| **Nobody remembers why it was closed.** | Only a human can close, with a rationale and a verification record. Reopening keeps the old closure. |
| **Postmortems take days.** | A blameless postmortem draft is built from the event log. Unknowns are marked `[TBD]`, and e-mail addresses are redacted. |
| **Audits in regulated industries (payments).** | Event-sourced: every agent step, human decision and correction is an append-only event. The whole investigation can be replayed. |

### Trusting the AI

| Problem | What CHA-BAGAN does |
|---|---|
| **Hallucinated causes.** | Strict output schema, every claim must cite real evidence, five validation layers in code, and a human confirms. |
| **Prompt injection hidden in logs or commit messages.** | It is flagged and kept as evidence, but never obeyed. Fault drill: 9 malicious model outputs, 9 refused, 0 actions. |
| **Runaway agents and LLM bills.** | Hard per-incident budget: 12 steps, 30 tool calls, 60k tokens, 40 telemetry queries, 5 minutes. Repeating the same plan is stopped. |
| **"Is this answer from the AI or a script?"** | Every result is labelled. If the LLM is down, a rules engine answers, labelled *not AI*, and nothing executes. |
| **Emergency stop.** | The kill switch cancels an in-flight model call in **0.71 s** and throws the answer away. |
| **The AI learns nothing from corrections.** | A human correction is re-validated and stored as a lesson for future incidents. |
| **Adoption risk: nobody will turn this on in production day one.** | **Shadow mode.** The agent investigates real incidents and proposes, but a guard refuses every effect. A report scores it against what the humans actually did. |

## 2. Common engineering problems (load, concurrency, failure)

| Problem | How we handle it | Measured |
|---|---|---|
| **Single point of failure** | Two stateless API instances behind a Traefik load balancer with active `/readyz` health checks every 2 s. All state lives in PostgreSQL, not in process memory. | Killed api-2: removed in **1.4 s**, UI kept working. Rolling restart of both APIs and the worker: the load balancer stayed 200. |
| **Rate limiting** | Load balancer: at most 100 in flight, then 50 req/s per client IP (burst 100). Excess gets 429 immediately. | 600-request flood from one client: **350 served, 250 fast 429s**, normal traffic 200 right after. |
| **Overload / too many concurrent requests** | Each API rejects only the *excess* above 64 in flight with 503 + `Retry-After: 1`. Health checks are exempt, so a busy server isn't marked dead. | 200-connection flood: 250 served, 149 × 503. (uvicorn's built-in limit rejected *all* requests in a burst, so we replaced it.) |
| **Order of protection matters** | In-flight cap runs *before* the rate limiter, so a flood is shed fast instead of queueing. | First version queued every request for ~12 s; we measured it and swapped the order. |
| **Duplicate clicks, double execution** | Every write needs an idempotency key, enforced by a database constraint. | Same key sent to both APIs at the same moment: **1 outbox row, 1 effect**. |
| **Work lost between "approved" and "done"** | Transactional outbox: the decision and the job commit in one transaction. | — |
| **Multiple workers, no double-claim** | Workers claim jobs with `FOR UPDATE SKIP LOCKED` and a 30 s lease. More workers = more throughput. | — |
| **Worker crash mid-action** | Expired lease → another worker reclaims, checks by idempotency key whether the effect already happened, then acts or finalises. | Crash **before** effect: applied once. Crash **after** effect: found the receipt, **not** re-applied. |
| **Caching** | PostgreSQL connection pool per process. Config files cached until the file changes, returned as copies. | `/readyz` 41 → **3 ms**, 59 → **187 req/s** per instance. `/datasets` 440 → **5 ms**, `/slo` 162 → 30 ms. |
| **Stale cache in safety decisions** | Never cached: kill switch, shadow mode, approvals, config versions, anything a guard reads. | — |
| **A slow dependency takes everything down** | Every outbound call (LLM, Prometheus, Loki, Tempo, Git) has a timeout, a 3-state circuit breaker, a concurrency bulkhead and a retry budget. | — |
| **Retries that double-apply** | No retries on permanent errors or on side effects with an unknown outcome. The load balancer has no retry middleware, so POSTs are never replayed blindly. | — |
| **LLM provider rate limits (429)** | A pool of keys per provider rotates on 401/403/429/503, then the chain falls back: Groq Qwen → Groq GPT-OSS → Gemini → labelled rules engine. | All providers 503: rules fallback, labelled, **0 actions**. |
| **Query amplification on telemetry backends** | Sliding-window budget: 40 queries per incident per 2 minutes. Exhaustion is an explicit error, never a silent partial result. | — |
| **Database down** | Writes refuse with `DEGRADED_DEPENDENCY`, readiness returns 503, status stays readable. | **0 worker effects** while down. |
| **Telemetry pipeline down** | Status page stays up and says *degraded*. | Collector stopped 90 s: readable, labelled, recovered. |
| **Duplicate alerts** | Alertmanager redelivery is deduplicated in the shared store, safe across both APIs. | — |
| **Change budget** | At most 3 executed actions per hour by policy. An automated system making many production changes in an hour is itself an incident. | — |
| **Security** | OIDC login with JWT signature, issuer, audience and expiry checks. Slack requests verified with Slack's signing scheme. A token can never grant the agent or system role. Secrets stay server-side. | — |

All of the failure cases above are **9 automated chaos tests** run against the real stack
(`CHAOS_STACK=1 uv run pytest tests/chaos`), each writing an evidence manifest. 610 tests pass in total.

## 3. Why teams should use it

1. **Faster answers without giving up control.** The AI does the slow part (gathering and correlating evidence). Humans
   make the decisions. Code enforces the rules, so a model can't be persuaded past them.
2. **Fixes that don't cause the next outage.** Least-invasive fix, 9 guards re-checked right before the effect, and
   verified recovery instead of "it returned 200".
3. **Works on the worst day.** Load balancing, overload shedding, exactly-once actions, crash recovery and dependency
   failures are tested by chaos tests, not just drawn on a diagram.
4. **Fits existing tools.** Alertmanager starts an investigation, Slack approves, GitHub and Argo CD ship the fix,
   Prometheus/Loki/Tempo provide telemetry, and an MCP server lets Claude, Cursor or other agents query incidents.
   Approve, execute and close stay human-only.
5. **No vendor lock-in.** Any OpenAI-compatible model, with a fallback chain across providers.
6. **Safe way to adopt.** Start in shadow mode, measure the agent against your own engineers, then grant autonomy
   level by level (L1 to L3) in config.
7. **Audit-ready.** Every step is an event you can replay. Useful for payments and other regulated industries.

## 4. Novelty: what other AI-ops tools don't do

Compared with tools like HolmesGPT, K8sGPT and Keep, which focus on diagnosis or alert routing:

1. **The AI never acts.** Many tools let the model call write tools. Ours has no write tools at all. Actions come
   only from a deterministic ladder after human approval.
2. **Approval bound to a plan digest.** Approving "a rollback" isn't enough. You approve *this exact plan*, and any
   change voids it.
3. **Guards re-checked at the moment of effect.** The worker re-runs every guard just before applying, so a
   condition that changed after approval (a new human edit, the kill switch) still stops it.
4. **GitOps-aware remediation.** It knows when a controller like Argo CD owns the target and would revert a manual fix,
   and switches to a field-level revert PR that keeps everyone else's later changes.
5. **Three-part verification.** Cause removed, symptom resolved and recovery held are checked separately.
6. **Second-fault detection.** It checks whether the confirmed cause explains *all* the damage, instead of stopping at
   the first plausible answer.
7. **Telemetry is treated as untrusted input.** Instructions hidden in logs or commits are detected and kept as
   evidence, never followed.
8. **Honest uncertainty.** Unknown is never zero, a non-AI fallback is always labelled, and the analyzer is allowed to
   decline when evidence is weak.
9. **Shadow mode with scoring.** It measures the agent against real human verdicts before anyone grants it autonomy.
10. **Bidirectional MCP.** It uses MCP tools as untrusted read-only input, and exposes itself as an MCP server with
    human-only actions withheld.

## 5. Honest limits (say these before a judge finds them)

- Telemetry is the organizer's data replayed into a real Prometheus, Loki and Tempo stack. Live alert runs replay a
  routed dataset.
- Fixes target a simulated cluster and a real local Git PR flow. We don't write to infrastructure we don't own.
- Slack, GitHub and Argo CD are tested against faithful local fakes, not live accounts.
- Load-tested with two API instances on one laptop. Scaling further means adding servers to the load balancer list and
  more workers; PostgreSQL is the next limit, and read replicas for the read-only views are the next step.
