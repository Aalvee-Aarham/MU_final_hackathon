# 01 — Product, topology and lifecycle

Source: statement §§2–4, 8–9, 17–21. Product: evidence-first incident commander for fictional Kolapata Pay, not live payments or production infrastructure. Core journeys: see burn, determine affected path, review exact cause/evidence, approve or hold recovery, see actual verification, close and review. Local execution acceptable; English mandatory, Bangla optional.

## Service directory
| Service | Owner | Role |
|---|---|---|
| gateway-edge | TEAM-PLATFORM | authoritative user edge |
| payments-api | TEAM-PAYMENTS | caller; six replicas baseline |
| ledger-service | TEAM-LEDGER | upstream ledger |
| kyc-service | TEAM-RISK | edge dependency |
| fx-rates-service | TEAM-PLATFORM | edge dependency |
| fx-rates-cache | TEAM-PLATFORM | distinct internal dependency, never fuzzy-match sibling |
| settlement-service | TEAM-SETTLEMENT | internal batch |
| notification-service | TEAM-PLATFORM | best-effort internal |

Edge graph gateway-edge → payments-api → ledger/kyc/fx-rates-service. Do not add impact just because services share owner or namespace. Advanced alert storm may mention other fictional services; ingest discovered records without inventing relationships. Directory identity = namespace/kind/name/route/subset with explicit aliases from source labels. Unknown remains unknown. Objects include DestinationRules for ledger stable/canary and FX service/cache, VirtualService/payments-to-ledger, Deployment/payments-api, Service/ledger-service, Rollout/payments-api. Controller ownership belongs to target repo/path/object, not globally. Repositories infra/mesh, infra/services.

## Roles (seeded demo roles sufficient)
SRE: incident triage, confirm attribution, propose actions, verify and close; Platform engineer: mesh/GitOps plans, approval as configured; Service owner: review/correct own cause; Manager: read-only budget and review. Suggested permissions, not official role matrix: use explicit server-side role capabilities and scope checks; approval requires named eligible human; model is never human. Show role switching for demo, no production auth required. Team leader controls development freeze, not confused with runtime agent role.

## State machine (official §9)
DETECTED → ATTRIBUTING → ATTRIBUTED or NEEDS_REVIEW; NEEDS_REVIEW → ATTRIBUTING after operator supplies info; ATTRIBUTED → PLANNING → AWAITING_APPROVAL or EXECUTING; approval → EXECUTING, rejection → NEEDS_REVIEW; EXECUTING → VERIFYING; failed verification → PLANNING (bounded), or ESCALATED; VERIFYING → RESOLVED only with verified recovery AND human closure; PLANNING/EXECUTING/VERIFYING → ESCALATED on refusal/failure; ESCALATED → PLANNING on human resume; RESOLVED → ATTRIBUTING on recorded reopening. Store processing progress independently of human decisions. An attribution proposal is not confirmed; execution success is not recovery. Stop early with recorded reason if healthy, evidence insufficient, or guard refuses. No incident for normal data unless an anomaly exists; canary/pod anomaly may be SEV-2 even with healthy SLI.

SEV-1 real user burn meeting configured dual-window paging threshold; SEV-2 subset degradation (pod/canary/route/internal); SEV-3 anomaly without measured impact; UNATTRIBUTED insufficient cause evidence (preserve independent impact and page decision even if cause unknown). Same failure after closure creates new linked recurrence; reopening preserves old closure. Preserve all observations and evidence when linking/merging. No silent timestamp changes. Distinguish no-data from healthy.
