"""R4 planner and plan digest: least-invasive rung per mechanism, skipped-rung reasons, digest stability, and edits
that produce a new digest (which is what invalidates an older approval)."""

from __future__ import annotations

from dataclasses import replace

import pytest
from support import fixture_facts as ff

from ops.adapters import policy_config
from ops.domain import ladder
from ops.domain.facts import Candidate
from ops.domain.plan import Plan, plan_from_dict
from ops.domain.policy import Policy

POLICY = policy_config.load()


def cand(mechanism: str = "config_capacity_limit") -> Candidate:
    return Candidate.from_mapping(
        ff.candidate(
            [
                {
                    "target": {
                        "kind": "DestinationRule",
                        "name": "ledger",
                        "repository": "infra/mesh",
                        "path": "dr/ledger.yaml",
                    },
                    "field": "tcp.maxConnections",
                    "previous": "200",
                    "current": "20",
                    "commit": "c1",
                    "principal": "p@x",
                    "principal_kind": "human",
                    "committed_at": "2026-12-03T01:55:00+06:00",
                    "message": "cap",
                }
            ],
            mechanism=mechanism,
        )
    )


def test_config_cause_rolls_back_and_explains_each_skipped_rung():
    plan = ladder.propose("INC-1", "INC-1:plan1", 1, cand(), POLICY, "sre")
    a = plan.actions[0]
    assert a.rung == "roll_back"
    assert [s.rung for s in plan.skipped] == ["retry_with_backoff", "refresh", "circuit_break", "fall_back"]
    assert "amplification" in plan.skipped[0].reason
    assert [(c.path, c.expected_current, c.desired) for c in a.changes] == [("tcp.maxConnections", "20", "200")]
    assert [(c.expected_current, c.desired) for c in a.undo] == [("200", "20")]
    assert (a.idempotency_class, a.reversible, a.required_autonomy, a.channel) == (
        "idempotent",
        True,
        "L2",
        "out_of_band",
    )


@pytest.mark.parametrize(
    "mechanism,rung",
    [
        ("retry_storm", "circuit_break"),
        ("pod_crash", "quarantine"),
        ("dependency_failure", "escalate"),
        ("never-heard-of-it", "escalate"),
    ],
)
def test_least_invasive_valid_rung_per_mechanism(mechanism, rung):
    assert ladder.propose("I", "p", 1, cand(mechanism), POLICY, "sre").actions[0].rung == rung


def test_target_is_the_attributed_object_never_the_calling_service():
    a = ladder.propose("I", "p", 1, cand("retry_storm"), POLICY, "sre").actions[0]
    assert (a.target.kind, a.target.name) == ("DestinationRule", "ledger")


def test_forced_rung_records_why_lower_rungs_were_not_chosen():
    plan = ladder.propose("I", "p", 1, cand(), POLICY, "sre", "open_revert_pr")
    assert plan.actions[0].channel == "git" and plan.actions[0].required_autonomy == "L1"
    assert all("open_revert_pr" in s.reason for s in plan.skipped)
    with pytest.raises(ValueError):
        ladder.propose("I", "p", 1, cand(), POLICY, "sre", "restart_everything")


def test_escalate_has_no_target_effect():
    a = ladder.propose("I", "p", 1, cand("dependency_failure"), POLICY, "sre").actions[0]
    assert (a.channel, a.changes, a.target.location) == ("none", (), None)


def test_digest_is_stable_and_round_trips():
    p = ladder.propose("INC-1", "p1", 1, cand(), POLICY, "sre")
    again = plan_from_dict(p.to_dict())
    assert again.digest == p.digest and again == p


def test_digest_binds_the_incident():
    p = ladder.propose("INC-1", "p1", 1, cand(), POLICY, "sre")
    assert replace(p, incident_id="INC-2").digest != p.digest


def test_edit_changes_digest_and_version_but_keeps_target():
    p = ladder.propose("INC-1", "p1", 1, cand(), POLICY, "sre")
    e = p.edited(
        "p2",
        [{"action_id": p.actions[0].action_id, "changes": [{"path": "tcp.maxConnections", "desired": "150"}]}],
        "pat",
    )
    assert (e.version, e.plan_id, e.proposed_by) == (2, "p2", "pat")
    assert e.digest != p.digest and e.actions[0].target == p.actions[0].target
    assert e.actions[0].changes[0].desired == "150"


def test_edit_rejects_unknown_actions_and_fields():
    p = ladder.propose("INC-1", "p1", 1, cand(), POLICY, "sre")
    with pytest.raises(KeyError):
        p.edited("p2", [{"action_id": "nope"}], "pat")
    with pytest.raises(KeyError):
        p.edited("p2", [{"action_id": p.actions[0].action_id, "changes": [{"path": "other", "desired": "1"}]}], "pat")


def test_unknown_previous_value_makes_reversibility_unknown():
    c = cand()
    c = replace(c, changes=(replace(c.changes[0], previous=None),))
    assert ladder.propose("I", "p", 1, c, POLICY, "sre").actions[0].reversible is None


def test_policy_validation_rejects_bad_configs():
    raw = __import__("yaml").safe_load((policy_config.CONFIG_DIR / "policy.yaml").read_text())
    for mutate in (
        lambda d: d["guards"].pop(),
        lambda d: d["mechanisms"].pop("unknown"),
        lambda d: d["mechanisms"]["retry_storm"].update(valid=["teleport"]),
        lambda d: d["ladder"]["refresh"].update(autonomy="L9"),
    ):
        bad = __import__("copy").deepcopy(raw)
        mutate(bad)
        with pytest.raises((ValueError, KeyError)):
            Policy.from_mapping(bad)


def test_plan_type_is_frozen():
    p: Plan = ladder.propose("I", "p", 1, cand(), POLICY, "sre")
    with pytest.raises(AttributeError):
        p.version = 9  # type: ignore[misc]
