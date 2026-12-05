# ADR 001: Hexagonal core with typed ports

- **Status:** Accepted. Historical run/branch details are not current verification; see the maintained testing guide.
- **Requirements:** R4, R5, R17 (architecture), D6 (decision clock), D21 (capabilities)

## Context
The statement requires every numerical SLI/SLO decision, lifecycle transition, guard, authorization, idempotency check, budget and kill-switch check to be deterministic code that can be tested without a database, a network or a model. Two API instances and a worker must make identical decisions against one shared store. The runtime LLM proposes; it never decides.

## Decision
- `backend/src/ops/domain/` is pure Python. It imports only the stdlib and other domain modules: `plan`, `facts`, `ladder`, `guards`, `capabilities`, `incident`, `policy`, `lifecycle`, `errors`, `events` and `ports`. It has no FastAPI, psycopg, pydantic, YAML or clock access.
- `domain/ports.py` declares the `Transaction` and `TransactionalStore` protocols. These cover the load/version/append event stream, the `claim_key`/`settle_key` idempotency pair, versioned control rows, projections, corrections, the hourly quota and runs.
- `application/` holds the use cases:
  - `CommandService.dispatch` runs one command per transaction.
  - `Queries`, `RunService`, projection verify and the event bus also live here.
  - Its only dependencies are the ports, an injected clock, the `Policy` value and an id factory.
- `adapters/` implement the ports. These are `store/postgres.py`, `clock/` (wall, fixed, replay) and `policy_config.py`, which turns YAML into a validated `Policy`.
- `entrypoints/` (`api.py`, `routes.py`, `cli.py`, `bootstrap.py`) do the wiring and the HTTP/CLI mapping only. Routes resolve the demo actor and forward a command; they decide nothing.
- Time:
  - Every decision uses the incident's decision clock: `decision_time + (clock.now() - opened_at)` (D6).
  - Persistence stays UTC.
  - Wall-clock time is used only for operational stamps.

## Alternatives considered
- **Logic in route handlers (the FastAPI default).** Rejected. Tests would need HTTP and a database, and two API instances could drift apart.
- **An ORM model layer as the domain.** Rejected. It couples decisions to persistence and makes replay depend on table shape.
- **Prompt-driven guards.** Rejected by the statement. A model cannot be the authority for safety or arithmetic.

## Consequences
- The guard chain, ladder, capability matrix and lifecycle fold are unit-tested in milliseconds:
  - `tests/unit/test_guards.py`
  - `tests/unit/test_plan_ladder.py`
  - `tests/unit/test_capabilities.py`
  - `tests/unit/test_commands.py`
- The same `CommandService` runs on `tests/support/memory_store.py`, a test double for the port, and on PostgreSQL (`tests/integration/test_postgres_store.py`).
- `tests/architecture/test_domain_imports.py` fails the build if the domain imports a framework.
- Cost: one extra mapping layer (pydantic body → command dict) and a store protocol wide enough for every use case.
