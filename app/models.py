"""Modèles SQLAlchemy 2.0 (tables Neon).

Les invariants critiques sont garantis par la base elle-même (CHECK, FK,
index uniques partiels, trigger de transitions) et pas seulement par le code.
"""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger, Boolean, CheckConstraint, DateTime, Enum, ForeignKey, Identity,
    Index, Numeric, String, Text, func, text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.domain.enums import AgentRole, AttemptStatus, ReportStatus, VerificationOutcome


def _pg_enum(enum_cls, name: str) -> Enum:
    # Stocke la *valeur* ("in_progress") et non le nom Python ("IN_PROGRESS").
    return Enum(enum_cls, name=name, values_callable=lambda e: [m.value for m in e],
                validate_strings=True)


report_status_enum = _pg_enum(ReportStatus, "report_status")
agent_role_enum = _pg_enum(AgentRole, "agent_role")
verification_outcome_enum = _pg_enum(VerificationOutcome, "verification_outcome")
attempt_status_enum = _pg_enum(AttemptStatus, "attempt_status")

UUID_PK = dict(primary_key=True, server_default=text("gen_random_uuid()"))
NOW = dict(server_default=func.now(), nullable=False)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), **NOW)
    # Mis à jour par le trigger `set_updated_at` (fiable même hors ORM).
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), **NOW)


class Agent(TimestampMixin, Base):
    __tablename__ = "agents"
    __table_args__ = (
        CheckConstraint("login = lower(btrim(login)) AND length(login) BETWEEN 3 AND 64",
                        name="login_normalized"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), **UUID_PK)
    login: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)  # Argon2id
    role: Mapped[AgentRole] = mapped_column(agent_role_enum, nullable=False,
                                            server_default=AgentRole.AGENT.value)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Report(TimestampMixin, Base):
    __tablename__ = "reports"
    __table_args__ = (
        CheckConstraint("length(btrim(description)) BETWEEN 1 AND 1000", name="description_len"),
        CheckConstraint("latitude BETWEEN -90 AND 90", name="latitude_range"),
        CheckConstraint("longitude BETWEEN -180 AND 180", name="longitude_range"),
        CheckConstraint("category IS NULL OR length(btrim(category)) BETWEEN 1 AND 64",
                        name="category_len"),
        CheckConstraint("length(photo_key) BETWEEN 1 AND 512", name="photo_key_len"),
        # Modération : filtre par statut, tri récent d'abord.
        Index("ix_reports_status_created_at", "status", text("created_at DESC")),
        # Carte publique : index partiel limité aux statuts approuvés.
        Index("ix_reports_public_created_at", text("created_at DESC"),
              postgresql_where=text("status IN ('validated','in_progress','resolved')")),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), **UUID_PK)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    latitude: Mapped[Decimal] = mapped_column(Numeric(9, 6), nullable=False)
    longitude: Mapped[Decimal] = mapped_column(Numeric(9, 6), nullable=False)
    # Clé d'objet dans le bucket S3/R2 privé. Jamais la photo ni un lien signé.
    photo_key: Mapped[str] = mapped_column(String(512), unique=True, nullable=False)
    category: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[ReportStatus] = mapped_column(report_status_enum, nullable=False,
                                                 server_default=ReportStatus.PENDING.value)

    events: Mapped[list["ReportEvent"]] = relationship(
        back_populates="report", order_by="ReportEvent.id", passive_deletes=True)


class ReportEvent(Base):
    """Historique immuable (append-only) des changements de statut."""
    __tablename__ = "report_events"
    __table_args__ = (
        CheckConstraint("from_status IS DISTINCT FROM to_status", name="status_changes"),
        # Seul l'événement de création (from_status NULL) peut être anonyme.
        CheckConstraint("agent_id IS NOT NULL OR from_status IS NULL", name="agent_required"),
        # Une clôture est forcément vérifiée par Halisi et rattachée à un agent.
        CheckConstraint(
            "to_status <> 'resolved' OR (verification_outcome IS NOT DISTINCT FROM 'verified' AND agent_id IS NOT NULL)",
            name="resolved_is_verified"),
        CheckConstraint("verification_outcome IS NULL OR to_status = 'resolved'",
                        name="verification_only_on_resolve"),
        Index("ix_report_events_report_id_created_at", "report_id", "created_at"),
        Index("ix_report_events_agent_id", "agent_id"),
        # Anti-doublon : une seule clôture par signalement, garanti par la base.
        Index("uq_report_events_one_resolution", "report_id", unique=True,
              postgresql_where=text("to_status = 'resolved'")),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    report_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("reports.id", ondelete="CASCADE"), nullable=False)
    agent_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("agents.id", ondelete="RESTRICT"))
    from_status: Mapped[ReportStatus | None] = mapped_column(report_status_enum)
    to_status: Mapped[ReportStatus] = mapped_column(report_status_enum, nullable=False)
    category: Mapped[str | None] = mapped_column(String(64))  # catégorie attribuée à ce moment
    verification_outcome: Mapped[VerificationOutcome | None] = mapped_column(
        verification_outcome_enum)
    verification_ref: Mapped[str | None] = mapped_column(String(128))  # référence Halisi
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), **NOW)

    report: Mapped[Report] = relationship(back_populates="events")


class ResolutionAttempt(Base):
    """Tentative de clôture vérifiée (Halisi).

    Permet de lier le résultat Halisi à *cet* agent et *cette* tentative,
    de réessayer après un échec et de rendre la clôture idempotente.
    """
    __tablename__ = "resolution_attempts"
    __table_args__ = (
        CheckConstraint("expires_at > created_at", name="expiry_after_creation"),
        CheckConstraint("(status = 'pending') = (completed_at IS NULL)", name="completed_consistency"),
        # Une seule tentative en cours par signalement.
        Index("uq_resolution_attempts_one_pending", "report_id", unique=True,
              postgresql_where=text("status = 'pending'")),
        Index("ix_resolution_attempts_report_id", "report_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), **UUID_PK)
    report_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("reports.id", ondelete="CASCADE"), nullable=False)
    agent_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("agents.id", ondelete="RESTRICT"), nullable=False)
    # Clé fournie par le client (header Idempotency-Key) : une requête rejouée => même tentative.
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    status: Mapped[AttemptStatus] = mapped_column(attempt_status_enum, nullable=False,
                                                  server_default=AttemptStatus.PENDING.value)
    outcome: Mapped[VerificationOutcome | None] = mapped_column(verification_outcome_enum)
    halisi_ref: Mapped[str | None] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), **NOW)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now() + interval '5 minutes'"))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
