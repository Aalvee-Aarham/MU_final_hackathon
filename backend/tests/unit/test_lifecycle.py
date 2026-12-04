from itertools import pairwise

import pytest

from ops.domain.errors import DomainError
from ops.domain.lifecycle import Status as S
from ops.domain.lifecycle import check


def test_forward_path_is_legal():
    path = [S.DETECTED, S.ATTRIBUTING, S.ATTRIBUTED, S.PLANNING, S.EXECUTING, S.VERIFYING]
    for a, b in pairwise(path):
        check(a, b)
    check(S.VERIFYING, S.RESOLVED, has_verification=True, has_closure=True)


def test_executing_cannot_jump_to_resolved():
    with pytest.raises(DomainError) as e:
        check(S.EXECUTING, S.RESOLVED)
    assert e.value.code == "INVALID_TRANSITION"


def test_closure_without_verification_is_refused():
    with pytest.raises(DomainError) as e:
        check(S.VERIFYING, S.RESOLVED, has_closure=True)
    assert e.value.code == "VERIFICATION_REQUIRED"
