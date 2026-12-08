import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.domain.enums import PUBLIC_STATUSES
from app.models import Report
from app.schemas.reports import ReportPublic, ReportPublicDetail

router = APIRouter(prefix="/api/reports", tags=["Signalements"])


@router.post("", status_code=503)
def create_report(
    description: str = Form(..., min_length=1, max_length=1000),
    latitude: float = Form(..., ge=-90, le=90),
    longitude: float = Form(..., ge=-180, le=180),
    photo: UploadFile = File(...),
):
    """Création désactivée jusqu'à la configuration du stockage privé des photos."""
    raise HTTPException(
        status_code=503,
        detail=(
            "Le stockage privé des photos n'est pas encore configuré. "
            "Aucun signalement n'a été enregistré."
        ),
    )


@router.get("", response_model=list[ReportPublic])
def list_public_reports(
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    offset = (page - 1) * size
    return db.scalars(
        select(Report)
        .where(Report.status.in_(PUBLIC_STATUSES))
        .order_by(Report.created_at.desc())
        .offset(offset)
        .limit(size)
    ).all()


@router.get("/{report_id}")
def get_public_report(
    report_id: uuid.UUID,
    db: Session = Depends(get_db),
):
    report = db.get(Report, report_id)
    if report is None:
        raise HTTPException(status_code=404, detail="Signalement introuvable")

    if report.status in PUBLIC_STATUSES:
        return ReportPublic.model_validate(report)

    # Pour un signalement non approuvé, ne jamais renvoyer description,
    # coordonnées ou photo.
    return ReportPublicDetail.model_validate(report)

