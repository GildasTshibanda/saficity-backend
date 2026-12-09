"""Configuration centralisée (12-factor).

Toutes les valeurs sensibles viennent de l'environnement (.env en local,
variables Render en production). Aucun secret n'est codé en dur.
"""

from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _to_psycopg_url(url: str) -> str:
    """Neon fournit `postgresql://...` ; SQLAlchemy a besoin du driver psycopg 3."""
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "SafiCity API"
    environment: str = Field(default="development", pattern="^(development|test|production)$")

    # Neon : URL "pooled" (-pooler) pour l'API, URL directe pour Alembic.
    database_url: str
    direct_database_url: str | None = None

    db_pool_size: int = 5
    db_max_overflow: int = 5
    # Neon met le compute en veille : on recycle les connexions inactives.
    db_pool_recycle_seconds: int = 300
    jwt_secret: str
    jwt_expire_minutes: int = 60
    cors_origins: str = ""

    s3_endpoint_url: str | None = None
    s3_bucket: str | None = None
    s3_access_key_id: str | None = None
    s3_secret_access_key: str | None = None

    @field_validator("database_url", "direct_database_url")
    @classmethod
    def _normalize(cls, v: str | None) -> str | None:
        return _to_psycopg_url(v) if v else v

    @property
    def migrations_url(self) -> str:
        return self.direct_database_url or self.database_url
  
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]


