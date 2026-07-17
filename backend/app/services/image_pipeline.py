"""Image clean + color segmentation → region polygons (MVP stub with real geometry)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

from app.models.design import Point, Region, RegionClass


def clean_and_load(path: Path, max_side: int = 800) -> Image.Image:
    """Load artwork, flatten alpha onto white, lightly enhance, resize."""
    if path.suffix.lower() == ".svg":
        raise ValueError(
            "SVG rasterization is not in MVP yet — please upload PNG or JPG."
        )
    img = Image.open(path).convert("RGBA")
    background = Image.new("RGBA", img.size, (255, 255, 255, 255))
    flat = Image.alpha_composite(background, img).convert("RGB")

    # Mild contrast stretch via autocontrast-like percentile clip
    arr = np.asarray(flat).astype(np.float32)
    for c in range(3):
        channel = arr[:, :, c]
        lo, hi = np.percentile(channel, (2, 98))
        if hi > lo:
            arr[:, :, c] = np.clip((channel - lo) * (255.0 / (hi - lo)), 0, 255)
    flat = Image.fromarray(arr.astype(np.uint8), mode="RGB")

    w, h = flat.size
    scale = min(1.0, max_side / max(w, h))
    if scale < 1.0:
        flat = flat.resize((int(w * scale), int(h * scale)), Image.Resampling.LANCZOS)
    return flat


def _rgb_to_hex(rgb: tuple[int, int, int]) -> str:
    return f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"


def _quantize_colors(img: Image.Image, max_colors: int = 6) -> Image.Image:
    return img.convert("P", palette=Image.ADAPTIVE, colors=max_colors).convert("RGB")


def _mask_bbox_polygon(mask: np.ndarray, width_mm: float, height_mm: float) -> list[Point]:
    """Convert a binary mask bbox into a rectangle polygon in mm coordinates."""
    ys, xs = np.where(mask)
    if len(xs) == 0:
        return []
    h_px, w_px = mask.shape
    x0, x1 = int(xs.min()), int(xs.max())
    y0, y1 = int(ys.min()), int(ys.max())
    # Image origin top-left; embroidery Y often flips — keep top-left for preview consistency
    def px_to_mm(x: int, y: int) -> Point:
        return Point(
            x=(x / max(w_px - 1, 1)) * width_mm,
            y=(y / max(h_px - 1, 1)) * height_mm,
        )

    return [
        px_to_mm(x0, y0),
        px_to_mm(x1, y0),
        px_to_mm(x1, y1),
        px_to_mm(x0, y1),
    ]


def segment_regions(
    img: Image.Image,
    width_mm: float,
    height_mm: float,
    max_colors: int = 6,
) -> tuple[list[Region], list[str]]:
    """
    MVP segmentation: adaptive color quantization + per-color bounding regions.
    Phase 2 will replace bbox polygons with true contours / Potrace paths.
    """
    quantized = _quantize_colors(img, max_colors=max_colors)
    arr = np.asarray(quantized)
    h, w, _ = arr.shape
    flat = arr.reshape(-1, 3)
    # Unique colors excluding near-white background
    uniq, counts = np.unique(flat, axis=0, return_counts=True)
    colors: list[tuple[tuple[int, int, int], int]] = []
    for color, count in zip(uniq, counts):
        rgb = (int(color[0]), int(color[1]), int(color[2]))
        if rgb[0] > 245 and rgb[1] > 245 and rgb[2] > 245:
            continue
        if count < (h * w) * 0.002:  # drop tiny speckles
            continue
        colors.append((rgb, int(count)))
    colors.sort(key=lambda c: c[1], reverse=True)

    regions: list[Region] = []
    color_stops: list[str] = []
    for idx, (rgb, count) in enumerate(colors[:max_colors]):
        hex_color = _rgb_to_hex(rgb)
        color_stops.append(hex_color)
        mask = np.all(arr == np.array(rgb, dtype=np.uint8), axis=2)
        polygon = _mask_bbox_polygon(mask, width_mm, height_mm)
        if len(polygon) < 3:
            continue
        area_ratio = count / (h * w)
        area_mm2 = area_ratio * width_mm * height_mm
        # Rough column width from bbox
        xs = [p.x for p in polygon]
        ys = [p.y for p in polygon]
        col_w = min(max(xs) - min(xs), max(ys) - min(ys))
        regions.append(
            Region(
                id=f"r{idx}",
                classification=RegionClass.UNKNOWN,
                color_hex=hex_color,
                color_index=idx,
                polygon=polygon,
                area_mm2=area_mm2,
                column_width_mm=col_w,
            )
        )
    return regions, color_stops
