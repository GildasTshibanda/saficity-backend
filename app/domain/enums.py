"""Vocabulaire métier, indépendant de toute technologie (aucun import SQLAlchemy)."""

from enum import StrEnum


class ReportStatus(StrEnum):
    PENDING = "pending"
    VALIDATED = "validated"
    IN_PROGRESS = "in_progress"
    RESOLVED = "resolved"
    REJECTED = "rejected"


# Statuts visibles sur la carte publique.
PUBLIC_STATUSES: frozenset[ReportStatus] = frozenset(
    {ReportStatus.VALIDATED, ReportStatus.IN_PROGRESS, ReportStatus.RESOLVED}
)


class AgentRole(StrEnum):
    ADMIN = "admin"    # gère les agents + modération
    AGENT = "agent"    # modère et clôture
    VIEWER = "viewer"  # lecture seule (ne peut pas changer un statut)


class VerificationOutcome(StrEnum):
    """Résultat minimal d'une vérification Halisi (jamais de donnée biométrique)."""
    VERIFIED = "verified"
    REJECTED = "rejected"
    ERROR = "error"
    TIMEOUT = "timeout"


class AttemptStatus(StrEnum):
    PENDING = "pending"
    VERIFIED = "verified"
    FAILED = "failed"
    EXPIRED = "expired"
