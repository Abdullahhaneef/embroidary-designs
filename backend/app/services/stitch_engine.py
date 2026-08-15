"""Rule-based stitch classification + polygon-aware stitch generation.

Highlights:
  * Polygon offsetting uses pyclipper so concave shapes and holes are inset
    correctly (previously a centroid-radial approximation).
  * Fills use classic scan-line polygon intersection with the even-odd rule,
    so holes (letter counters, mascot silhouettes) are respected.
  * Satin regions use medial-axis routing (skimage) — stitches emit
    perpendicular to the shape's skeleton so a curved border reads as a
    real satin column instead of bbox-axis stripes.
  * Regions within a colour are re-ordered by nearest-neighbour from the
    previous end point so idle jumps between regions are minimised.
"""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Dict, List, Tuple

import cv2
import numpy as np
import pyclipper
from skimage.morphology import medial_axis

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


CLIPPER_SCALE = 1000.0  # convert mm floats to Clipper's integer space


def classify_region(region: Region, design_area_mm2: float) -> Region:
    """Heuristic classification — AI assist lands in Phase 2."""
    if region.column_width_mm is not None and region.column_width_mm < 2.5:
        region.classification = RegionClass.TEXT
        region.stitch_type = StitchType.SATIN
        return region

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
        base = params.satin_density_mm
        if region.column_width_mm and region.column_width_mm < 1.5:
            return max(0.35, base - 0.03)
        return base
    return params.fill_density_mm


def _polygon_centroid(poly: List[Point]) -> Tuple[float, float]:
    cx = sum(p.x for p in poly) / len(poly)
    cy = sum(p.y for p in poly) / len(poly)
    return cx, cy


# ---------------------------------------------------------------------------
# Polygon offsetting (pyclipper)
# ---------------------------------------------------------------------------


def _to_clipper(poly: List[Point]) -> List[Tuple[int, int]]:
    return [(int(round(p.x * CLIPPER_SCALE)), int(round(p.y * CLIPPER_SCALE))) for p in poly]


def _from_clipper(path: List[Tuple[int, int]]) -> List[Point]:
    return [Point(x=x / CLIPPER_SCALE, y=y / CLIPPER_SCALE) for (x, y) in path]


def _offset_polygon_with_holes(
    poly: List[Point], holes: List[List[Point]], delta_mm: float
) -> Tuple[List[Point], List[List[Point]]]:
    """Offset the outer polygon inward and each hole outward by ``delta_mm``.

    Negative ``delta_mm`` insets the fill area, which is what we want for
    pull compensation. Returns the largest resulting outer polygon plus its
    hole polygons; if offsetting eliminates the shape we fall back to the
    original geometry so we never lose a region.
    """
    if len(poly) < 3 or delta_mm == 0.0:
        return poly, holes

    delta_clipper = delta_mm * CLIPPER_SCALE

    def _offset(path: List[Tuple[int, int]], d: float) -> List[List[Tuple[int, int]]]:
        pco = pyclipper.PyclipperOffset()
        pco.AddPath(path, pyclipper.JT_ROUND, pyclipper.ET_CLOSEDPOLYGON)
        return pco.Execute(d)

    try:
        outer_offset = _offset(_to_clipper(poly), delta_clipper)
    except Exception:  # noqa: BLE001 - fall back on any Clipper failure
        return poly, holes
    if not outer_offset:
        return poly, holes

    # Pick the largest result (in case the offset splits into pieces)
    outer_offset.sort(
        key=lambda path: abs(pyclipper.Area(path)) if len(path) >= 3 else 0.0,
        reverse=True,
    )
    new_outer = _from_clipper(outer_offset[0])
    if len(new_outer) < 3:
        return poly, holes

    new_holes: List[List[Point]] = []
    for hole in holes:
        if len(hole) < 3:
            continue
        try:
            hole_offset = _offset(_to_clipper(hole), -delta_clipper)
        except Exception:  # noqa: BLE001
            new_holes.append(hole)
            continue
        if not hole_offset:
            continue
        hole_offset.sort(
            key=lambda path: abs(pyclipper.Area(path)) if len(path) >= 3 else 0.0,
            reverse=True,
        )
        candidate = _from_clipper(hole_offset[0])
        if len(candidate) >= 3:
            new_holes.append(candidate)

    return new_outer, new_holes


# ---------------------------------------------------------------------------
# Simple stitch primitives
# ---------------------------------------------------------------------------


def _walk_polygon(poly: List[Point], spacing_mm: float) -> List[StitchPoint]:
    """Running stitch along the polygon perimeter, closed."""
    if len(poly) < 2:
        return []
    pts: List[StitchPoint] = []
    closed = poly + [poly[0]]
    for a, b in zip(closed, closed[1:]):
        dx, dy = b.x - a.x, b.y - a.y
        length = math.hypot(dx, dy)
        steps = max(1, int(length / max(spacing_mm, 0.1)))
        for i in range(steps + 1):
            t = i / steps
            pts.append(StitchPoint(x=a.x + dx * t, y=a.y + dy * t, command="stitch"))
    return pts


def _satin_border(
    poly: List[Point], holes: List[List[Point]], width_mm: float, spacing_mm: float
) -> List[StitchPoint]:
    """Dense zigzag satin border around a polygon and each hole.

    Generates two offset paths (inner + outer) and zigzags between them at
    ``spacing_mm`` intervals. This is what gives fill shapes a visible,
    solid-looking outline in digital viewers (a sparse running stitch just
    disappears).
    """
    if len(poly) < 3 or width_mm <= 0 or spacing_mm <= 0:
        return []

    stitches: List[StitchPoint] = []

    def zigzag_pair(outer_path: List[Point], inner_path: List[Point]) -> List[StitchPoint]:
        # Both paths sampled to matching length by re-parameterizing outer to
        # inner using arc-length proportion. Small pull-comp differences make
        # the point counts diverge; interpolate along the outer to match.
        if len(outer_path) < 2 or len(inner_path) < 2:
            return []

        def cum_length(path: List[Point]) -> List[float]:
            out = [0.0]
            for i in range(1, len(path)):
                out.append(out[-1] + math.hypot(path[i].x - path[i - 1].x, path[i].y - path[i - 1].y))
            return out

        def sample_at(path: List[Point], cum: List[float], target: float) -> Point:
            total = cum[-1]
            if total <= 0:
                return path[0]
            target = max(0.0, min(target, total))
            for i in range(1, len(cum)):
                if cum[i] >= target:
                    span = cum[i] - cum[i - 1]
                    if span <= 0:
                        return path[i]
                    t = (target - cum[i - 1]) / span
                    ax, ay = path[i - 1].x, path[i - 1].y
                    bx, by = path[i].x, path[i].y
                    return Point(x=ax + (bx - ax) * t, y=ay + (by - ay) * t)
            return path[-1]

        cum_o = cum_length(outer_path + [outer_path[0]])
        cum_i = cum_length(inner_path + [inner_path[0]])
        perimeter = min(cum_o[-1], cum_i[-1])
        if perimeter < spacing_mm:
            return []
        n_stitches = max(4, int(perimeter / spacing_mm))
        step = perimeter / n_stitches

        pts: List[StitchPoint] = []
        on_outer = True
        for k in range(n_stitches + 1):
            t = k * step
            src = outer_path + [outer_path[0]] if on_outer else inner_path + [inner_path[0]]
            cum = cum_o if on_outer else cum_i
            pt = sample_at(src, cum, t)
            cmd = "jump" if k == 0 else "stitch"
            pts.append(StitchPoint(x=pt.x, y=pt.y, command=cmd))
            on_outer = not on_outer
        return pts

    # Outer border: inset by width_mm/2, outset by width_mm/2, zigzag between
    half = width_mm / 2.0
    inner, _ = _offset_polygon_with_holes(poly, [], -half)
    outer, _ = _offset_polygon_with_holes(poly, [], half)
    if len(inner) >= 3 and len(outer) >= 3:
        stitches.extend(zigzag_pair(outer, inner))

    for hole in holes:
        if len(hole) < 3:
            continue
        # Reversed for holes: outer of the hole is toward the fill area
        hole_inner, _ = _offset_polygon_with_holes(hole, [], -half)
        hole_outer, _ = _offset_polygon_with_holes(hole, [], half)
        if len(hole_inner) >= 3 and len(hole_outer) >= 3:
            stitches.extend(zigzag_pair(hole_outer, hole_inner))

    return stitches


def _rotate_pts(
    pts: List[Tuple[float, float]], cx: float, cy: float, theta: float
) -> List[Tuple[float, float]]:
    ct, st = math.cos(theta), math.sin(theta)
    return [
        (
            cx + (x - cx) * ct - (y - cy) * st,
            cy + (x - cx) * st + (y - cy) * ct,
        )
        for (x, y) in pts
    ]


# ---------------------------------------------------------------------------
# Even-odd polygon scan-line fill
# ---------------------------------------------------------------------------


def _horiz_scanline_x_multi(
    polys: List[List[Tuple[float, float]]], y: float
) -> List[float]:
    xs: List[float] = []
    for poly in polys:
        n = len(poly)
        for i in range(n):
            ax, ay = poly[i]
            bx, by = poly[(i + 1) % n]
            if ay == by:
                continue
            y_lo, y_hi = (ay, by) if ay < by else (by, ay)
            if y < y_lo or y >= y_hi:
                continue
            t = (y - ay) / (by - ay)
            xs.append(ax + t * (bx - ax))
    xs.sort()
    return xs


def _tatami_fill(
    poly: List[Point],
    spacing_mm: float,
    angle_deg: float,
    holes: List[List[Point]] | None = None,
) -> List[StitchPoint]:
    """Rotated scan-line polygon fill with hole support."""
    if len(poly) < 3 or spacing_mm <= 0:
        return []

    cx, cy = _polygon_centroid(poly)
    theta = math.radians(angle_deg)
    outer_rotated = _rotate_pts([(p.x, p.y) for p in poly], cx, cy, -theta)
    rings: List[List[Tuple[float, float]]] = [outer_rotated]
    for h in holes or []:
        if len(h) >= 3:
            rings.append(_rotate_pts([(p.x, p.y) for p in h], cx, cy, -theta))

    ys = [pt[1] for pt in outer_rotated]
    y_min, y_max = min(ys), max(ys)
    if y_max - y_min < spacing_mm * 0.25:
        return []

    stitches: List[StitchPoint] = []
    y = y_min + spacing_mm * 0.5
    left_to_right = True
    while y <= y_max:
        xs = _horiz_scanline_x_multi(rings, y)
        segments = list(zip(xs[0::2], xs[1::2]))
        if not left_to_right:
            segments = [(b, a) for (a, b) in reversed(segments)]
        for xa, xb in segments:
            back = _rotate_pts([(xa, y), (xb, y)], cx, cy, theta)
            (jx, jy), (sx, sy) = back
            stitches.append(StitchPoint(x=jx, y=jy, command="jump"))
            stitches.append(StitchPoint(x=sx, y=sy, command="stitch"))
        left_to_right = not left_to_right
        y += spacing_mm
    return stitches


# ---------------------------------------------------------------------------
# Medial-axis satin
# ---------------------------------------------------------------------------


def _polygon_bounds(poly: List[Point]) -> Tuple[float, float, float, float]:
    xs = [p.x for p in poly]
    ys = [p.y for p in poly]
    return min(xs), min(ys), max(xs), max(ys)


def _rasterize_mask(
    poly: List[Point],
    holes: List[List[Point]],
    px_per_mm: float,
    pad_px: int,
) -> Tuple[np.ndarray, Tuple[float, float]]:
    """Rasterize an outer polygon minus its holes into a binary mask.

    Returns the mask plus the mm-space origin (x_min, y_min) needed to
    convert pixel coordinates back to millimetres.
    """
    x_min, y_min, x_max, y_max = _polygon_bounds(poly)
    w_px = int(math.ceil((x_max - x_min) * px_per_mm)) + 2 * pad_px
    h_px = int(math.ceil((y_max - y_min) * px_per_mm)) + 2 * pad_px
    mask = np.zeros((h_px, w_px), dtype=np.uint8)

    def to_px(pt: Point) -> Tuple[int, int]:
        return (
            int(round((pt.x - x_min) * px_per_mm)) + pad_px,
            int(round((pt.y - y_min) * px_per_mm)) + pad_px,
        )

    outer_px = np.array([to_px(p) for p in poly], dtype=np.int32)
    cv2.fillPoly(mask, [outer_px], 1)
    for h in holes:
        if len(h) < 3:
            continue
        hole_px = np.array([to_px(p) for p in h], dtype=np.int32)
        cv2.fillPoly(mask, [hole_px], 0)

    return mask, (x_min, y_min)


def _order_skeleton(skel: np.ndarray) -> List[List[Tuple[int, int]]]:
    """Order skeleton pixels into one or more paths.

    Returns a list of paths; each path is an ordered list of (row, col)
    pixel coordinates. Simple 8-connected traversal that prefers to keep
    going in the previous direction (handles curved skeletons well).
    Handles disconnected components and closed loops.
    """
    ys, xs = np.where(skel)
    if ys.size == 0:
        return []
    remaining = set(zip(ys.tolist(), xs.tolist()))
    paths: List[List[Tuple[int, int]]] = []

    neighbours = [(dy, dx) for dy in (-1, 0, 1) for dx in (-1, 0, 1) if (dy, dx) != (0, 0)]

    def neighbours_in(pt: Tuple[int, int], pool: set) -> List[Tuple[int, int]]:
        y, x = pt
        return [
            (y + dy, x + dx)
            for dy, dx in neighbours
            if (y + dy, x + dx) in pool
        ]

    while remaining:
        # Prefer starting at an endpoint (degree-1 pixel) inside this
        # remaining component so open shapes get a natural walk order.
        endpoint = None
        for p in remaining:
            if len(neighbours_in(p, remaining)) == 1:
                endpoint = p
                break
        if endpoint is None:
            endpoint = next(iter(remaining))

        path = [endpoint]
        remaining.discard(endpoint)
        cur = endpoint
        prev = None
        while True:
            cands = neighbours_in(cur, remaining)
            if not cands:
                break
            if prev is not None:
                pdy, pdx = cur[0] - prev[0], cur[1] - prev[1]
                cands.sort(
                    key=lambda n: -((n[0] - cur[0]) * pdy + (n[1] - cur[1]) * pdx)
                )
            prev = cur
            cur = cands[0]
            path.append(cur)
            remaining.discard(cur)

        if len(path) >= 2:
            paths.append(path)

    return paths


def _medial_axis_satin(
    poly: List[Point],
    holes: List[List[Point]],
    spacing_mm: float,
    px_per_mm: float = 20.0,
) -> List[StitchPoint]:
    """Emit satin zigzag along the polygon's medial axis.

    Rasterizes the polygon (minus holes) at ``px_per_mm`` resolution,
    computes the medial-axis skeleton together with a distance transform,
    walks the skeleton as a polyline, and emits pairs of stitches
    perpendicular to the local tangent that reach to the polygon boundary.
    Column density is controlled by ``spacing_mm``.
    """
    if len(poly) < 3 or spacing_mm <= 0:
        return []

    mask, (x_min, y_min) = _rasterize_mask(poly, holes, px_per_mm, pad_px=4)
    if mask.sum() < 4:
        return []

    skel, dist = medial_axis(mask.astype(bool), return_distance=True)
    if not skel.any():
        return []

    paths = _order_skeleton(skel)
    if not paths:
        return []

    step_px = max(spacing_mm * px_per_mm, 1.0)
    stitches: List[StitchPoint] = []
    flip = False
    first_pair = True

    def px_to_mm(px_x: float, px_y: float) -> Tuple[float, float]:
        return ((px_x - 4) / px_per_mm + x_min, (px_y - 4) / px_per_mm + y_min)

    for path in paths:
        if len(path) < 2:
            continue

        # Densify path into equal step_px intervals
        sampled_indices: List[int] = [0]
        accumulated = 0.0
        for i in range(1, len(path)):
            prev_y, prev_x = path[i - 1]
            cur_y, cur_x = path[i]
            accumulated += math.hypot(cur_x - prev_x, cur_y - prev_y)
            if accumulated >= step_px:
                sampled_indices.append(i)
                accumulated = 0.0
        if sampled_indices[-1] != len(path) - 1:
            sampled_indices.append(len(path) - 1)
        if len(sampled_indices) < 2:
            continue

        for k, idx in enumerate(sampled_indices):
            y_px, x_px = path[idx]
            # Local tangent from surrounding sampled points
            if k == 0:
                ny_idx = sampled_indices[k + 1]
                tx = path[ny_idx][1] - x_px
                ty = path[ny_idx][0] - y_px
            elif k == len(sampled_indices) - 1:
                py_idx = sampled_indices[k - 1]
                tx = x_px - path[py_idx][1]
                ty = y_px - path[py_idx][0]
            else:
                py_idx = sampled_indices[k - 1]
                ny_idx = sampled_indices[k + 1]
                tx = path[ny_idx][1] - path[py_idx][1]
                ty = path[ny_idx][0] - path[py_idx][0]
            tlen = math.hypot(tx, ty) or 1.0
            nx, ny = -ty / tlen, tx / tlen  # perpendicular
            half = float(dist[y_px, x_px])
            if half < 0.5:
                continue
            p1_px = (x_px + nx * half, y_px + ny * half)
            p2_px = (x_px - nx * half, y_px - ny * half)
            p_start, p_end = (p1_px, p2_px) if not flip else (p2_px, p1_px)
            (sx, sy) = px_to_mm(*p_start)
            (ex, ey) = px_to_mm(*p_end)
            cmd = "jump" if first_pair else "stitch"
            stitches.append(StitchPoint(x=sx, y=sy, command=cmd))
            stitches.append(StitchPoint(x=ex, y=ey, command="stitch"))
            flip = not flip
            first_pair = False

    return stitches


# ---------------------------------------------------------------------------
# Layered region ordering (background colours → foreground accents)
# ---------------------------------------------------------------------------


def _reorder_regions(
    grouped: Dict[int, List[Tuple[float, List[StitchPoint]]]],
    start_xy: Tuple[float, float],
) -> List[StitchPoint]:
    """Order stitching for legibility on a small badge.

    - Colours are visited in DESCENDING order of their biggest region area,
      so background colours (large shield fills) go first and small-detail
      colours (letter accents, spoke tips) land on top.
    - Within a colour, biggest region first (background layer of that colour),
      then progressively smaller regions. Ties broken by nearest-neighbour
      to the last stitch position so idle jumps stay short.
    - Emits EXACTLY ONE ``color_change`` per colour group (at the start), so
      the DST / PES thread list matches the real palette. Subsequent regions
      of the same colour start with a jump, not another color_change (extra
      color changes would produce an inflated thread list and cause the
      machine to stop unnecessarily).

    Each entry in ``grouped[color_index]`` is (area_mm2, stitches). The
    per-region stitches must begin with an initial jump or stitch already
    (they no longer carry their own color_change command).
    """
    ordered: List[StitchPoint] = []
    last_x, last_y = start_xy

    def color_priority(ci: int) -> float:
        entries = grouped[ci]
        return max((area for area, _ in entries), default=0.0)

    for color_index in sorted(grouped.keys(), key=color_priority, reverse=True):
        entries = list(grouped[color_index])
        entries.sort(key=lambda e: e[0], reverse=True)
        if not entries:
            continue

        head_area, head_stitches = entries[0]
        if not head_stitches:
            continue

        # Single color_change per colour group, placed at the head position.
        first_pt = head_stitches[0]
        ordered.append(
            StitchPoint(
                x=first_pt.x,
                y=first_pt.y,
                command="color_change",
                color_index=color_index,
            )
        )
        ordered.extend(head_stitches)
        last_x, last_y = head_stitches[-1].x, head_stitches[-1].y
        remaining = entries[1:]

        while remaining:
            best_i = 0
            best_dist = float("inf")
            for i, (_, region_stitches) in enumerate(remaining):
                head = region_stitches[0]
                d = (head.x - last_x) ** 2 + (head.y - last_y) ** 2
                if d < best_dist:
                    best_dist = d
                    best_i = i
            _, picked = remaining.pop(best_i)
            # Jump to the new region start (no color change — same thread).
            head_pt = picked[0]
            ordered.append(
                StitchPoint(
                    x=head_pt.x, y=head_pt.y, command="jump", color_index=color_index
                )
            )
            ordered.extend(picked)
            last_x, last_y = picked[-1].x, picked[-1].y

    return ordered


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------


def generate_stitches(design: DesignDocument) -> DesignDocument:
    params = design.params
    design_area = design.width_in * 25.4 * design.height_in * 25.4

    grouped: Dict[int, List[Tuple[float, List[StitchPoint]]]] = defaultdict(list)

    for region in design.regions:
        classify_region(region, design_area)
        density = _density_for(region, params)
        pull = params.pull_compensation_mm
        poly, holes = _offset_polygon_with_holes(
            region.polygon, list(region.holes), -pull * 0.5
        )
        if len(poly) < 3:
            continue

        edge: List[StitchPoint] = []
        if params.underlay_edge_run:
            edge.extend(_walk_polygon(poly, spacing_mm=1.8))
            for h in holes:
                edge.extend(_walk_polygon(h, spacing_mm=1.8))

        zig: List[StitchPoint] = []
        if params.underlay_zigzag and region.stitch_type == StitchType.TATAMI:
            zig = _tatami_fill(
                poly,
                spacing_mm=max(2.0, density * 4.0),
                angle_deg=params.fill_angle_deg + 90.0,
                holes=holes,
            )

        if region.stitch_type in (StitchType.SATIN, StitchType.SATIN_BORDER):
            body = _medial_axis_satin(poly, holes, spacing_mm=density)
            border: List[StitchPoint] = []
        else:
            body = _tatami_fill(
                poly, spacing_mm=density, angle_deg=params.fill_angle_deg, holes=holes,
            )
            # Cross-hatch second pass at 90° for solid coverage in digital
            # viewers where each stitch is drawn as a hairline. Skip on tiny
            # regions where a second pass would just double-stitch the same
            # threads.
            if region.area_mm2 >= 4.0:
                body.extend(
                    _tatami_fill(
                        poly,
                        spacing_mm=density * 1.6,
                        angle_deg=params.fill_angle_deg + 90.0,
                        holes=holes,
                    )
                )
            # Dense satin outline traces the shape's silhouette so it reads
            # as a solid object rather than a hatched patch. Width chosen so
            # the border is visible without swallowing small features.
            border_width = 0.7 if region.area_mm2 < 25.0 else 1.0
            border = _satin_border(
                poly, holes, width_mm=border_width, spacing_mm=params.satin_density_mm
            )

        if not (edge or zig or body or border):
            continue

        region_stitches: List[StitchPoint] = []
        region_stitches.extend(edge)
        region_stitches.extend(zig)
        region_stitches.extend(body)
        region_stitches.extend(border)
        # Ensure the first command is a jump (so the ordering pass can safely
        # inject a color_change before or between region blocks without
        # emitting a stitch to an uninitialised needle position).
        if region_stitches and region_stitches[0].command == "stitch":
            first = region_stitches[0]
            region_stitches[0] = StitchPoint(x=first.x, y=first.y, command="jump")
        grouped[region.color_index].append((region.area_mm2, region_stitches))

    all_stitches = _reorder_regions(grouped, start_xy=(0.0, 0.0))
    all_stitches.append(StitchPoint(x=0.0, y=0.0, command="end"))

    design.stitches = all_stitches
    design.notes.append(
        "Fills scan-line polygon interior (even-odd rule for holes). "
        "Satin follows medial-axis skeleton. Cross-hatch second-pass tatami + "
        "satin perimeter give solid coverage in digital viewers. Colours "
        "layered background→foreground so small accents stay visible."
    )
    return design


def default_params() -> StitchParams:
    return StitchParams(
        satin_density_mm=settings.satin_density_mm,
        fill_density_mm=settings.fill_density_mm,
        pull_compensation_mm=settings.pull_compensation_mm,
    )
