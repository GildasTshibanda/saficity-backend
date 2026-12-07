"""Machine à états des signalements (pattern State, en version table de transitions).

Source unique de vérité côté Python. La même règle est appliquée par un trigger
PostgreSQL (défense en profondeur) : voir alembic/versions/0001_initial_schema.py.
"""

from app.domain.enums import ReportStatus as S

ALLOWED_TRANSITIONS: dict[S, frozenset[S]] = {
    S.PENDING: frozenset({S.VALIDATED, S.REJECTED}),
    S.VALIDATED: frozenset({S.IN_PROGRESS, S.REJECTED}),
    S.IN_PROGRESS: frozenset({S.RESOLVED, S.REJECTED}),
    S.RESOLVED: frozenset(),  # état terminal
    S.REJECTED: frozenset(),  # état terminal
}

# Transitions autorisées via PATCH /status. La clôture passe obligatoirement
# par POST /resolve (vérification Halisi).
MANUAL_TRANSITIONS: dict[S, frozenset[S]] = {
    src: dsts - {S.RESOLVED} for src, dsts in ALLOWED_TRANSITIONS.items()
}


class InvalidTransition(ValueError):
    def __init__(self, current: S, target: S) -> None:
        super().__init__(f"Transition interdite : {current} -> {target}")
        self.current, self.target = current, target


def ensure_transition(current: S, target: S, *, manual: bool = True) -> None:
    table = MANUAL_TRANSITIONS if manual else ALLOWED_TRANSITIONS
    if target not in table[current]:
        raise InvalidTransition(current, target)
