# CHA-BAGAN OPS AI: Repository Reference Guide

**Prepared:** 2026-12-04  
**Purpose:** Give a coding agent a shortlist of public repositories to study for implementation patterns relevant to the CHA-BAGAN OPS AI hackathon brief.

## How to read the scores

Each **match score** is an estimate of how much the repository's documented purpose and capabilities overlap with the whole hackathon brief (R1-R17), not a quality ranking or a claim that the repository implements the brief. The **assessment confidence** estimates confidence in that fit estimate based on the public repository README and metadata checked on the date above. It is not a model's calibrated probability, and this was not a full source-code audit.

No single repository is a drop-in solution. The hackathon requires a custom, fixture-driven incident workflow, including corrected scenario behavior, evidence provenance, human decisions, safety guards, and verified recovery.

---

## 1. HolmesGPT

**Match score: 76/100**  
**Assessment confidence: 0.83 (high)**

**Repository:** [HolmesGPT/holmesgpt](https://github.com/HolmesGPT/holmesgpt)

**What it covers**
- AI agent investigations that query observability sources and synthesize root-cause findings.
- Integrations/toolsets for systems including Prometheus, Grafana, Kubernetes, logs, cloud services, and GitHub.
- Alert-driven investigations and an agentic observe/query/reason workflow.
- Its README describes GitHub integration that can open a pull request; that is a useful remediation boundary to study, not proof it implements this challenge's approval/safety policy.

**Best ideas to study**
- Tool-based investigation instead of asking an LLM to answer from a pasted alert.
- How to expose structured telemetry tools and keep large query results bounded.
- How to turn findings into an operator-facing incident narrative.

**Important gaps versus the brief**
- Not a complete implementation of the custom R1-R17 SLO arithmetic, raw-request exclusions, exact fixture semantics, incident state machine, append-only decision history, code-enforced safety chain, action idempotency, or verification/closure rules.
- Its integrations and operational assumptions may be much heavier than needed for a local hackathon demo.

**Use it for:** Agent/tool design and evidence investigation patterns. Keep the team's own domain rules and safety decisions deterministic and testable.

---

## 2. Sloth

**Match score: 70/100**  
**Assessment confidence: 0.91 (high)**

**Repository:** [slok/sloth](https://github.com/slok/sloth)

**What it covers**
- SLO-as-code for Prometheus, including generated SLI recording rules, multi-window/multi-burn-rate alerts, and dashboards.
- Configurable objectives, SLI queries, SLO periods, labels, and alert behavior.
- Validation and OpenSLO support.

**Best ideas to study**
- Represent SLOs as explicit configuration rather than scattered constants.
- Generate and validate time-window calculations from a common SLO definition.
- Keep SLO alert rules consistent across services.

**Important gaps versus the brief**
- It is an SLO/rule generator, not the incident-to-remediation application.
- The challenge computes its policy SLI from supplied raw edge observations and needs named exclusions, per-exclusion counts, counterfactuals, 30-day budget state, and scenario-specific evidence. Do not assume generated Prometheus rules alone satisfy these requirements.

**Use it for:** SLO configuration shape, rule generation concepts, and multi-window alerting.

---

## 3. Pyrra

**Match score: 68/100**  
**Assessment confidence: 0.89 (high)**

**Repository:** [prometheus-community/pyrra](https://github.com/prometheus-community/pyrra)

**What it covers**
- Prometheus-backed SLO definitions, error budgets, burn rates, and multi-burn-rate alerting.
- SLO overview/detail UI and Grafana dashboards.
- Kubernetes and filesystem-based SLO backends, plus generated recording rules.

**Best ideas to study**
- Present remaining budget and burn state so an operator can quickly find the most affected service.
- Pair an SLO configuration with generated rules and clear visualizations.
- Separate the SLO data model/API from the UI.

**Important gaps versus the brief**
- It is not an evidence-correlating incident platform and does not, by itself, implement the required fixture-derived request deduplication/exclusions, attribution, approval, remediation, audit history, or verified closure.
- Its supported alert windows and SLI model are not necessarily the hackathon's exact fixed ladder and corrected-fixture requirements.

**Use it for:** SLO dashboard and budget presentation patterns; verify every calculation against the hackathon's specified arithmetic.

---

## 4. Robusta

**Match score: 60/100**  
**Assessment confidence: 0.84 (high)**

**Repository:** [robusta-dev/robusta](https://github.com/robusta-dev/robusta)

**What it covers**
- Prometheus alert enrichment and smart grouping for Kubernetes.
- Playbooks, notification routing, and alert-triggered remediation patterns.
- Kubernetes resource change tracking and integrations with incident/notification systems.

**Best ideas to study**
- Reduce alert noise by grouping related symptoms.
- Attach useful context to an alert before an operator investigates.
- Model operational actions as named playbooks rather than unconstrained commands.

**Important gaps versus the brief**
- Its README describes Robusta Classic as a rule-based alert enrichment engine and points to HolmesGPT for AI root-cause analysis; treat these as distinct components.
- The hackathon additionally requires its own SLO evaluator, exact causal evidence across metrics/logs/traces/config, controller ownership checks, human approval semantics, replay-safe actions, and recovery verification.

**Use it for:** Alert grouping/enrichment and playbook UX. Do not equate alert remediation with verified incident recovery.

---

## 5. OpenTelemetry Demo

**Match score: 55/100**  
**Assessment confidence: 0.91 (high)**

**Repository:** [open-telemetry/opentelemetry-demo](https://github.com/open-telemetry/opentelemetry-demo)

**What it covers**
- A microservice-based sample application illustrating OpenTelemetry instrumentation in multiple languages.
- Distributed telemetry and an example observability pipeline suitable for learning how signals move through a system.
- A realistic service graph/demo foundation that can be extended for telemetry experiments.

**Best ideas to study**
- Instrumentation and propagation of trace context across service boundaries.
- Modeling caller/callee relationships and exploring traces alongside service metrics.
- Collector configuration and telemetry pipeline organization (inspect the repository's current configuration and documentation for the exact components).

**Important gaps versus the brief**
- It is an observability demo, not an incident decision/remediation product.
- It does not provide the challenge's Kolapata fixtures, corrected Istio-specific response-flag semantics, SLO exclusions, AI review workflow, guardrails, GitOps conflict handling, or human incident closure.
- The brief explicitly permits synthetic/local stand-ins; deploying the full demo is not required.

**Use it for:** OTel concepts, trace context, service topology, and collector-pipeline examples—not as the app to build on during a 24-hour event.

---

## 6. K8sGPT

**Match score: 43/100**  
**Assessment confidence: 0.88 (high)**

**Repository:** [k8sgpt-ai/k8sgpt](https://github.com/k8sgpt-ai/k8sgpt)

**What it covers**
- Kubernetes scanning and analyzers that identify and explain cluster issues in plain language.
- AI-provider integrations that enrich analyzer findings.
- CLI and operator modes for diagnosis/triage.

**Best ideas to study**
- Keep deterministic analyzers responsible for discovering facts, then use AI to explain or contextualize them.
- Separate analyzer outputs from natural-language explanation.
- Consider local-model/provider flexibility when designing an AI adapter.

**Important gaps versus the brief**
- Its primary focus is Kubernetes diagnosis, not a multi-signal incident workflow based on raw request observations, trace/log/metric evidence joins, config-diff attribution, per-service SLO budgets, or a full approval/remediation/verification lifecycle.
- A cluster analyzer finding is not sufficient proof that the service named in an error is the root cause.

**Use it for:** Analyzer-plus-AI separation and diagnostic explanation patterns.

---

## Cross-repository takeaways

| Hackathon need | References to inspect | What to borrow |
|---|---|---|
| AI investigation and typed evidence queries | HolmesGPT | Agent loop, query tools, bounded outputs, investigation narrative |
| Alert grouping and operator actions | Robusta | Grouping, enrichment, playbooks, routing |
| Kubernetes diagnosis | K8sGPT | Deterministic analyzer findings with AI explanation |
| Distributed traces and telemetry pipeline | OpenTelemetry Demo | Context propagation, service graph, Collector configuration patterns |
| SLOs, error budgets, burn rates | Sloth and Pyrra | Configurable SLO definitions, multi-window calculations, budget-focused UI |

## Recommended adaptation for the hackathon

1. Implement the challenge's domain rules from its brief and fixtures; do not hard-code scenario IDs or copy a repository's default SLO windows.
2. Keep the SLO evaluator, dependency graph, evidence validation, incident transitions, and action safety gates deterministic.
3. Use an AI adapter for semantic log interpretation, change-intent context, and operator-facing explanations. Require cited evidence IDs and route unsupported claims to `NEEDS_REVIEW`.
4. Make the UI show distinct rates: raw attempt/dashboard rate, policy-computed user-visible SLI, and separately reported canary/mesh-shed impact.
5. Demonstrate both permitted actions and refusals. An executed action is not recovery; verify the indicator and require a human closure.
6. Study the repositories selectively. They are references for patterns and technology choices, not proof that their full architectures fit a 24-hour build or that their code satisfies the hackathon acceptance checks.

## Verification pass (2026-12-04)

Each repo's README and docs were rechecked. The concrete ideas we adopted, with owners, are in `plan.md` §23A (X1–X10). Corrections and specifics found:

- **HolmesGPT:** "read-only by design, respects RBAC", but it also ships a Kubernetes Remediation (MCP) toolset and can open GitHub PRs. The docs page "Tool Execution Safety" only describes a per-subprocess memory cap (`ulimit -v`), not approval gates. So it is **not** a model for R11/R16 approvals. LLM summarisation of tool output (`llm_summarize`) is documented as legacy and lossy, and oversized results now spill to disk. Evals are `test_case.yaml` files (`user_prompt`, `expected_output` list, `tags`, `mocked_date`) scored by an LLM judge.
- **Sloth:** the generated names are `slo:sli_error:ratio_rate{5m,30m,1h,2h,6h,1d,3d,30d}`, `slo:objective:ratio`, `slo:error_budget:ratio`, `slo:current_burn_rate:ratio`, `slo:period_burn_rate:ratio` and `slo:period_error_budget_remaining:ratio`. The alert ladder is page 5m/1h ×14.4 and 30m/6h ×6, ticket 2h/1d ×3 and 6h/3d ×1. This matches our fixed ladder.
- **Pyrra:** the list is sorted by remaining error budget, and the detail page leads with Objective, Availability and Error Budget, plus a budget-over-time graph and RED graphs. The README does not list its alert windows.
- **Robusta:** the README describes grouping (Slack threads), enrichment (pod logs, graphs) and change tracking only at feature level, with no mechanics.
- **K8sGPT:** `--anonymize` masks object names and restores them in the answer. Coverage is partial (events, pods and logs are not masked).
- **OTel Demo:** 22 `flagd` fault flags, including `aiRunawayAgent` and `aiSlowResponse` for agent faults and percentage variants for `paymentFailure`/`cartFailure`. Note that `productCatalogFailure` never activates as written. The base collector config uses `span_metrics` plus `redaction` and `transform/redact_sensitive_data` processors, and has no servicegraph connector.

## Sources

Public repository pages and README files:

- [HolmesGPT README](https://github.com/HolmesGPT/holmesgpt#readme)
- [Sloth README](https://github.com/slok/sloth#readme)
- [Pyrra README](https://github.com/prometheus-community/pyrra#readme)
- [Robusta README](https://github.com/robusta-dev/robusta#readme)
- [OpenTelemetry Demo README](https://github.com/open-telemetry/opentelemetry-demo#readme)
- [K8sGPT README](https://github.com/k8sgpt-ai/k8sgpt#readme)
