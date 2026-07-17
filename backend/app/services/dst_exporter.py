"""DST export via pyembroidery (machine-tested Tajima writer)."""

from __future__ import annotations

from pathlib import Path

from pyembroidery import EmbPattern, JUMP, write_dst

from app.models.design import DesignDocument

# Embroidery unit in pyembroidery is 0.1 mm
MM_TO_UNIT = 10.0


def design_to_pattern(design: DesignDocument) -> EmbPattern:
    pattern = EmbPattern()
    for stop in design.color_stops:
        pattern.add_thread({"hex": stop, "name": stop, "description": stop})

    for pt in design.stitches:
        x = int(round(pt.x * MM_TO_UNIT))
        y = int(round(pt.y * MM_TO_UNIT))
        if pt.command == "end":
            pattern.end()
            break
        if pt.command == "color_change":
            pattern.color_change()
            continue
        if pt.command == "jump":
            pattern.add_stitch_absolute(JUMP, x, y)
            continue
        pattern.stitch_abs(x, y)
    else:
        pattern.end()

    pattern.extras["name"] = design.job_id[:8]
    return pattern


def export_dst(design: DesignDocument, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    pattern = design_to_pattern(design)
    write_dst(pattern, str(path))
    return path
