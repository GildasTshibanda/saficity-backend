from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from jose import jwt
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.auth import get_current_agent, require_moderator
from app.core.config import get_settings
from app.db import get_db
from app.domain.enums import AgentRole, ReportStatus
from app.domain.status_machine import InvalidTransition, ensure_transition
from app.models import Agent, Report, ReportEvent
from app.schemas.auth import LoginRequest, LoginResponse
from app.schemas.reports import ReportAdmin, ReportStats, ReportStatusUpdate
from app.services.password_hasher import Argon2idPasswordHasher
from app.services.photo_storage import R2Storage

router = APIRouter(prefix="/api/admin", tags=["Administration"])


def _photo_url(photo_key: str) -> str | None:
    try:
        return R2Storage().presigned_url(photo_key)
    except RuntimeError:
        # L'administration reste consultable si R2 n'est pas configuré.
        return None


def _admin_report(report: Report) -> ReportAdmin:
    return ReportAdmin.model_validate(report).model_copy(
        update={"photo_url": _photo_url(report.photo_key)}
    )


@router.post("/login", response_model=LoginResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    normalized_login = payload.login.strip().lower()

    agent = db.scalar(
        select(Agent).where(
            Agent.login == normalized_login,
            Agent.is_active.is_(True),
        )
    )

    # Même message pour un login inconnu et un mot de passe incorrect.
    if agent is None or not Argon2idPasswordHasher().verify(
        agent.password_hash,
        payload.password,
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Identifiants invalides",
        )

    settings = get_settings()
    now = datetime.now(timezone.utc)
    agent.last_login_at = now
    db.commit()

    token = jwt.encode(
        {
            "sub": str(agent.id),
            "role": agent.role.value,
            "exp": int(now.timestamp()) + settings.jwt_expire_minutes * 60,
        },
        settings.jwt_secret,
        algorithm="HS256",
    )

    return LoginResponse(access_token=token)


@router.get("/reports", response_model=list[ReportAdmin])
def list_admin_reports(
    report_status: ReportStatus | None = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
    agent: Agent = Depends(get_current_agent),
    db: Session = Depends(get_db),
):
    query = select(Report)

    if report_status is not None:
        query = query.where(Report.status == report_status)

    reports = db.scalars(
        query.order_by(Report.created_at.desc())
        .offset((page - 1) * size)
        .limit(size)
    ).all()

    return [_admin_report(report) for report in reports]


@router.get("/stats", response_model=ReportStats)
def get_admin_stats(
    agent: Agent = Depends(get_current_agent),
    db: Session = Depends(get_db),
):
    counts = db.execute(
        select(Report.status, func.count())
        .group_by(Report.status)
    ).all()

    by_status = {report_status.value: 0 for report_status in ReportStatus}
    for report_status, count in counts:
        by_status[report_status.value] = count

    return ReportStats(total=sum(by_status.values()), by_status=by_status)


@router.patch(
    "/reports/{report_id}/status",
    response_model=ReportAdmin,
)
def update_report_status(
    report_id: UUID,
    payload: ReportStatusUpdate,
    agent: Agent = Depends(require_moderator),
    db: Session = Depends(get_db),
):
    report = db.scalar(
        select(Report)
        .where(Report.id == report_id)
        .with_for_update()
    )
    if report is None:
        raise HTTPException(status_code=404, detail="Signalement introuvable")

    target_status = ReportStatus(payload.status)

    try:
        ensure_transition(report.status, target_status, manual=True)
    except InvalidTransition as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    category = payload.category
    if category is not None:
        category = category.strip()
        if not category:
            raise HTTPException(
                status_code=422,
                detail="La catégorie ne peut pas être vide.",
            )

    previous_status = report.status
    report.status = target_status

    if category is not None:
        report.category = category

    db.add(
        ReportEvent(
            report_id=report.id,
            agent_id=agent.id,
            from_status=previous_status,
            to_status=target_status,
            category=report.category,
        )
    )

    try:
        db.commit()
        db.refresh(report)
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Le changement de statut n'a pas pu être enregistré.",
        ) from exc

    return _admin_report(report)
