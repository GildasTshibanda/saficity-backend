import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ReportCreate(BaseModel):
    description: str = Field(min_length=1, max_length=1000)
    latitude: Decimal = Field(ge=-90, le=90)
    longitude: Decimal = Field(ge=-180, le=180)


class ReportPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    description: str
    latitude: Decimal
    longitude: Decimal
    category: str | None
    status: str
    created_at: datetime
    updated_at: datetime
    photo_url: str | None = None

class ReportAdmin(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    description: str
    latitude: Decimal
    longitude: Decimal
    category: str | None
    status: str
    created_at: datetime
    updated_at: datetime
    photo_url: str | None = None


class ReportStats(BaseModel):
    total: int
    by_status: dict[str, int]


class ReportPublicDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    status: str
    created_at: datetime
    updated_at: datetime


class ReportCreated(BaseModel):
    id: uuid.UUID
    status: Literal["pending"]
    created_at: datetime


class ReportStatusUpdate(BaseModel):
    status: Literal["validated", "in_progress", "rejected"]
    category: str | None = Field(default=None, max_length=64)
    