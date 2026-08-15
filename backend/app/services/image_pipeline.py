"""Image clean + color segmentation → real region polygons via contour tracing."""

from __future__ import annotations

from pathlib import Path
from typing import List, Tuple

import cv2
import numpy as np
from PIL import Image

from app.models.design import Point, Region, RegionClass


def _crop_to_artwork(img: Image.Image, white_thresh: int = 245, margin_px: int = 4) -> Image.Image:
    """Crop the white margin around the actual artwork.

    Without this, a badge that occupies only 40% of the source canvas (with
    huge white margins) would produce a stitched result 40% of the requested
    hoop size — the customer requests a 76mm badge and receives a 30mm badge
    floating in the middle. Cropping first ensures the requested width_in
    maps to the visible artwork.

    A pixel is considered "background" if it's near-white in ALL RGB channels.
    Rows/columns whose interior is entirely background are trimmed.
    """
    arr = np.asarray(img)
    if arr.ndim != 3 or arr.shape[2] < 3:
        return img
    non_bg = ~((arr[..., 0] >= white_thresh) & (arr[..., 1] >= white_thresh) & (arr[..., 2] >= white_thresh))
    if not non_bg.any():
        return img
    rows = np.where(non_bg.any(axis=1))[0]
    cols = np.where(non_bg.any(axis=0))[0]
    top = max(int(rows[0]) - margin_px, 0)
    bottom = min(int(rows[-1]) + 1 + margin_px, arr.shape[0])
    left = max(int(cols[0]) - margin_px, 0)
    right = min(int(cols[-1]) + 1 + margin_px, arr.shape[1])
    return img.crop((left, top, right, bottom))


def clean_and_load(path: Path, max_side: int = 2400) -> Image.Image:
    """Load artwork, flatten alpha onto white, trim margins, resize.

    ``max_side`` kept high (2400) so tiny features (small text, rotary spokes,
    horse silhouette, thin borders) survive contour tracing. Small source
    artwork is upsampled aggressively — a cropped 500×500px badge gets pushed
    to 2400×2400px so 1.5mm-tall letters have ~40px of pixel height, enough
    for the medial-axis satin generator to find a real skeleton.

    The white margin is trimmed BEFORE upsampling so the requested design
    dimensions map to the visible artwork (customer asks for a 3-inch patch
    and gets a 3-inch patch, not a 1.2-inch design floating in a 3-inch
    empty canvas).
    """
    if path.suffix.lower() == ".svg":
        raise ValueError(
            "SVG rasterization is not in MVP yet — please upload PNG or JPG."
        )
    img = Image.open(path).convert("RGBA")
    background = Image.new("RGBA", img.size, (255, 255, 255, 255))
    flat = Image.alpha_composite(background, img).convert("RGB")

    flat = _crop_to_artwork(flat)

    w, h = flat.size
    longest = max(w, h)
    if longest > max_side:
        scale = max_side / longest
        flat = flat.resize((int(w * scale), int(h * scale)), Image.Resampling.LANCZOS)
    elif longest < max_side:
        up = min(4.0, max_side / longest)
        flat = flat.resize((int(w * up), int(h * up)), Image.Resampling.LANCZOS)
    return flat


def _rgb_to_hex(rgb: Tuple[int, int, int]) -> str:
    return f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"


def _is_near_white(rgb: Tuple[int, int, int], thresh: int = 240) -> bool:
    """True for pure whites and desaturated off-whites (JPEG halos).

    - Bright + saturated → False (a pale blue or pale gold survives as its own
      palette entry).
    - Bright + desaturated (small max-min channel spread) → True (grey/tan/off-
      white halos merge into the white bucket instead of forming noisy regions
      that get stitched separately).
    """
    r, g, b = rgb
    if r >= thresh and g >= thresh and b >= thresh:
        return True
    hi, lo = max(r, g, b), min(r, g, b)
    # Light and desaturated: catch things like (202, 218, 210) that are just
    # anti-aliasing between white and a saturated colour.
    if lo >= 180 and (hi - lo) <= 25:
        return True
    return False


def _quantize_palette(
    img: Image.Image, headroom_colors: int
) -> Tuple[List[Tuple[int, int, int]], np.ndarray]:
    """Quantize with MAXCOVERAGE (preserves minority colors like small
    gold/yellow accents that MEDIANCUT tends to collapse into dominant
    whites/greens). Returns (palette, HxW index map)."""
    quantized = img.quantize(
        colors=headroom_colors,
        method=Image.Quantize.MAXCOVERAGE,
        dither=Image.Dither.NONE,
    )
    raw_palette = quantized.getpalette() or []
    palette: List[Tuple[int, int, int]] = []
    for i in range(0, headroom_colors * 3, 3):
        if i + 2 >= len(raw_palette):
            break
        palette.append(
            (int(raw_palette[i]), int(raw_palette[i + 1]), int(raw_palette[i + 2]))
        )
    indices = np.asarray(quantized, dtype=np.int32)
    return palette, indices


def _rgb_to_lab(palette: List[Tuple[int, int, int]]) -> np.ndarray:
    """Convert an Nx3 RGB palette (0-255) into an Nx3 CIE Lab array in real
    perceptual units: L ∈ [0, 100], a and b ∈ ~[-128, 128].

    OpenCV returns Lab as uint8 with L scaled by 2.55 and a/b offset by
    128. We unscale so ΔE76 distances match published thresholds (e.g.
    ΔE ≈ 2 is just noticeable, ΔE ≈ 10 is clearly different).
    """
    if not palette:
        return np.zeros((0, 3), dtype=np.float32)
    rgb = np.asarray(palette, dtype=np.uint8).reshape(-1, 1, 3)
    lab_u8 = cv2.cvtColor(rgb, cv2.COLOR_RGB2Lab).reshape(-1, 3).astype(np.float32)
    lab_real = np.empty_like(lab_u8)
    lab_real[:, 0] = lab_u8[:, 0] * (100.0 / 255.0)
    lab_real[:, 1] = lab_u8[:, 1] - 128.0
    lab_real[:, 2] = lab_u8[:, 2] - 128.0
    return lab_real


def _merge_similar_palette(
    palette: List[Tuple[int, int, int]],
    indices: np.ndarray,
    max_delta_e: float = 12.0,
) -> Tuple[List[Tuple[int, int, int]], np.ndarray]:
    """Union-find merge of perceptually-similar palette entries.

    Distances are computed in CIE Lab space (approximate ΔE76) rather than
    naïve RGB Euclidean, so saturated colours (e.g. gold vs green vs a
    yellow-green) stay perceptually distinct while true near-duplicates
    (JPEG anti-aliasing halos, tiny shade variations) collapse together.

    Near-white palette entries are excluded from the merge so a small
    saturated accent colour is never chained into a bright background
    bucket and washed out by the weighted average.
    """
    n = len(palette)
    if n <= 1:
        return palette, indices

    lab = _rgb_to_lab(palette)
    near_white = np.array(
        [_is_near_white(rgb) for rgb in palette], dtype=bool
    )

    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    for i in range(n):
        if near_white[i]:
            continue
        for j in range(i + 1, n):
            if near_white[j]:
                continue
            delta = float(np.linalg.norm(lab[i] - lab[j]))
            if delta < max_delta_e:
                union(i, j)

    counts = np.bincount(indices.flatten(), minlength=n)
    groups: dict = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)

    new_palette: List[Tuple[int, int, int]] = []
    old_to_new = np.zeros(n, dtype=np.int32)
    for new_idx, members in enumerate(groups.values()):
        weights = np.array([max(int(counts[m]), 1) for m in members], dtype=np.float64)
        total = weights.sum()
        rgb = tuple(
            int(round(sum(palette[m][c] * weights[k] for k, m in enumerate(members)) / total))
            for c in range(3)
        )
        new_palette.append(rgb)  # type: ignore[arg-type]
        for m in members:
            old_to_new[m] = new_idx

    new_indices = old_to_new[indices]
    return new_palette, new_indices


def _foreground_white_mask(
    palette: List[Tuple[int, int, int]], indices: np.ndarray
) -> np.ndarray:
    """Return a bool mask of pixels that are near-white but do **not** belong
    to the connected background region (i.e. don't touch an image edge).

    Used so a white ribbon or mascot cutout inside a coloured region can be
    stitched as its own thread rather than being filtered out with the paper-
    white background.
    """
    h_px, w_px = indices.shape
    white_palette = np.array(
        [i for i, rgb in enumerate(palette) if _is_near_white(rgb)], dtype=np.int32
    )
    if white_palette.size == 0:
        return np.zeros_like(indices, dtype=bool)

    white_mask = np.isin(indices, white_palette).astype(np.uint8)

    # cv2.floodFill needs a mask 2 pixels larger than the image and expects a
    # uint8 image. We flood from every image-border white pixel to identify
    # the connected background region.
    ff_mask = np.zeros((h_px + 2, w_px + 2), dtype=np.uint8)
    ff_image = (1 - white_mask) * 255  # any non-white pixel is a barrier
    seeds: List[Tuple[int, int]] = []
    for x in range(w_px):
        if white_mask[0, x]:
            seeds.append((x, 0))
        if white_mask[h_px - 1, x]:
            seeds.append((x, h_px - 1))
    for y in range(h_px):
        if white_mask[y, 0]:
            seeds.append((0, y))
        if white_mask[y, w_px - 1]:
            seeds.append((w_px - 1, y))
    for sx, sy in seeds:
        if ff_mask[sy + 1, sx + 1]:
            continue
        cv2.floodFill(ff_image, ff_mask, (sx, sy), 128)

    background = ff_mask[1:-1, 1:-1].astype(bool)
    return white_mask.astype(bool) & (~background)


def _pixel_polygon_to_mm(
    contour: np.ndarray, w_px: int, h_px: int, width_mm: float, height_mm: float
) -> List[Point]:
    scale_x = width_mm / max(w_px - 1, 1)
    scale_y = height_mm / max(h_px - 1, 1)
    return [
        Point(x=float(pt[0]) * scale_x, y=float(pt[1]) * scale_y)
        for pt in contour.reshape(-1, 2)
    ]


def _clean_mask(
    mask: np.ndarray, min_pixel_area: int, close_gaps: bool = True
) -> np.ndarray:
    """Prepare a per-colour mask for contour tracing.

    Steps:
      1. MORPH_CLOSE 3×3 (optional): fills single-pixel pinholes so a
         slightly noisy interior does not fragment a solid shape.
         DISABLE this for masks that come from a floodfill (already clean)
         so we do not accidentally bridge two adjacent ribbons that are
         separated by only a couple of dark pixels.
      2. MORPH_OPEN 3×3 (single iteration): erases the 1–2 pixel-wide anti-
         aliasing halos that JPEG compression leaves at every colour
         boundary. Text strokes at the 2000-pixel working resolution are 3+
         pixels wide and survive, so this is safe.
      3. Connected-component area filter: drops isolated blobs smaller than
         ``min_pixel_area``.
    """
    kernel = np.ones((3, 3), np.uint8)
    work = mask
    if close_gaps:
        work = cv2.morphologyEx(work, cv2.MORPH_CLOSE, kernel, iterations=1)
    opened = cv2.morphologyEx(work, cv2.MORPH_OPEN, kernel, iterations=1)

    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(opened, connectivity=8)
    if num_labels <= 1:
        return opened

    keep = np.zeros(num_labels, dtype=bool)
    for label_idx in range(1, num_labels):
        if int(stats[label_idx, cv2.CC_STAT_AREA]) >= min_pixel_area:
            keep[label_idx] = True

    out = np.zeros_like(opened)
    keep_labels = np.where(keep)[0]
    if keep_labels.size == 0:
        return out
    out[np.isin(labels, keep_labels)] = 1
    return out


def segment_regions(
    img: Image.Image,
    width_mm: float,
    height_mm: float,
    max_colors: int = 6,
) -> Tuple[List[Region], List[str]]:
    """Adaptive palette quantization + per-color contour tracing.

    Pipeline per surviving color:
      1. Build binary mask
      2. Close 1-pixel pinholes + drop tiny connected components (keeps thin strokes)
      3. findContours (external) + approxPolyDP with a stroke-aware epsilon
      4. Convert pixel polygons to millimetre coordinates
    """
    headroom = max(max_colors * 4, 24)
    palette, indices = _quantize_palette(img, headroom_colors=headroom)
    # ~ΔE 12 collapses near-duplicate shades that would look like the same
    # thread on fabric, but keeps distinct hues (green vs gold) separate.
    palette, indices = _merge_similar_palette(palette, indices, max_delta_e=12.0)

    h_px, w_px = indices.shape
    total_px = h_px * w_px
    if total_px == 0:
        return [], []

    # Scale-aware minimum feature area — roughly a 0.6mm² blob at the largest
    # supported artwork, floored so small uploads don't over-filter.
    px_per_mm = max((w_px / max(width_mm, 1.0)), (h_px / max(height_mm, 1.0)))
    min_feature_mm2 = 0.35
    min_pixel_area = max(12, int(min_feature_mm2 * px_per_mm * px_per_mm))

    foreground_white_mask = _foreground_white_mask(palette, indices)

    palette_stats: List[Tuple[int, Tuple[int, int, int], int]] = []
    for palette_idx, rgb in enumerate(palette):
        if _is_near_white(rgb):
            continue
        count = int(np.count_nonzero(indices == palette_idx))
        if count < max(min_pixel_area, int(total_px * 0.0003)):
            continue
        palette_stats.append((palette_idx, rgb, count))
    palette_stats.sort(key=lambda t: t[2], reverse=True)
    palette_stats = palette_stats[:max_colors]

    regions: List[Region] = []
    color_stops: List[str] = []
    region_counter = 0

    # Synthetic "foreground white" pass — any white pixels that don't touch the
    # image border are treated as a real fill colour (e.g. text ribbons, horse
    # silhouettes, mascot cutouts). Skipped when nothing survives the floodfill.
    fg_white_count = int(foreground_white_mask.sum())
    if fg_white_count >= min_pixel_area:
        palette_stats.append((-1, (255, 255, 255), fg_white_count))

    for palette_idx, rgb, _count in palette_stats:
        if palette_idx == -1:
            mask = foreground_white_mask.astype(np.uint8)
            # The foreground-white mask is already clean; skipping CLOSE keeps
            # adjacent ribbons that are separated by only a few dark pixels
            # from being fused into a single blob.
            mask = _clean_mask(mask, min_pixel_area=min_pixel_area, close_gaps=False)
        else:
            mask = (indices == palette_idx).astype(np.uint8)
            mask = _clean_mask(mask, min_pixel_area=min_pixel_area)

        # RETR_CCOMP gives a two-level hierarchy: outer contours + their
        # immediate holes. For each outer contour we attach its hole polygons
        # so downstream fill algorithms can skip them (letter counters,
        # cutouts, etc.).
        contours, hierarchy = cv2.findContours(
            mask, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_TC89_L1
        )
        if not contours or hierarchy is None:
            continue
        hierarchy = hierarchy[0]  # (N, 4): [next, prev, first_child, parent]

        hex_color = _rgb_to_hex(rgb)
        pending_regions: List[Region] = []

        def _simplify(cnt: np.ndarray) -> List[Point] | None:
            perimeter = float(cv2.arcLength(cnt, True))
            epsilon = max(0.4, min(1.5, 0.0018 * perimeter))
            simplified = cv2.approxPolyDP(cnt, epsilon, True)
            if len(simplified) < 3:
                return None
            return _pixel_polygon_to_mm(simplified, w_px, h_px, width_mm, height_mm)

        for cnt_idx, cnt in enumerate(contours):
            # Only process outer contours (parent == -1)
            if int(hierarchy[cnt_idx][3]) != -1:
                continue
            outer_area_px = float(cv2.contourArea(cnt))
            if outer_area_px < min_pixel_area:
                continue

            polygon = _simplify(cnt)
            if polygon is None:
                continue
            xs = [p.x for p in polygon]
            ys = [p.y for p in polygon]
            bbox_w = max(xs) - min(xs)
            bbox_h = max(ys) - min(ys)
            if bbox_w < 0.3 or bbox_h < 0.3:
                continue

            hole_polygons: List[List[Point]] = []
            net_area_px = outer_area_px
            child_idx = int(hierarchy[cnt_idx][2])
            while child_idx != -1:
                child_cnt = contours[child_idx]
                child_area = float(cv2.contourArea(child_cnt))
                # Keep only hole cutouts that are perceptibly large; ignore
                # 1-2 pixel pinholes so the fill isn't riddled with noise.
                if child_area >= max(min_pixel_area * 0.5, 20.0):
                    hole = _simplify(child_cnt)
                    if hole is not None:
                        hole_polygons.append(hole)
                        net_area_px -= child_area
                child_idx = int(hierarchy[child_idx][0])

            area_mm2 = (max(net_area_px, 0.0) / total_px) * width_mm * height_mm
            column_width_mm = min(bbox_w, bbox_h)

            pending_regions.append(
                Region(
                    id=f"r{region_counter}",
                    classification=RegionClass.UNKNOWN,
                    color_hex=hex_color,
                    color_index=-1,  # rewritten below once the color is committed
                    polygon=polygon,
                    holes=hole_polygons,
                    area_mm2=area_mm2,
                    column_width_mm=column_width_mm,
                )
            )
            region_counter += 1

        if not pending_regions:
            continue

        biggest_area = max(r.area_mm2 for r in pending_regions)
        total_area = sum(r.area_mm2 for r in pending_regions)
        design_area = width_mm * height_mm

        # Drop palette colors that are pure JPEG anti-aliasing halos: neither
        # any single blob nor the sum of all blobs represents a meaningful
        # portion of the design canvas. Small saturated accents (e.g. a
        # rotary badge with 20 spoke tips totalling ~10mm²) still pass
        # because MORPH_OPEN has already knocked halos down to <1mm² by the
        # time we reach here — the 5mm² total floor is safely above that.
        big_enough_single = biggest_area >= max(2.5, design_area * 0.0015)
        big_enough_total = total_area >= max(5.0, design_area * 0.002)
        if not (big_enough_single or big_enough_total):
            continue

        # Per-region halo cleanup: drop fragments that are tiny relative to
        # the largest region of this same color (unless this color is only
        # made of small fragments, in which case we keep them all — that's
        # the text-fragmented-ribbon case).
        if biggest_area >= 8.0:
            min_fragment_area = max(biggest_area * 0.005, 1.0)
            pending_regions = [
                r for r in pending_regions if r.area_mm2 >= min_fragment_area
            ]
        if not pending_regions:
            continue

        color_index = len(color_stops)
        color_stops.append(hex_color)
        for r in pending_regions:
            r.color_index = color_index
        regions.extend(pending_regions)

    return regions, color_stops
