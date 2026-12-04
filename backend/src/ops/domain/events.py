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
)
ALL = frozenset(OFFICIAL + EXTENDED)
