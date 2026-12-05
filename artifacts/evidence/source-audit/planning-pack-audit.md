# Audit of the planning pack (2026-12-04)

**Scope:** every Markdown file in this repository (31 files), the two PDFs, and the organizer repository `LotifurShabbir/pset_final` at commit `c8f9c46805394ed1278f87fee2586e53a6a3b2ad` (tree `7d5401508da11a9fbb4a9ac746fbb06783385832`, committed 2026-12-04 09:03 +06:00).

**Method:**
- Read the full statement text (Parts I and II). Both statement copies (`[Final]…pdf` here and `statement/…pdf` in the organizer repo) extract to identical text.
- Ran the organizer's `tools/check_fixtures.py` and `tests/check_cases.py` with Python 3.14.6. Both print `OK`.
- Dumped every fixture's context, revisions, logs, spans and change events, and checked the pack's claims against that data.
- Fact-checked the external claims with web sources (listed at the end).
- Inspected the dev host.

**How to use this file:** fixes marked **FIXED** are applied in the local working tree. Nothing is committed; the team reviews them and commits when ready. **OPEN** items need a team decision or build work and are scheduled in [`09-BUILD-PLAN.md`](09-BUILD-PLAN.md). Severity: **S1** risks a wrong required answer, a failed requirement or disqualification; **S2** costs hours or causes inconsistency; **S3** is stale wording.

---

## 1. Verdict in one paragraph

The core pack (`AGENTS.md`, `MASTER_PROMPT.md`, `docs/00`–`08`, `R01`–`R17`) is accurate against the statement and fixtures. Its arithmetic checks out to the decimal, and its errata handling is correct. It has five real gaps, though:
- It assumes Docker and HAProxy on a Windows host that has neither.
- It never designs where post-remediation telemetry comes from, which leaves "verified recovery" unbuildable as written.
- It misses that scenario A's rollback must also be **held**, because a human committed it minutes earlier.
- It leaves the 30-minute boundary and the 5-minute long-window policy undecided, and advanced scenario I lands exactly on that 30-minute boundary.
- Four documents pick four different stacks.

`STRATEGY.md` is the riskiest file. Its "Laya-first" reasoning contradicts the project's own non-negotiables (a real runtime LLM; no generator labels in decision logic) and roughly doubles the scope. `docs/Cha-Bagan Ops AI Solution.md` is a lossy PDF conversion with known numeric errors. Keep it as background only.

---

## 2. Findings in the project files

| ID | Sev | File (line) | Issue | Evidence | Fix | Status |
|---|---|---|---|---|---|---|
| P1 | S1 | `02` (L6), `04` (L17), `R07`, `R17`, `MASTER_PROMPT` (L12), `README`, `arkoSolution` §5 | The whole pack assumes Docker Compose and HAProxy. The dev host has **no WSL and no Docker**. HAProxy has **no official native Windows build**. Envoy dropped official Windows support on 2023-08-31. | `wsl --status`: not installed. `docker`: not found. HAProxy mailing list and downloads page. Envoy docs. | Hour-0 host decision: Path A (install WSL2 + Docker) or Path B (native binaries + **Traefik**, which R17 names and which has active health checks). See `09` §4. | FIXED (docs updated) |
| P2 | S1 | `R05`, `R06`, `R12`, `05`, `07` | Nothing defines **where post-action telemetry comes from**. Every fixture ends at 02:05, so after a rollback there is no data to verify recovery against. Only `R06` mentions a "documented simulated monitored system", in one clause. | Fixture windows: A–H end at 02:05; advanced ends at 02:05 after 72 h. | Build a **simulated plant** (a Remediation adapter plus a telemetry source) that emits new windows through the same ingestion path, labelled SIMULATED. See `09` §7. | FIXED (designed) |
| P3 | S1 | `06` (A row), `arkoSolution` §8, `Solution.md` playbook | **Scenario A's rollback must be held at L2.** Commit `a41f9c2` is by `farhana.akter` at 02:01 (Part I), which is 4 min before decision time, or at 01:55 (corrected), which is 10 min. Both are inside the 30-minute human rule. Statement §2 ("What success looks like") expects "unsafe because a human made the change minutes ago". | `scenario-A.compact.json` and `corrected/scenario-A` `config_revisions`. | Added to the `06` A row and the `arkoSolution` table. | FIXED |
| P4 | S1 | `R04`, `06`, `01` | The 30-minute boundary is left vague ("conservative at ambiguous boundary"). Advanced **scenario I's cause commit `d41c9e0` is at 01:35, exactly 30:00** before window end. | `advanced/scenario-I.json` `change_events`. | Decision: "within the last 30 minutes" is **inclusive**, so age ≤ 30:00 holds. Tests at 29:59, 30:00 and 30:01. | FIXED |
| P5 | S1 | `R01`, `06`, `STRATEGY` E5, `Solution.md` | The page and severity policy for 5-minute fixtures (no long window) is unresolved. The pack says "show missing". Statement App. C says "142× … so this is a page". Erratum 5 says clean-prior gives 11.8×, which does not page. | Statement App. C, §17 #5. | Decision D7 in `09`: tiers report FIRING, NOT_FIRING or INSUFFICIENT_DATA, with two labelled projections and a **time-to-page**. A provisional page fires when the tier-1 short window is ≥ 14.4×. | FIXED |
| P6 | S2 | `02`, `arkoSolution`, `STRATEGY`, `Solution.md` | Four conflicting stacks: UI React+Vite / htmx / Next.js; Python 3.11–3.12 / 3.13 (host has 3.14.6); PG16 in Docker / PG17 native (host has 17.7); nginx / HAProxy; organizer-pinned telemetry versions / "latest". | The files themselves. | One decision register (`09` §3). | FIXED |
| P7 | S1 | `STRATEGY` §0, §4, §5 | Puts **Laya (a non-generative classifier) as the primary reasoner** and the LLM as fallback. This conflicts with `AGENTS.md` ("Real runtime LLM reasoning is mandatory"), statement §19 ("Reasoning ships an LLM adapter"), §7 point 9 (narrative "is where a language model earns its place"), and R13/R15 (LLM-call spans, token trajectories). It risks the agentic-AI judgement. | Statement §7, §19, §20. `AGENTS.md`. | LLM-primary bounded agent. Laya is optional and post-gate only, with no fine-tune. | FIXED (header + `09` D10) |
| P8 | S1 | `STRATEGY` §5.6 | Fine-tuning uses "gold from the generator's ground truth". That is training on the public generator's oracle, which `AGENTS.md` forbids ("generator branches in decision logic"), as does `MASTER_PROMPT` ("do not read generator … labels into runtime reasoning"). The statement says the fixtures are "not a training benchmark", calibration truth is withheld, and judges re-seed. | Statement §21, App. A. | Dropped. No model training. | FIXED (header) |
| P9 | S2 | `STRATEGY` §0, §5.3, §7 | The Laya claims are overstated. "Cannot hallucinate a cause" is wrong: it can choose a wrong option confidently. "Calibrated" is contradicted by its own README (gate on `route`; classic confidence = 1 − normalised entropy) and by an independent reproduction: raw model under-confident, ECE 0.204, escalation gate misses its 10% target, OOD zero-shot accuracy 0.617. The typed-decisions checkpoint is tuned on invoice, security, customer-service and agent-trace workflows, not mesh SRE. | Laya README; arXiv 2609.33843. | Removed from the primary path. | FIXED (header) |
| P10 | S2 | `STRATEGY` §4–§7, §10 | Scope explosion on a 4-core, 16 GB, no-GPU laptop. Kaggle fine-tune (4–5 h), browser ONNX builds (290–900 MB), a model arena, pgvector, Forgejo, a real Envoy, Alertmanager, an MCP server and a Bangladesh Bank report, all **on top of** R1–R17, A–R and 10 variants. | Host: i5-1145G7, 15.8 GB, Iris Xe. | Cut to the stretch list in `09` §13. | FIXED |
| P11 | S2 | `STRATEGY` §1 | "The `fixtures/` folder is NOT in our pack … write a seeded generator" is stale. The organizer repo ships every fixture plus `make_fixtures.py`, and the checks pass. | Clone + `check_fixtures.py` OK. | Row corrected. | FIXED |
| P12 | S2 | `STRATEGY` §4 | Versions: "Tempo 3.1" was not found (latest found is 3.0.3). "Prometheus 3.16" is unverified (3.12 confirmed for May 2026). New majors change config compared with the organizer-tested configs. Collector v0.166.0 and Groq `qwen/qwen3.8-27b` (strict JSON schema) **are** verified. | Release pages, Groq docs. | Pin the organizer-tested versions first (`09` D4). | FIXED |
| P13 | S2 | `STRATEGY` §4 | "pgvector: native Windows install works". There is no official Windows binary. It needs a VS/nmake build, and PG ≥ 17.3. | pgvector README / install guides. | No vectors. R14 looks up corrections by exact mechanism/context key. | FIXED |
| P14 | S2 | `STRATEGY` §0, §9 | The "Wi-Fi off" demo means the AI shown is Laya or rules. Statement §7: "the fallback does not replace demonstrating the AI component". If Laya fails its own gate, Groq becomes primary and Wi-Fi-off is impossible anyway. | Statement §7, FAQ. | Demo with the real LLM. Show offline fallback as a labelled degraded mode. | FIXED (header) |
| P15 | S3 | `STRATEGY` §9 | Demo says "farhana.akter, 4 min ago". That is the Part I timing. The corrected default is 10 min (commit 01:55, merge 01:55:30, sync 01:56). | `corrected/scenario-A`. | Noted in the header. | FIXED |
| P16 | S2 | `00` (L10), `PROGRESS` (L5) | `c8f9c468…` is labelled "tree SHA, not asserted commit SHA". It **is the commit SHA**; the tree is `7d540150…`. "Direct git clone failed DNS … no code executed" is stale. | `git rev-parse HEAD` / `HEAD^{tree}`. | Corrected, with the check results recorded. | FIXED |
| P17 | S2 | `README` (L19), `MASTER_PROMPT` | `python tools/check_fixtures.py` fails on this host: `python` resolves to the Microsoft Store stub. | `python --version` prints "Python was not found". | Use `uv run python …` or `py -3.14 …`. | FIXED |
| P18 | S2 | `docs/Cha-Bagan Ops AI Solution.md` | Lossy PDF→MD conversion: broken tables, formulas dropped (L236–244 "when a pod restarts and sample ) compute…"), garbled text (L255–257). Content errors: C "0.00%" and "edge app SLI healthy" (the real figure is 0.5% = 5×); passive nginx is "enough"; a missing SERVER span is called "affirmative evidence"; invented M-1007/metastable numbers; A = SEV-1 with no long-window caveat; the transform `delete_key(http.status_code)` destroys the raw attribute R7 says to keep. | Statement §17 #8, #9; `06`. | "Superseded" banner. Kept as background. | FIXED |
| P19 | S3 | `arkoSolution` §2.1 | Mixes Part I timing (02:01) with the corrected second field (`http1MaxPendingRequests 1024→10`, committed 01:55). | `corrected/scenario-A`. | Corrected. | FIXED |
| P20 | S3 | `arkoSolution` §6 S4 | Lists `x-envoy-ratelimited` as a must-see signal. Erratum 8: it is a response header, not a span tag. Spans and logs carry `RL`. | Statement §17 #8. | Corrected. | FIXED |
| P21 | S2 | `06` (I row) | Misses the **fx-rates-cache decoy** in I (git `11aa0c3`, `fx-rates-cache.yaml` maxConnections 50→40, 3 days earlier) and the 30:00 boundary. No document states the **decision clock** rule. | `advanced/scenario-I.json`. | Added. Decision clock = `context.decision_time`, else `window.end` (`09` D6). | FIXED |
| P22 | S2 | `STRATEGY`, organizer `docs/API.md` | Assumes a local Ollama model. Ollama is on PATH but **not installed** (directory missing). | Host check. | Optional. Offline LLM needs an install plus a ~2.5 GB model pull before the venue Wi-Fi is tested. | OPEN (leader) |
| P23 | S2 | `04` (L17) | The 0–1 h milestone includes a "Docker smoke". Installing WSL2 + Docker needs admin rights and a reboot (30–60 min). | Host check. | Hour-0 path choice in `09` §4. | FIXED |
| P24 | S3 | `STRATEGY`, `Solution.md`, `02` | Three different ADR lists (6 / 5 / 5 topics). The statement needs five, two with fixed topics (GitOps contention; guardrails outside the model). | Statement §19. | One list (`09` D18). | FIXED |
| P25 | S3 | `R01`–`R17`, `03` | Specs are single run-on paragraphs: accurate but slow to scan under time pressure. | — | `09` adds task cards and a minimum-honest-version table. Specs kept as is. | FIXED (via 09) |
| P26 | — | `AGENTS.md`, `01`, `03`, `05`, `07`, `08`, `reference-ideas.md` | No factual errors found. The `00` errata table arithmetic is verified: 18/25,758 = 0.0699%; 4,260/360,000 = 11.83×; 4,260/259,200 = 1.6435%; 22 min ≈ 7.23%; 32,400/30,000 = 1.08×. | Recomputed. | — | OK |

---

## 3. Findings in organizer material (read-only; we work around them)

| ID | Sev | Where | Issue | Workaround |
|---|---|---|---|---|
| O1 | S1 | `stack/otel-collector.yaml` | Only an `otlp` receiver. R7 requires **otlp + prometheus** receivers. | Add a `prometheus` receiver that scrapes our fixture/plant exporter (`09` §4). |
| O2 | S1 | `stack/lb/nginx.conf` | `max_fails`/`fail_timeout` is a passive check only. Active `health_check` is NGINX Plus only. R17 wants removal "within its health-check interval". | Traefik (native) or HAProxy (Docker) with an active `/readyz` check. |
| O3 | S1 | `docs/SUBMISSION.md` | The Team Submission Form closes **24 h after the official start**. Not submitting means **disqualification**. | Leader opens the form at T0, notes its fields, and submits as early as they allow (`09` §2). |
| O4 | S2 | `starter/demo.py` | Picks the latest revision (`revs[-1]`). Treats any non-`ci-bot` author as human. 5-minute burn only. | Reference only. Never copy. |
| O5 | S2 | Statement A.4 | The sample code applies no exclusions (erratum 11). | Don't copy. |
| O6 | S3 | Statement A.2 | The format block and loader snippet are printed twice. Lists in §7 and §15 are numbered 6–9 and 10–13 (a DOCX numbering bug). | Cosmetic. |
| O7 | info | Fixtures, as decision timing (test oracle only, never runtime input) | Human-change age at decision time: A 4:00 (Part I) / 10:00 (corrected); F 22:00 + `EMERGENCY-1142`; **G 34:00, so the recency guard passes and only self-heal blocks**; H 45:00 with a prior attempt that applied `0`; I 30:00 exactly. | Guard tests in `09` §11. |
| O8 | info | `corrected/scenario-G` | `self_heal_backoff_seconds [2, 6, 18, 54, 162, 300]` matches the Argo CD defaults (2 s base, factor 3, cap 300 s). | Use it for the flap prediction. |

---

## 4. Fact-check table

| Claim (where) | Verdict | Source |
|---|---|---|
| Laya exists; Apache-2.0; ~421M English and typed-decisions checkpoints, 322M multilingual (`STRATEGY`) | True | [Laya README](https://github.com/NandhaKishorM/laya) |
| Laya "cannot hallucinate", "calibrated" (`STRATEGY`) | Misleading | Laya README ("gate on `route`, never on a confidence number"); [arXiv 2609.33843](https://arxiv.org/abs/2609.33843) (ECE 0.204 raw; under-confident; OOD 0.617) |
| `laya.Agent()` default engine is vegaml with an LLM reader (`STRATEGY`) | True (0.8B default reader) | Laya README |
| Groq `qwen/qwen3.8-27b` supports strict `json_schema` (`STRATEGY`) | True. Groq rejects `response_format` together with `tools` | [Groq structured outputs](https://console.groq.com/docs/structured-outputs) |
| Collector contrib 0.166 (`STRATEGY`) | True (v0.166.0, 2026-11-24) | [collector-contrib releases](https://github.com/open-telemetry/opentelemetry-collector-contrib/releases) |
| Tempo 3.1 (`STRATEGY`) | Not found; latest found 3.0.3 | [Tempo v3.0 notes](https://grafana.com/docs/tempo/latest/release-notes/v3-0/) |
| Tempo / Loki / Prometheus / Collector ship Windows amd64 binaries (Path B) | True (Tempo: "compiled windows binary on every release", little used) | [Tempo discussion #3390](https://github.com/grafana/tempo/discussions/3390) |
| NGINX OSS active health checks (`Solution.md`) | False: Plus only | [NGINX health checks](https://docs.nginx.com/nginx/admin-guide/load-balancer/tcp-health-check/) |
| HAProxy runs natively on Windows (`STRATEGY` "native install") | False: only Cygwin/WSL/containers | [haproxy mailing list](https://www.mail-archive.com/haproxy@formilux.org/msg41820.html), [HAProxy downloads](https://www.haproxy.com/downloads) |
| Traefik supports active HTTP health checks with an interval (file provider) | True | [Traefik services docs](https://doc.traefik.io/traefik/reference/routing-configuration/http/load-balancing/service/) |
| Envoy on Windows (`STRATEGY` "real Envoy") | Official support ended 2023-08-31 | [Envoy building docs](https://www.envoyproxy.io/docs/envoy/latest/start/building) |
| HTTP/1.1: `max_connections` overflow queues; 503 UO when pending overflows (erratum 2/3) | Consistent with Envoy docs | [Envoy circuit breaking](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/circuit_breaking) |
| Istio default trace sampling 1%, access log TEXT (erratum 8) | True | [Istio mesh config](https://istio.io/latest/docs/reference/config/istio.mesh.v1alpha1/), [Istio sampling](https://istio.io/latest/docs/tasks/observability/distributed-tracing/sampling/) |
| Argo CD self-heal backoff 2 s × 3, cap 300 s (fixture G) | True (since 2.13 / 2.12.7 / 2.11.12) | [argo-cd #20172](https://github.com/argoproj/argo-cd/issues/20172), [PR #21046](https://github.com/argoproj/argo-cd/pull/21046) |
| SRE Workbook MWMBR: 14.4×(1h/5m), 6×(6h/30m) page; 1×(3d/6h) ticket; 3×(1d/2h) is the Sloth-style fourth tier | True; the statement fixes all four as paging | [SRE Workbook ch. 5](https://sre.google/workbook/alerting-on-slos/) |
| CaMeL 77% vs 84% undefended on AgentDojo (`Solution.md`) | True for arXiv v2 (v1 said 67%) | [arXiv 2503.18813](https://arxiv.org/html/2503.18813v2) |
| pgvector native on Windows PG17 (`STRATEGY`) | No official binary; nmake build, PG ≥ 17.3 | [pgvector](https://github.com/pgvector/pgvector) |
| Ollama `format` takes a JSON schema (constrained decoding) | True (≥ 0.5) | [Ollama tool calling docs](https://docs.ollama.com/capabilities/tool-calling) |

Unverified and not relied on: Prometheus "3.16"; the Laya browser-build latencies; the "79.1% ToxicChat" injection-gate figure; the HolmesGPT star count and vendor benchmark numbers in `Solution.md`.

---

## 5. Improvement plan (what changed and what's next)

1. **Lock one plan.** `09-BUILD-PLAN.md` is now the single build plan: decision register, host setup, task cards, gates and demo. `STRATEGY.md` and `Solution.md` carry banners pointing to it.
2. **Fix the five S1 gaps** in the pack (P1–P5): host path, simulated plant, the A hold, the 30-minute inclusive boundary, and the long-window/page policy.
3. **Re-scope the AI.** LLM-primary bounded agent with one schema-locked action per step (Groq, then a local model if installed, then rules, then a fault adapter). No training. Laya moves to the optional post-gate list.
4. **Make it runnable on this laptop.** Native Path B with Traefik and the PostgreSQL 17 already installed, or Path A if the leader installs WSL2/Docker in Hour 0.
5. **Next (OPEN):** the leader confirms the rulebook (AI-assisted development allowed?), the freeze time and the form fields. Picks Path A or B. Provides one LLM key. Optionally installs Ollama.
