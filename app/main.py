import logging
import os
import threading
from io import BytesIO
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from PIL import Image, UnidentifiedImageError

from app.api.admin import router as admin_router
from app.api.reports import router as reports_router
from app.core.config import get_settings
from app.services.photo import MAX_PHOTO_SIZE, normalize_photo

logger = logging.getLogger(__name__)

settings = get_settings()
PROJECT_ROOT = Path(__file__).resolve().parents[1]

_model_path_value = os.getenv("MODEL_PATH")
MODEL_PATH = Path(_model_path_value) if _model_path_value else PROJECT_ROOT / "models" / "best.pt"
if not MODEL_PATH.is_absolute():
    MODEL_PATH = PROJECT_ROOT / MODEL_PATH

CONFIDENCE_THRESHOLD = 0.55

CATEGORY_TRANSLATIONS = {
    "cardboard": "Carton",
    "glass": "Verre",
    "metal": "Métal",
    "paper": "Papier",
    "plastic": "Plastique",
    "trash": "Déchets divers",
}

_model = None
_model_lock = threading.Lock()
_inference_lock = threading.Lock()

app = FastAPI(
    title="SafiCity API",
    description="API backend de SafiCity et suggestions de classification des déchets.",
    version="0.2.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list(),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH"],
    allow_headers=["Authorization", "Content-Type"],
)

app.include_router(reports_router)
app.include_router(admin_router)


@app.get("/health", tags=["Santé"])
def health_check() -> dict[str, str]:
    """Indique simplement que l'API répond."""
    return {"status": "ok"}


def _get_model():
    global _model

    if _model is not None:
        return _model

    with _model_lock:
        
        if _model is not None:
            return _model

        if not MODEL_PATH.is_file():
            raise HTTPException(
                status_code=503,
                detail="Le modèle IA n'est pas installé sur ce service.",
            )

        try:
            from ultralytics import YOLO

            loaded_model = YOLO(str(MODEL_PATH))
        except Exception as exc:
            logger.exception("Impossible de charger le modèle IA")
            raise HTTPException(
                status_code=503,
                detail="Le service de classification IA est indisponible.",
            ) from exc

        if loaded_model.task != "classify":
            raise HTTPException(
                status_code=503,
                detail="Le modèle configuré n'est pas un modèle de classification.",
            )

        _model = loaded_model
        logger.info("Modèle de classification chargé depuis %s", MODEL_PATH)
        return _model


@app.post("/api/ai/analyze", tags=["Intelligence artificielle"])
def analyze_waste(file: UploadFile = File(...)) -> dict:
    """Retourne une suggestion de catégorie ; ne modifie pas le signalement."""
    allowed_types = {"image/jpeg", "image/png", "image/webp"}

    try:
        if file.content_type not in allowed_types:
            raise HTTPException(
                status_code=422,
                detail="Formats acceptés : JPEG, PNG ou WEBP.",
            )

        content = file.file.read(MAX_PHOTO_SIZE + 1)
        if len(content) > MAX_PHOTO_SIZE:
            raise HTTPException(
                status_code=413,
                detail="La photo ne doit pas dépasser 5 Mo.",
            )

        try:
            normalized_content = normalize_photo(content)
            with Image.open(BytesIO(normalized_content)) as image_file:
                image = image_file.convert("RGB")
        except (ValueError, UnidentifiedImageError, OSError) as exc:
            raise HTTPException(
                status_code=422,
                detail="Le fichier envoyé n'est pas une image valide.",
            ) from exc

        # Sérialise l'inférence pour éviter d'utiliser le même modèle
        # simultanément depuis plusieurs requêtes dans un processus.
        model = _get_model()

        with _inference_lock:
            result = model.predict(source=image, verbose=False)[0]

        if result.probs is None:
            raise HTTPException(
                status_code=503,
                detail="Le modèle n'a pas retourné de résultat de classification.",
            )

        class_id = int(result.probs.top1)
        confidence = float(result.probs.top1conf)
        category = result.names[class_id]
        category_label = CATEGORY_TRANSLATIONS.get(category, category)

        return {
            "success": True,
            "suggested_category": category,
            "category_label": category_label,
            "confidence": round(confidence, 4),
            "status": (
                "manual_review"
                if confidence < CONFIDENCE_THRESHOLD
                else "suggestion"
            ),
            "message": (
                "Résultat incertain : une vérification humaine est nécessaire."
                if confidence < CONFIDENCE_THRESHOLD
                else f"Suggestion de catégorie : {category_label}."
            ),
            "ai_provider": "SafiCity-YOLO",
        }

    finally:
        file.file.close()
        