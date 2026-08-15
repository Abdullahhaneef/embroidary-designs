"""Job request/response models."""

from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field

from app.models.design import DesignDocument, EmbroideryMode, Fabric


class JobStatus(str, Enum):
    UPLOADED = "uploaded"
    CLEANING = "cleaning"
    SEGMENTING = "segmenting"
    STITCHING = "stitching"
    PREVIEW_READY = "preview_ready"
    EXPORTING = "exporting"
    COMPLETED = "completed"
    FAILED = "failed"


class JobSettings(BaseModel):
    width_in: float = Field(default=3.0, ge=0.5, le=12.0)
    height_in: float | None = Field(default=None, ge=0.5, le=12.0)
    fabric: Fabric = Fabric.TWILL
    mode: EmbroideryMode = EmbroideryMode.PATCH


class JobCreateResponse(BaseModel):
    job_id: str
    status: JobStatus
    message: str = "Job created"


class JobStatusResponse(BaseModel):
    job_id: str
    status: JobStatus
    progress: float = 0.0
    message: str = ""
    created_at: datetime
    updated_at: datetime
    error: str | None = None
    settings: JobSettings | None = None
    source_filename: str | None = None


class PreviewPayload(BaseModel):
    job_id: str
    width_mm: float
    height_mm: float
    color_stops: list[str]
    # Simplified path segments for canvas preview
    paths: list[dict]
    region_count: int
    stitch_count: int
    design: DesignDocument | None = None
