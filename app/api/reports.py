import logging
import uuid
from decimal import Decimal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db import get_db
from app.domain.enums import PUBLIC_STATUSES, ReportStatus
from app.models import Report, ReportEvent
from app.schemas.reports import ReportCreated, ReportPublic, ReportPublicDetail
from app.services.photo import MAX_PHOTO_SIZE, normalize_photo
from app.services.photo_storage import R2Storage

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/reports", tags=["Signalements"])


def _storage_or_503() -> R2Storage:
    try:
        return R2Storage()
    except RuntimeError as exc:
        raise HTTPException(
            status_code=503,
            detail="Le stockage privé des photos n'est pas configuré.",
        ) from exc


@router.post("", response_model=ReportCreated, status_code=201)
def create_report(
    description: str = Form(..., min_length=1, max_length=1000),
    latitude: Decimal = Form(..., ge=-90, le=90),
    longitude: Decimal = Form(..., ge=-180, le=180),
    photo: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    description = description.strip()
    if not description:
        raise HTTPException(status_code=422, detail="La description ne peut pas être vide.")

    content = photo.file.read(MAX_PHOTO_SIZE + 1)
    if len(content) > MAX_PHOTO_SIZE:
        raise HTTPException(status_code=413, detail="La photo ne doit pas dépasser 5 Mo.")

    try:
        normalized_photo = normalize_photo(content)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    storage = _storage_or_503()
    report_id = uuid.uuid4()
    photo_key = f"reports/{report_id}.jpg"

    try:
        storage.upload(photo_key, normalized_photo)
    except Exception as exc:
        logger.exception("Échec du téléversement d'une photo vers R2")
        raise HTTPException(
            status_code=503,
            detail="Impossible de stocker la photo pour le moment.",
        ) from exc

    report = Report(
        id=report_id,
        description=description,
        latitude=latitude,
        longitude=longitude,
        photo_key=photo_key,
        status=ReportStatus.PENDING,
    )

    try:
        db.add(report)
        db.flush()
        db.add(
            ReportEvent(
                report_id=report.id,
                from_status=None,
                to_status=ReportStatus.PENDING,
            )
        )
        db.commit()
        db.refresh(report)
    except SQLAlchemyError as exc:
        db.rollback()
        try:
            storage.delete(photo_key)
        except Exception:
            logger.exception("Échec du nettoyage de la photo après erreur de base de données")
        raise HTTPException(
            status_code=503,
            detail="Impossible d'enregistrer le signalement pour le moment.",
        ) from exc

    return ReportCreated(
        id=report.id,
        status="pending",
        created_at=report.created_at,
    )


@router.get("", response_model=list[ReportPublic])
def list_public_reports(
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    storage = _storage_or_503()
    offset = (page - 1) * size

    reports = db.scalars(
        select(Report)
        .where(Report.status.in_(PUBLIC_STATUSES))
        .order_by(Report.created_at.desc())
        .offset(offset)
        .limit(size)
    ).all()

    return [
        ReportPublic.model_validate(report).model_copy(
            update={"photo_url": storage.presigned_url(report.photo_key)}
        )
        for report in reports
    ]


@router.get("/{report_id}")
def get_public_report(
    report_id: uuid.UUID,
    db: Session = Depends(get_db),
):
    report = db.get(Report, report_id)
    if report is None:
        raise HTTPException(status_code=404, detail="Signalement introuvable")

    if report.status not in PUBLIC_STATUSES:
        return ReportPublicDetail.model_validate(report)

    storage = _storage_or_503()
    return ReportPublic.model_validate(report).model_copy(
        update={"photo_url": storage.presigned_url(report.photo_key)}
    )
