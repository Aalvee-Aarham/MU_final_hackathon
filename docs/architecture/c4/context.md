# C4 level 1: system context

Cha-Bagan Ops AI as one box, its operators and external systems. Monitored targets are local and synthetic; a configured reasoning provider may be remote. No customer data or real cluster writes are used.

```mermaid
C4Context
  title Cha-Bagan Ops AI: system context
  Person(sre, "SRE on call", "Reviews attribution, plans, approves rung-1 actions, closes incidents")
  Person(plat, "Platform engineer", "Approves risky rungs (R11) and reviews revert PRs")
  System(ops, "Cha-Bagan Ops AI", "Detects SLO impact, attributes cause, plans, executes once, verifies, records every decision")
  System_Ext(tel, "Telemetry backends", "OTel Collector, Prometheus, Tempo, Loki (local)")
  System_Ext(git, "GitOps repository", "Local bare git repo holding mesh config")
  System_Ext(plant, "Simulated mesh plant", "Seeded model of the Envoy/Istio target and its Argo/Flux controllers; provenance=simulated")
  System_Ext(llm, "LLM provider", "Runtime reasoning (server-side provider chain; labelled rules fallback)")
  System_Ext(fix, "Organizer fixtures", "Read-only scenario inputs")
  Rel(sre, ops, "Uses", "local HTTP via LB :8080")
  Rel(plat, ops, "Approves, reviews PRs", "local HTTP via LB :8080")
  Rel(ops, tel, "Exports own spans/metrics; queries SLIs", "OTLP/HTTP, PromQL")
  Rel(ops, git, "Branch, PR record, merge --no-ff", "git CLI")
  Rel(ops, plant, "Dry-run, apply, inspect, compensate", "adapter port")
  Rel(ops, llm, "Evidence-bound reasoning", "HTTPS")
  Rel(ops, fix, "Reads", "files")
```

| External system | Real or simulated here | Adapter |
|---|---|---|
| Telemetry backends | real binaries when installed (`infra/BINARIES.md`); otherwise in-memory and labelled degraded | `backend/src/ops/adapters/telemetry/` |
| GitOps repository | real local git repository (PR hosting, CI and controller sync simulated) | `backend/src/ops/adapters/remediation/gitpr/` |
| Mesh plant and controllers | simulated model ([ADR 004](../adr/004-gitops-safe-remediation.md), [plant](../simulated-plant.md)) | `backend/src/ops/adapters/remediation/plant/` |
| LLM provider | real call when configured; rules fallback is labelled non-AI | `backend/src/ops/adapters/reasoning/llm/` |
| Fixtures | organizer files, never edited | — |
