"""History event types (statement §9 plus ours, plan.md §6). Events are append-only; never update or delete."""

from __future__ import annotations

OFFICIAL = (
    "incident_detected",
    "indicator_computed",
    "cause_attributed",
    "cause_declined",
    "severity_changed",
    "plan_proposed",
    "approval_requested",
    "action_executed",
    "action_replayed",
    "action_refused",
    "recovery_verified",
    "incident_resolved",
    "incident_escalated",
)
EXTENDED = (
    "stage_started",
    "stage_completed",
    "stage_stopped",
    "evidence_gap",
    "guard_rejected",
    "injection_flagged",
    "attribution_confirmed",
    "human_corrected",
    "approval_granted",
    "approval_rejected",
    "approval_expired",
    "plan_edited",
    "autonomy_changed",
    "kill_switch_changed",
    "takeover",
    "saga_step",
    "saga_compensated",
    "verification_failed",
    "incident_reopened",
    "recurrence_linked",
    "adapter_degraded",
    "adapter_recovered",
    "agent_step",
    "agent_budget_exceeded",
    "correction_reused",
    "alert_fired",
    "alert_cleared",
    # stream 3A additions (announced in PROGRESS.md integration log)
    "action_accepted",  # execute command accepted: the outbox row for the worker is written in the same transaction
    "change_observed",  # a change to a target object seen after attribution (feeds the human-recency re-check)
    "verification_pending",  # post-action facts still unknown: stays VERIFYING, any earlier verification is void
    "incident_resumed",  # a human resumes an ESCALATED incident (the escalation reason is kept)
    "control_flag_changed",  # a runtime fault flag in `control` (plan.md §23A X2)
    "run_started",  # POST /runs accepted; request rows stored for recompute
    # stream 3B additions
    "pr_reviewed",  # a platform human approved or rejected the exact diff digest of a remediation PR (R11)
    # stream 2 additions (issue #5, announced in CHANGELOG-issue5.md)
    "provider_fallback",  # the primary model failed (e.g. json_validate_failed) and a later provider in the chain answered
    # roadmap #1 / #2 additions (announced in PROGRESS.md integration log)
    "alert_received",  # a firing alert claimed (fingerprint + startsAt) in the same transaction as the run it started
)
ALL = frozenset(OFFICIAL + EXTENDED)
