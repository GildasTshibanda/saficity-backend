"""Vérifie que la base refuse d'elle-même les données incohérentes."""

from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.domain.enums import AgentRole, ReportStatus, VerificationOutcome
from app.models import Agent, Report, ReportEvent, ResolutionAttempt


def _report(**kw) -> Report:
    base = dict(description="Dépôt sauvage avenue Kasavubu", latitude=Decimal("-11.664"),
                longitude=Decimal("27.479"), photo_key=f"reports/{uuid4()}.jpg")
    return Report(**(base | kw))


def _agent(db, login="agent.demo") -> Agent:
    a = Agent(login=login, password_hash="argon2id$fake", role=AgentRole.AGENT)
    db.add(a)
    db.flush()
    return a


def _fails(db, fn, exc=(IntegrityError, DBAPIError)):
    sp = db.begin_nested()
    with pytest.raises(exc):
        fn()
        db.flush()
    sp.rollback()


def test_report_defaults(db):
    r = _report()
    db.add(r)
    db.flush()
    db.refresh(r)
    assert r.id is not None and r.status == ReportStatus.PENDING and r.created_at


@pytest.mark.parametrize("kw", [
    {"latitude": Decimal("91")}, {"longitude": Decimal("-181")},
    {"description": "   "}, {"description": "x" * 1001},
])
def test_invalid_report_refused(db, kw):
    _fails(db, lambda: db.add(_report(**kw)))


def test_report_cannot_be_created_approved(db):
    _fails(db, lambda: db.add(_report(status=ReportStatus.VALIDATED)))


def test_db_enforces_transitions(db):
    r = _report()
    db.add(r)
    db.flush()

    def jump():
        r.status = ReportStatus.RESOLVED
    _fails(db, jump)
    db.refresh(r)

    for s in (ReportStatus.VALIDATED, ReportStatus.IN_PROGRESS, ReportStatus.RESOLVED):
        r.status = s
        db.flush()

    def reopen():
        r.status = ReportStatus.REJECTED
    _fails(db, reopen)


def test_updated_at_trigger(db):
    past = datetime(2026, 1, 1, tzinfo=timezone.utc)
    r = _report(created_at=past, updated_at=past)  # INSERT : le trigger UPDATE ne joue pas
    db.add(r)
    db.flush()
    r.category = "plastique"
    db.flush()
    db.refresh(r)
    assert r.updated_at > past


def test_single_resolution_and_verified_only(db):
    agent = _agent(db)
    r = _report()
    db.add(r)
    db.flush()

    _fails(db, lambda: db.add(ReportEvent(report_id=r.id, agent_id=agent.id,
                                          from_status=ReportStatus.IN_PROGRESS,
                                          to_status=ReportStatus.RESOLVED)))
    ok = dict(report_id=r.id, agent_id=agent.id, from_status=ReportStatus.IN_PROGRESS,
              to_status=ReportStatus.RESOLVED, verification_outcome=VerificationOutcome.VERIFIED)
    db.add(ReportEvent(**ok))
    db.flush()
    _fails(db, lambda: db.add(ReportEvent(**ok)))  # doublon de clôture


def test_anonymous_event_only_for_creation(db):
    r = _report()
    db.add(r)
    db.flush()
    db.add(ReportEvent(report_id=r.id, to_status=ReportStatus.PENDING))
    db.flush()
    _fails(db, lambda: db.add(ReportEvent(report_id=r.id, from_status=ReportStatus.PENDING,
                                          to_status=ReportStatus.VALIDATED)))


def test_events_are_append_only(db):
    r = _report()
    db.add(r)
    db.flush()
    db.add(ReportEvent(report_id=r.id, to_status=ReportStatus.PENDING))
    db.flush()
    _fails(db, lambda: db.execute(text("UPDATE report_events SET category = 'x'")))


def test_one_pending_attempt_per_report(db):
    agent = _agent(db)
    r = _report()
    db.add(r)
    db.flush()
    db.add(ResolutionAttempt(report_id=r.id, agent_id=agent.id, idempotency_key="k1"))
    db.flush()
    _fails(db, lambda: db.add(ResolutionAttempt(report_id=r.id, agent_id=agent.id,
                                                idempotency_key="k2")))


def test_agent_login_normalized_and_unique(db):
    _agent(db, "gildas")
    _fails(db, lambda: db.add(Agent(login="Gildas", password_hash="h")))
    _fails(db, lambda: db.add(Agent(login="gildas", password_hash="h")))
