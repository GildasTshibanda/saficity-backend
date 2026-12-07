import pytest

from app.domain.enums import ReportStatus as S
from app.domain.status_machine import InvalidTransition, ensure_transition


@pytest.mark.parametrize("src,dst", [
    (S.PENDING, S.VALIDATED), (S.PENDING, S.REJECTED),
    (S.VALIDATED, S.IN_PROGRESS), (S.VALIDATED, S.REJECTED), (S.IN_PROGRESS, S.REJECTED),
])
def test_manual_transitions_allowed(src, dst):
    ensure_transition(src, dst)


@pytest.mark.parametrize("src,dst", [
    (S.PENDING, S.IN_PROGRESS), (S.PENDING, S.RESOLVED), (S.VALIDATED, S.RESOLVED),
    (S.IN_PROGRESS, S.RESOLVED),  # clôture directe refusée via PATCH
    (S.RESOLVED, S.REJECTED), (S.REJECTED, S.VALIDATED),
])
def test_manual_transitions_refused(src, dst):
    with pytest.raises(InvalidTransition):
        ensure_transition(src, dst)


def test_resolve_allowed_only_via_resolve_flow():
    ensure_transition(S.IN_PROGRESS, S.RESOLVED, manual=False)
