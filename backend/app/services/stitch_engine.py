"""Rule-based stitch classification and generation (MVP)."""

from __future__ import annotations

from app.config import settings
from app.models.design import (
    DesignDocument,
    Point,
    Region,
    RegionClass,
    StitchParams,
    StitchPoint,
    StitchType,
)


def classify_region(region: Region, design_area_mm2: float) -> Region:
    """Heuristic classification — AI assist lands in Phase 2."""
    if region.column_width_mm is not None and region.column_width_mm < 2.5:
        region.classification = RegionClass.TEXT
        region.stitch_type = StitchType.SATIN
        return region

    # Thin ring-like regions treated as borders when area is small relative to bbox
    if region.area_mm2 < design_area_mm2 * 0.08 and (
        region.column_width_mm is not None and region.column_width_mm < 4.0
    ):
        region.classification = RegionClass.BORDER
        region.stitch_type = StitchType.SATIN_BORDER
        return region

    region.classification = RegionClass.FILL
    region.stitch_type = StitchType.TATAMI
    return region


def _density_for(region: Region, params: StitchParams) -> float:
    if region.stitch_type in (StitchType.SATIN, StitchType.SATIN_BORDER):
        # Column-width aware density within configured band
        base = params.satin_density_mm
        if region.column_width_mm and region.column_width_mm < 1.5:
            return max(0.35, base - 0.03)
        return base
    return params.fill_density_mm


def _offset_polygon(poly: list[Point], inset_mm: float) -> list[Point]:
    if len(poly) < 3:
        return poly
    cx = sum(p.x for p in poly) / len(poly)
    cy = sum(p.y for p in poly) / len(poly)
    out: list[Point] = []
    for p in poly:
        dx, dy = p.x - cx, p.y - cy
        dist = (dx * dx + dy * dy) ** 0.5 or 1.0
        scale = max(0.0, (dist - inset_mm) / dist)
        out.append(Point(x=cx + dx * scale, y=cy + dy * scale))
    return out


def _walk_polygon(poly: list[Point], spacing_mm: float) -> list[StitchPoint]:
    if len(poly) < 2:
        return []
    pts: list[StitchPoint] = []
    closed = poly + [poly[0]]
    for a, b in zip(closed, closed[1:]):
        dx, dy = b.x - a.x, b.y - a.y
        length = (dx * dx + dy * dy) ** 0.5
        steps = max(1, int(length / max(spacing_mm, 0.1)))
        for i in range(steps + 1):
            t = i / steps
            pts.append(StitchPoint(x=a.x + dx * t, y=a.y + dy * t, command="stitch"))
    return pts


def _tatami_fill(poly: list[Point], spacing_mm: float, angle_deg: float) -> list[StitchPoint]:
    """Axis-aligned scan fill inside bbox (MVP). Angle reserved for Phase 2."""
    _ = angle_deg
    xs = [p.x for p in poly]
    ys = [p.y for p in poly]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    stitches: list[StitchPoint] = []
    y = min_y
    left_to_right = True
    while y <= max_y:
        if left_to_right:
            stitches.append(StitchPoint(x=min_x, y=y, command="jump"))
            stitches.append(StitchPoint(x=max_x, y=y, command="stitch"))
        else:
            stitches.append(StitchPoint(x=max_x, y=y, command="jump"))
            stitches.append(StitchPoint(x=min_x, y=y, command="stitch"))
        left_to_right = not left_to_right
        y += spacing_mm
    return stitches


def _satin_columns(poly: list[Point], spacing_mm: float) -> list[StitchPoint]:
    """Zigzag satin across the shorter bbox axis (MVP)."""
    xs = [p.x for p in poly]
    ys = [p.y for p in poly]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    width = max_x - min_x
    height = max_y - min_y
    stitches: list[StitchPoint] = []
    if width <= height:
        # Vertical columns
        x = min_x
        flip = False
        while x <= max_x:
            if not flip:
                stitches.append(StitchPoint(x=x, y=min_y, command="jump"))
                stitches.append(StitchPoint(x=x, y=max_y, command="stitch"))
            else:
                stitches.append(StitchPoint(x=x, y=max_y, command="jump"))
                stitches.append(StitchPoint(x=x, y=min_y, command="stitch"))
            flip = not flip
            x += spacing_mm
    else:
        y = min_y
        flip = False
        while y <= max_y:
            if not flip:
                stitches.append(StitchPoint(x=min_x, y=y, command="jump"))
                stitches.append(StitchPoint(x=max_x, y=y, command="stitch"))
            else:
                stitches.append(StitchPoint(x=max_x, y=y, command="jump"))
                stitches.append(StitchPoint(x=min_x, y=y, command="stitch"))
            flip = not flip
            y += spacing_mm
    return stitches


def generate_stitches(design: DesignDocument) -> DesignDocument:
    params = design.params
    all_stitches: list[StitchPoint] = []
    design_area = design.width_in * 25.4 * design.height_in * 25.4

    for region in design.regions:
        classify_region(region, design_area)
        density = _density_for(region, params)
        pull = params.pull_compensation_mm
        poly = _offset_polygon(region.polygon, -pull * 0.5)  # slight outward for pull

        # Underlay first
        if params.underlay_edge_run:
            all_stitches.extend(_walk_polygon(poly, spacing_mm=1.2))
        if params.underlay_zigzag and region.stitch_type == StitchType.TATAMI:
            all_stitches.extend(_satin_columns(poly, spacing_mm=1.5))

        if region.stitch_type in (StitchType.SATIN, StitchType.SATIN_BORDER):
            region_stitches = _satin_columns(poly, spacing_mm=density)
        else:
            region_stitches = _tatami_fill(poly, spacing_mm=density, angle_deg=params.fill_angle_deg)

        # Tag color change before each region block
        if region_stitches:
            all_stitches.append(
                StitchPoint(
                    x=region_stitches[0].x,
                    y=region_stitches[0].y,
                    command="color_change",
                    color_index=region.color_index,
                )
            )
            all_stitches.extend(region_stitches)

    all_stitches.append(StitchPoint(x=0, y=0, command="end"))
    design.stitches = all_stitches
    design.notes.append(
        "MVP stitch paths use bounding-box approximations; contour-accurate pathing is Phase 2."
    )
    return design


def default_params() -> StitchParams:
    return StitchParams(
        satin_density_mm=settings.satin_density_mm,
        fill_density_mm=settings.fill_density_mm,
        pull_compensation_mm=settings.pull_compensation_mm,
    )
