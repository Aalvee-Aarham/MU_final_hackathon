"""D21 capability matrix (plan.md §7.4): every cell, and the 403 detail that names who holds the capability."""

from __future__ import annotations

import pytest

from ops.domain.capabilities import Actor, require
from ops.domain.errors import DomainError

MATRIX = {
    "read": {"sre", "platform", "owner", "manager", "agent"},
    "review_attribution": {"sre", "platform", "owner"},
    "propose_plan": {"sre", "platform", "agent"},
    "edit_plan": {"sre", "platform"},
    "approve_mesh": {"platform"},
    "approve_other": {"sre", "platform"},
    "execute": {"sre", "platform", "agent"},
    "set_autonomy": {"sre", "platform"},
    "kill_switch": {"sre", "platform"},
    "takeover": {"sre", "platform"},
    "close": {"sre"},
}


@pytest.mark.parametrize("capability", sorted(MATRIX))
@pytest.mark.parametrize("role", ["sre", "platform", "owner", "manager", "agent"])
def test_matrix_cell(capability, role):
    actor = Actor("u1", role, "payments-api" if role == "owner" else None)
    if role in MATRIX[capability]:
        require(actor, capability)
    else:
        with pytest.raises(DomainError) as e:
            require(actor, capability)
        assert e.value.code == "FORBIDDEN_ROLE" and "held by" in e.value.detail


def test_owner_only_for_their_own_service():
    require(Actor("o", "owner", "payments-api"), "review_attribution", service="payments-api")
    with pytest.raises(DomainError):
        require(Actor("o", "owner", "kyc-service"), "review_attribution", service="payments-api")


def test_agent_can_never_approve_or_close():
    for capability in ("approve_mesh", "approve_other", "close", "set_autonomy", "kill_switch"):
        with pytest.raises(DomainError):
            require(Actor("agent", "agent"), capability)


def test_unknown_role_or_missing_id_is_rejected():
    for args in (("u", "root"), ("", "sre")):
        with pytest.raises(DomainError) as e:
            Actor(*args)
        assert e.value.code == "FORBIDDEN_ROLE"
