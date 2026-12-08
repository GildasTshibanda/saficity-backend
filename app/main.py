from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.admin import router as admin_router
from app.api.reports import router as reports_router
from app.core.config import get_settings

settings = get_settings()

app = FastAPI(
    title="SafiCity API",
    description="API backend de SafiCity.",
    version="0.1.0",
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