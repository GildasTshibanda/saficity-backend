from fastapi import FastAPI

app = FastAPI(
    title="SafiCity API",
    description="API backend de SafiCity.",
    version="0.1.0",
)


@app.get("/health", tags=["Santé"])
def health_check() -> dict[str, str]:
    """Indique simplement que l'API répond."""
    return {"status": "ok"}