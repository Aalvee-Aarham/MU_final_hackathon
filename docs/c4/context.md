# C4 level 1: system context

Cha-Bagan Ops AI as one box, the people who use it and the systems it talks to. Every external system is local and synthetic (AGENTS.md: demo targets only, no customer data).

```mermaid
C4Context
  title Cha-Bagan Ops AI: system context
  Person(sre, "SRE on call", "Reviews attribution, plans, approves rung-1 actions, closes incidents")
  Person(plat, "Platform engineer", "Approves risky rungs (R11) and reviews revert PRs")
  System(ops, "Cha-Bagan Ops AI", "Detects SLO impact, attributes cause, plans, executes once, verifies, records every decision")
  System_Ext(tel, "Telemetry backends", "OTel Collector, Prometheus, Tempo, Loki (local)")
  System_Ext(git, "GitOps repository", "Local bare git repo holding mesh config")
  System_Ext(plant, "Simulated mesh plant", "Seeded model of the Envoy/Istio target and its Argo/Flux controllers; provenance=simulated")
  System_Ext(llm, "LLM provider", "Runtime reasoning (Stream 2)")
  System_Ext(fix, "Organizer fixtures", "Read-only scenario inputs")
  Rel(sre, ops, "Uses", "HTTPS via LB :8080")
  Rel(plat, ops, "Approves, reviews PRs", "HTTPS via LB :8080")
  Rel(ops, tel, "Exports own spans/metrics; queries SLIs", "OTLP/HTTP, PromQL")
  Rel(ops, git, "Branch, PR record, merge --no-ff", "git CLI")
  Rel(ops, plant, "Dry-run, apply, inspect, compensate", "adapter port")
  Rel(ops, llm, "Evidence-bound reasoning", "HTTPS")
  Rel(ops, fix, "Reads", "files")
```

| External system | Real or simulated here | Owner |
|---|---|---|
| Telemetry backends | real binaries when installed (`infra/BINARIES.md`); otherwise in-memory and labelled degraded | Stream 3B |
| GitOps repository | real local git repository | Stream 3B |
| Mesh plant and controllers | simulated model (ADR 004) | Stream 3B |
| LLM provider | real call (Stream 2) | Stream 2 |
| Fixtures | organizer files, never edited | — |
