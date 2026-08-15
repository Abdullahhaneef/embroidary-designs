"""Design JSON schema — internal editable embroidery format."""

from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


class StitchType(str, Enum):
    SATIN = "satin"
    TATAMI = "tatami"
    SATIN_BORDER = "satin_border"
    UNDERLAY_EDGE = "underlay_edge"
    UNDERLAY_ZIGZAG = "underlay_zigzag"


class Point(BaseModel):
    x: float
    y: float


class EmbroideryMode(str, Enum):
    PATCH = "patch"
    DIRECT = "direct"


class Fabric(str, Enum):
    TWILL = "twill"
    COTTON = "cotton"
    POLYESTER = "polyester"
    DENIM = "denim"
    FLEECE = "fleece"
    PERFORMANCE = "performance"


class RegionClass(str, Enum):
    TEXT = "text"
    FILL = "fill"
    BORDER = "border"
    UNKNOWN = "unknown"


class Region(BaseModel):
    id: str
    classification: RegionClass = RegionClass.UNKNOWN
    stitch_type: StitchType | None = None
    color_hex: str = "#000000"
    color_index: int = 0
    polygon: list[Point] = Field(default_factory=list)
    # Interior cutouts (letter counters, mascot silhouettes carved out of a
    # ribbon, etc.). Fill algorithms must skip these using an even-odd rule.
    holes: list[list[Point]] = Field(default_factory=list)
    area_mm2: float = 0.0
    column_width_mm: float | None = None


class StitchParams(BaseModel):
    satin_density_mm: float = 0.38
    fill_density_mm: float = 0.48
    pull_compensation_mm: float = 0.3
    fill_angle_deg: float = 45.0
    underlay_edge_run: bool = True
    underlay_zigzag: bool = True


class StitchPoint(BaseModel):
    x: float  # mm
    y: float  # mm
    command: Literal["stitch", "jump", "color_change", "end"] = "stitch"
    color_index: int | None = None


class DesignDocument(BaseModel):
    """Internal editable design format (Phase 2 editing will mutate this)."""

    version: str = "0.1.0"
    job_id: str
    source_filename: str
    width_in: float
    height_in: float
    fabric: Fabric = Fabric.TWILL
    mode: EmbroideryMode = EmbroideryMode.PATCH
    params: StitchParams = Field(default_factory=StitchParams)
    regions: list[Region] = Field(default_factory=list)
    stitches: list[StitchPoint] = Field(default_factory=list)
    color_stops: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
