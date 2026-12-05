# Documentation cleanup review — preservation map

## Scope and confidence

Read-only review of the requested planning/issue collections, root design notes and supporting source/ADR/evidence files. Requirements implicated: R1–R17, especially R2/R7/R11/R12/R14–R17 and documentation/source precedence. Read `AGENTS.md`, `MASTER_PROMPT.md`, `docs/00-SOURCE-OF-TRUTH.md`, `docs/02-ARCHITECTURE.md` and `docs/03-DATA-API-CONTRACTS.md` first. Only this report is written; no application/docs/reference/env/skill/config/git changes, tests, services or model calls were performed.

Line references describe the files as inspected and may shift during the parent's reorganization. Proposed destinations below are content categories/names for the parent, not existing files. Historical PASS statements were inspected as claims about their recorded run, not rerun or promoted to current validation. External research was not revalidated; this is a local-document audit.

**Bottom line:** remove obsolete task-split collections rather than creating another permanent archive of checklists. First migrate stable decision IDs, simulation/verification semantics, source discrepancies and reproducibility caveats. Do not turn newer plan-only local-model proposals into a description of implemented runtime behavior.

## Retain / migrate / delete classification

| Source | Recommendation | Required preservation before removal |
| --- | --- | --- |
| `docs/plans/stream-1-observe-impact-ui.md` | Delete after extracting durable rules; obsolete ownership/timebox list | `Interfaces you provide`, task 1 dual-path disagreement, task 4 coverage/reset/export, task 5 honest UI states, task 6 reseed/rename invariance. Most belongs in SLO/architecture/verification docs already; no need to preserve T+n checkpoints. |
| `docs/plans/stream-2-evidence-ai.md` | Delete after extracting durable rules | Closed candidates + evidence aliases, input isolation, labelled rules fallback, structural correction key, real Collector receiver proof, fixture/live parity and four fault drills. Prefer actual ADR 005 and current code over the proposed module/provider names here. |
| `docs/plans/stream-3-durable-ops-platform.md` | Delete after extracting durable rules | All-guards recheck before effect; approval digest/edit/expiry; receipt inspection after crashes; model provenance; separate cause/symptom/hold; Git field patch + review + sync; API watchdog. Preserve in operational/development guides, not teammate assignments. |
| `docs/Arko/stream-3A-durable-core-and-safety.md` | Delete after migration | §§5.3–5.5, §6 C1–C4, §§7.1–7.4, §§7.6–7.7: approval scope, refusal precedence, capability/validation order, outbox handoff, replay semantics and non-destructive human corrections. These are mostly covered by ADRs/contracts; compare before dropping. |
| `docs/Arko/stream-3B-execution-recovery-platform.md` | Delete after migration | §§5–9: inspect-before-apply including uncertain outcome, no unsafe LB replay, readiness vs degradation, simulated-plant and post-action verification semantics, Git compensation, independent dead-man. Its §6/§7 details supplement root `plan.md` §9/§8.8. |
| `docs/Arko/stream-3-verification-checklist.md` | Delete after migrating reusable verification principles | Opening rule and §§11–12: evidence-backed VERIFIED, independent reviewer distinct from builder, explicit red flags. Translate relevant checks to current commands; many old suggested test paths differ from the later report. Do not retain blank task/status tables as current coverage. |
| `docs/Arko/stream-3-verification-report.md` | Migrate essential historical interpretation to evidence index; remove docs copy | Opening disclaimer, `Result labels`, and §§3–7 distinguish in-process port tests, real local Git and actual infrastructure. Existing raw logs are in `artifacts/evidence/stream3-verification/` (directory read confirmed). An evidence index may retain the dated builder-self-check caveat without carrying the full repetitive report. Independent sign-off was not supplied by this document. |
| `docs/Arko/stream-3-issue-6-finish-and-freeze.md` | Delete after extracting operations lessons | Task 1 correction payload/declined-cause path (already `docs/03`); task 2 Tempo-aging reproduction (actual fix/evidence elsewhere); task 3 pending-outbox restart proof; task 4 fresh-clone OS-specific limits; task 8 leader-owned freeze/form; `VERIFIED` needs command/evidence/commit. Do not preserve old task-completion or ADR-missing claims as current. |
| `docs/Cha-Bagan Ops AI Solution.md` | Delete superseded, error-prone draft after small research extraction if wanted | Banner lines 1–9 and `docs/AUDIT.md` P18 enumerate errors. Architecture/features duplicate cleaner docs/root plan. The only distinct optional material is `Similar Real-World Projects, Benchmarks, and Post-Hackathon Spin-Off Ideas` (lines 484–538); optionally condense as unverified research leads, not product commitments. |
| `docs/Cha-Bagan Ops AI Solution.pdf` | Delete derived solution PDF along with obsolete MD, if cleanup includes derived binaries | It is a team solution blueprint, **not** the official statement. Text extraction confirms matching blueprint/title/stack/errors (e.g. extracted lines 52–105). No byte-for-byte equivalence was checked, so do not call it an exact duplicate. Keep official source PDFs outside this deletion scope. |
| `docs/AUDIT.md` | Migrate/retain historical source-discrepancy record under provenance/research; remove active task status framing | §§2–3 P1–P26/O1–O8 explain why earlier plans changed; preserve P2–P5/P7–P8/P18/P21 and O1/O2/O7/O8 at minimum. §4 external version/benchmark claims are dated research, not current facts. §5 and FIXED/OPEN columns are planning history, not current app status. |
| `docs/reference-ideas.md` | Retain as a condensed research/attribution note, not active implementation authority | `Cross-repository takeaways`, `Recommended adaptation`, dated `Verification pass`, and source links. Drop subjective match/confidence scores; preserve important negative lessons: HolmesGPT safety ≠ approvals, LLM evidence summarization loses facts, name anonymization harms exact identities, local deterministic evaluation ≠ LLM judge. Root plan §23A has the more actionable X1–X10 map. |
| `docs/09-BUILD-PLAN.md` | Delete compatibility redirect after inbound links are rewritten | Only useful content is old→new section mapping (lines 5–21) and D1–D20 continuity; D21–D24 were added in root plan. Avoid retaining chains of redirects. |
| `docs/04-EXECUTION-PLAN.md` | Replace with current development/contribution workflow or delete after migration | Lines 3/12/29–30: coordinator-owned migrations/contracts, isolated ownership, announce changes, evidence handoff, respect freeze. Remove obsolete 24-hour milestone schedule. |
| Root `plan.md` | Migrate stable sections into canonical docs; remove root monolith after reference updates | Must preserve D1–D24 (§4), plant (§9), verification (§8.8), operational clocks (§4 D6 plus newer operational-clock caveats), safety (§8.6), human lifecycle (§8.7), evidence schema (§17), source/testing-only oracle separation (§18), simulation labels (§12), and X1–X10 (§23A). Remove stale base-app status (§15), teammate tasks (§16), and schedule. Detailed extraction map below. |
| Root `STRATEGY.md` | Delete after targeted migration | Superseded banner lines 3–11; §2, §§6.1–6.3 and §5.8 largely duplicated in root plan/ADRs. Retain any still-useful counterfactual explanation as a **model/proposal**, not measured capacity. Never carry forward Laya-primary, generator-oracle training, claimed non-hallucination or Wi-Fi-off AI claims. |
| Root `arkoSolution.md` | Delete after checking feature/UX rationale was migrated | §§4, 6, 7 are duplicated by root plan §§5/8/10/12/13/23A and current ADRs. Its line 128 says `<30m` while root D9 is inclusive `≤30:00`; its stack still lists PostgreSQL 16 and container assumptions. Do not treat the opening consistency claim as proof. |
| Root `CHANGELOG-issue2.md` | Extract durable rulings/source discrepancies into canonical docs and evidence index, then delete obsolete round log | R0 source discrepancies; R1/R2/R3+R4 `Rulings`; A1 findings; R6 live-path limitations; M1 architecture exception; R7a local-label semantics. More detail below. Keep raw evidence directories, not redundant rolling PASS counts. |
| Root `CHANGELOG-issue5.md` | Extract durable decisions and known oracle conflicts, then delete obsolete issue log | T1 attribution semantics; T2+T3 loop/checkpoint/cancellation; T5 JSON-mode/provider attempts; T4 correction matching; `Evaluation and the fixes it found` caveats. Much is in ADR 005, but evaluation conflicts need a source-discrepancy record. |
| Root `localapparoach.md` (preserve this exact spelling) | Migrate surviving scope/design directions and unresolved risk notes; delete task list only after that | §§1/4/5/8/9/12/13 are substantial, not useless old checkboxes. Native local ≠ browser-only; no silent cloud fallback; schema constraints ≠ semantic correctness; loss-aware compaction; durable budgets/lease safety; fair model identity/evaluation; charts are illustrative. Runtime status must come from current source/evidence, not this planning snapshot. |
| Root `localapproach-2h-benchmark.md` | Migrate experiment protocol and provenance into benchmark guide; delete plan-only checklist | §§3–5 fixed pairing, identical context/schema, isolated config/fallback, actual model identity, failed-case denominators, actions empty, archival collision handling and latency definitions. Preserve scope deviations beside measured evidence, not by leaving unchecked future tasks indefinitely. |

`AGENTS.md`, official `reference/`, requirements, ADRs/C4 and actual evidence are not cleanup casualties. Root `README.md`, `MASTER_PROMPT.md`, `PROGRESS.md`, `docs/00`, `docs/02`, `docs/03`, `docs/PROJECT-SKILLS.md` all contain inbound links or canonical-location claims needing parent updates. Existing `.agents/skills/` is intentional user work: migrate canonical ownership under docs only with a single deliberate discovery mechanism; do not silently delete it or create divergent copies. `docs/PROJECT-SKILLS.md` lines 9–16/28–50/63–86 currently assert `.agents/skills/` as the single source and validator location.

## Root plan D1–D24 recovery: exact anchors

All decisions are in `plan.md` **§4, “Decision register”**, lines **151–178**. Preserve IDs rather than renumbering them. A canonical `docs/decisions.md` or retained ADR appendix can record the original decision, current disposition and replacing ADR/code/config; historical host/provider values are not universal current setup defaults.

| ID | Original row | Topic to preserve / reconcile |
| --- | --- | --- |
| D1 | `plan.md:155` | Python 3.14/uv on original host; requires-python ≥3.12. Windows Store-stub caveat is host-specific. |
| D2 | `plan.md:156` | FastAPI/Pydantic edge only; stdlib domain. |
| D3 | `plan.md:157` | Shared PostgreSQL/raw SQL; no extra broker/vector store; all authority durable. Version 17 is historical choice, README now documents 17/18. |
| D4 | `plan.md:158` | Organizer-tested telemetry pins and recorded upgrade exception. |
| D5 | `plan.md:159` | Active readiness LB: Traefik native vs HAProxy container; actual tested config takes precedence over proposed timings. |
| D6 | `plan.md:160` | Decision clock from context.decision_time else window.end; UTC/BST; per-signal ingest offset. Operational leases/deadlines are a separate clock. |
| D7 | `plan.md:161` | FIRING/NOT_FIRING/INSUFFICIENT_DATA, labelled clean-prior/sustained projections, provisional tier-1 page, lower-tier watch/time-to-page. Actual 72h coverage still matters. |
| D8 | `plan.md:162` | Impact-based severity; UNATTRIBUTED alongside retained impact severity; not log volume. |
| D9 | `plan.md:163` | Inclusive ≤30:00 human-recency hold; unknown principal conservative; boundary tests. |
| D10 | `plan.md:164` | Substantive real LLM; labelled rules/fault adapters; no training. Original hosted examples are not immutable current provider requirements. |
| D11 | `plan.md:165` | One schema-locked logical step per call; JSON tool-choice field, not provider-native tools. Reconcile JSON schema vs json_object with ADR 005. |
| D12 | `plan.md:166` | React/TS/Vite polling; no websocket/SSR requirement. |
| D13 | `plan.md:167` | Event authority; atomic event/outbox/projection transaction; leased SKIP LOCKED worker; replay checksum. |
| D14 | `plan.md:168` | Scoped key + payload digest; same payload replay/original outcome+audit; conflicting payload 409; before state preconditions. |
| D15 | `plan.md:169` | Real local Git, field-level YAML patch; simulated PR hosting/CI/controller labels. Original repo path is a proposal, not proven current path. |
| D16 | `plan.md:170` | Post-action plant telemetry is SIMULATED, never counted as measured recovery. |
| D17 | `plan.md:171` | Structural correction key mechanism/protocol/reporter/ownership/field_path; no embeddings/ID matching. Reconcile later object-kind/wildcard details. |
| D18 | `plan.md:172` | Stable ADR topics 001–005, especially GitOps contention and guardrails outside model. |
| D19 | `plan.md:173` | Durable self-alerts, independent API watchdog for worker-stall; no worker-dependent dead-man. |
| D20 | `plan.md:174` | Pinned immutable official input, dataset selection at adapter only, no oracle leakage into runtime. |
| D21 | `plan.md:175` | Demo identity/capabilities, server enforcement, agent cannot approve/close. Exact roles require current capability code/contracts. |
| D22 | `plan.md:176` | Run-scoped durable IDs and server-mapped short aliases; foreign/unknown IDs rejected. |
| D23 | `plan.md:177` | implemented/simulated/measured/proposed/not tested evidence vocabulary. Keep ESTIMATED/DEGRADED/UNAVAILABLE distinct as applicable. |
| D24 | `plan.md:178` | Validated/versioned config; objective edits recompute stored data. Later config/topology.yaml is an additional actual config file. |

## Simulated plant: exact source sections that must survive

- **Purpose/provenance:** `plan.md` §9, lines 552–554; D16 line 170. Fixtures end at decision time; simulation supplies subsequent windows and must be labelled at every output/UI/verification surface.
- **State/controller ownership:** §9 `State it holds`, lines 556–564: live fields, Git desired state, out-of-band override, path-scoped Argo self-heal/backoff, Flux interval, deny windows, offered load from stored telemetry.
- **Tick and model:** §9 `Behaviour on each replay-clock tick`, lines 566–573: capacity from pool fields; rejection from capacity/demand; demand calibrated from stored observations, never scenario labels; invalid zero produces UH; retry feedback can sustain overload; fixture-shaped outputs/same ingestion ports, exporter `127.0.0.1:9464/metrics`, logs/spans via OTLP as a design target.
- **Determinism/visibility:** §9 `Rules`, lines 575–579: seeded, visible parameters, label as model, post-action-only verification.
- **Independent verification facts:** §8.8, lines 540–548: desired/live/sync cause proof; relevant availability/latency/merchant/route symptoms with coverage; controller-horizon hold plus margin; tri-state facts; regression invalidates proof; persistent symptoms mean held load shed, no repeated rollback; human closure with budget.
- **Saga honesty:** §12, lines 725–744: real Git effects vs simulated PR/CI/sync; inspected resumable receipts, target-field patch, emergency-field preservation, exact human review and reverse compensation.
- **Collection vs backfill:** §11.1, lines 667–673: live receiver scrape is distinct proof from historical backfill; dedupe and time alignment remain required.

**Do not simply copy planned semantics as current implementation.** `docs/adr/004-gitops-safe-remediation.md`, `Simulated plant`, lines 39–50, describes the narrower implemented model. Static source inspection of `backend/src/ops/adapters/remediation/plant/model.py` confirms:

- `capacity` lines 41–49 uses maxConnections + http1MaxPendingRequests (defaults 1024); it does not implement the HTTP/2 field listed in root §9's proposed capacity model.
- `calibrate` lines 56–104 solves demand from the **current** observed rate; it predicts the previous reject rate rather than establishing that both historical baselines are measured fits. Missing/non-identifiable stats return demand=None; that is not measured recovery.
- Pod-target calibration lines 85–89 adds a later replica-failure model absent from original §9.
- `new_state` lines 122–160 keeps JSON-serializable simulated state; `deny_window`/`synced`/`_controller_step` lines 179–239 implement deny-window handling and reconcile/backoff logic.

These are static observations only, not a new execution/coverage result. Parent should describe the actual plant and explicitly list any narrower verification/telemetry dimensions; do not claim all fixture schemas, HTTP/2, all SLIs or OTLP emission are implemented because the plan asks for them.

## Unique policy/operational lessons from obsolete issue notes

### Keep in architecture/contracts/safety docs

- `docs/Arko/stream-3A-durable-core-and-safety.md` §5.4: **REFUSE > HOLD > NEEDS_APPROVAL > PASS**; all guards evaluated; hard refusal cannot be satisfied by approval. §5.3/§7.2: plan/action digest and command-payload digest are separate concepts, approval edits supersede rather than erase history; scoped keys prevent cross-incident borrowing.
- `docs/Arko/stream-3B-execution-recovery-platform.md` §5.2: inspect outcome already-applied/not-applied/**unknown** before deciding to repeat; ambiguous effects escalate, not blind retry. §5.3: DB/migration readiness differs from LLM/telemetry degradation; no LB retry middleware for unsafe POSTs.
- `CHANGELOG-issue2.md` R1 `Rulings` (lines 76–95): rejected parsed plans count toward identical-plan budget; flat organizer fault envelope normalized through production ACL; role-scoped provider schema remains subject to canonical validation. ADR 005 already captures much of this.
- `CHANGELOG-issue2.md` R2 `Rulings` (154–167): 7-day change lookback, sustained-rise onset, absent Part I sources are **unavailable**, missing workload binding means weak fit, not invented certainty. These are policy choices/config behavior, not official blanket conclusions.
- `CHANGELOG-issue2.md` R3+R4 `Rulings` (221–231): model decline wins; candidate alias citation maps only to that candidate's own change records; rejected candidates/claims visibly vetoed; avoid silent context truncation. A1 table (254–275) adds preservation of `signed:false`, raw outputs with explicit truncation, grounded question vs model_question, no intent after decline.
- `CHANGELOG-issue5.md` T1: retries are amplifiers, not automatically the root cause; a change **away from** an invalid zero configuration can be a rollback hazard; missing EnvoyFilter binding is a real evidence gap. T4 (116–134): correction matching adds object kind and allows unspecified key parts, but cannot resurrect a vetoed candidate or override evidence decline/guards. Reconcile exact semantics with code before documenting as a guarantee.

### Keep in telemetry/troubleshooting/runbook docs

- `CHANGELOG-issue2.md` A1.9–A1.15/R6: Loki nanosecond ordering; essential metrics vs optional log/trace degradation; valid stored rerun specs; reversible per-replay trace/span remap to stop Tempo merging IDs; per-signal timestamp offset; sample gaps remain None; delete/load only scoped prior demo telemetry. R6 `Known gaps` records **one dataset at a time** and explicitly incomplete live parity; a successful query is not full live-start acceptance.
- `docs/Arko/stream-3-issue-6-finish-and-freeze.md` task 2 is **obsolete as a fix plan**. Preserve actual cause/fix from `infra/tempo/tempo.yaml:12–23` and historical `artifacts/evidence/tempo-aging/manifest.json`: replay span age vs ingester/backend search handoff; overlap horizon and shorter block cutting; wait for readiness/search stability. Historical timed readings are not current PASS counts.
- Same file task 3: test restart with a **pending** outbox row, persistent approval and same event IDs/order; compare receipt count and rebuilt projections, not merely API health. Task 4: Linux fresh-clone evidence is not Windows Git Bash verification.
- `CHANGELOG-issue5.md` T2+T3: write tool is a human checkpoint; advisory verifier is not state authority; kill checks before steps and during calls; cancellation must prevent retries/provider fallback and discard late output. T5: provider json_object with schema in prompt still uses local strict validation; preserve attempt/fallback/error metadata rather than claiming first-provider success.

### Keep in source discrepancies / known limitations

- `CHANGELOG-issue2.md` R0 (30–45), R2 (165–167), `CHANGELOG-issue5.md` `Remaining failures` (167–177), ADR 005 `Consequences`: **advanced/J's documented expected cause has no measured failure signal in that fixture snapshot**; preserve refusal/gap and conflicting local oracle rather than rewrite official inputs or silently force attribution.
- `CHANGELOG-issue5.md` same section: `variant/gitops-revert-conflict` has an admissible model choice conflicting with the local label. This is not interchangeable with an invented ID or deterministic veto.
- `localapparoach.md` §9 closing paragraph (line 461) explicitly flags **metric+trace/log vs official metric-and-trace attribution gate** as unresolved interpretation. Root plan §19 R2 (line 1259), §8.4 (line 471), and ADR 005 lines 50–53 differ. Preserve conflict and require an explicit disposition; do not harmonize by weakening the requirement.
- `docs/AUDIT.md` P2–P5/P18/O7: absent post-action windows; A held at corrected 10min; inclusive 30min edge; insufficient long windows; C's nonzero eligible error rate; sampling caveat; G recency passes at 34min. Keep as provenance/test intent, not scenario branches.

## Local-model and benchmark notes are not disposable without extraction

`localapparoach.md` is later conversation design context. Its plan-only header is not proof that subsequent work never happened: `artifacts/evidence/benchmark-2h-20261204T181722Z/report.md` exists and was read, and evidence inventory includes later hybrid runs. Parent's runtime audit should determine current implementation. Preserve:

- §§1/4: rules-led hybrid with substantive runtime AI; native localhost inference, not Chrome-tab inference; no training by default; explicit local profile cannot inherit hosted fallback.
- §5: closed visible aliases/enums, compaction disclosure, contradictory/false/missing facts preserved, stable bounded read options; constrained decoding is not semantic support or authorization.
- §7 task 2/§13: durable budget reservations, one owner for tool accounting, operational lease renewal, fail-closed loss of ownership, inspect already-in-flight effect after recovery. These are proposed gates/risks until current code/tests establish them, not automatically fixed issues.
- §8: raw-model vs guarded-system metrics, same-context paired comparisons, failed/time-out cases in denominators, actual model identity, end-to-end vs model-only latency, unavailable hosted FLOPs, tokens unknown rather than zero, no private chain-of-thought.
- §12: presentation chart `artifacts/reports/localapproach/comparison.png`/`.svg` has **illustrative** values, not measured results. Do not delete labels or republish their numbers as facts.
- `localapproach-2h-benchmark.md` §§3–5: fixed case order and pairing, isolate local/comparator environments, no hosted substitution, warm-up separate, exact manifests archived before timestamp collisions, actions remain empty, source snapshot/digest stability.
- Actual historical benchmark report `artifacts/evidence/benchmark-2h-20261204T181722Z/report.md`, `Run identity`/`Results`/`What happened`, separates rejected local generations/rules fallback from actual model success and reports returned comparator identity. Prefer linking that frozen run over carrying plan-only claims of zero samples; no new benchmark/current provider claim is made here.

Task-specific no-commit/no-push/timebox authorizations in these old plans are provenance of that conversation, not permission to execute now and not a reason to overwrite current user scope. Retain enduring privacy/safety/measurement principles, not stale imperative task text.

## Reorganization hazards and completion checks for the parent

1. Rewrite incoming references before removing sources: `MASTER_PROMPT.md` §2 currently makes root plan/stream plans mandatory; `PROGRESS.md:12` points to them; `docs/00:13` points to AUDIT; `docs/02:6` points through 09; ADR 005:94 points to issue5 changelog. Avoid replacing each deleted file with a new redirect document.
2. Preserve **decision ID continuity** in one docs location and ensure current ADRs/config/source are linked. D10/D11/provider schema, D17 matching, D21 roles and plant behavior have evolved; record supersession instead of pretending the initial decision always described HEAD.
3. Do not copy stale status: issue-6 file §7 says four ADRs while the inventory contains ADR 005; its §2 says no R15 loop while ADR 005 describes one; its task-2 Tempo hypothesis is now explained by config/evidence. README/PROGRESS themselves contain mixed snapshots (including zero-candidate UI notes vs later walkthrough text); current source/evidence must decide.
4. Retain source precedence, conduct/freeze unknowns and official fixture immutability. Deleting team-derived Solution.pdf must never delete `[Final]CHA-BAGAN OPS AI - AI Builders Hackathon 2026.pdf` or `reference/official/`.
5. Old in-process PASS is not PostgreSQL/stack verification; local Git is real while PR hosting/CI/controllers are simulated; application verification is distinct from fixture or skill validation. Preserve this distinction in the new evidence guide.
6. This subtask verifies documentary references and static findings only. No current test counts, provider versions, benchmark reproduction or full application acceptance is asserted. One attempted batch helper was blocked before execution by a tool approval timeout; it made no calls/writes. Direct document reads supplied the report.
