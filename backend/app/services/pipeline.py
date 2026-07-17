"""Orchestrates clean → segment → stitch → export for a job."""

from __future__ import annotations

import json
from typing import Any

from app.models.design import DesignDocument
from app.models.job import JobStatus
from app.services.dst_exporter import export_dst
from app.services.image_pipeline import clean_and_load, segment_regions
from app.services.job_store import JobRecord, job_store
from app.services.stitch_engine import default_params, generate_stitches


def _preview_from_design(design: DesignDocument) -> dict[str, Any]:
    paths: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for pt in design.stitches:
        if pt.command == "color_change":
            color = (
                design.color_stops[pt.color_index]
                if pt.color_index is not None and pt.color_index < len(design.color_stops)
                else "#000000"
            )
            current = {"color": color, "points": [[pt.x, pt.y]]}
            paths.append(current)
            continue
        if pt.command == "end":
            break
        if current is None:
            current = {"color": design.color_stops[0] if design.color_stops else "#000000", "points": []}
            paths.append(current)
        if pt.command == "jump":
            # start a new subpath visually
            current = {"color": current["color"], "points": [[pt.x, pt.y]]}
            paths.append(current)
        else:
            current["points"].append([pt.x, pt.y])

    return {
        "job_id": design.job_id,
        "width_mm": design.width_in * 25.4,
        "height_mm": design.height_in * 25.4,
        "color_stops": design.color_stops,
        "paths": paths,
        "region_count": len(design.regions),
        "stitch_count": sum(1 for s in design.stitches if s.command == "stitch"),
        "design": design.model_dump(),
    }


def process_job(job_id: str) -> JobRecord:
    record = job_store.get(job_id)
    if record is None:
        raise KeyError(job_id)

    try:
        record.touch(status=JobStatus.CLEANING, progress=0.15, message="Cleaning artwork")
        job_store._write_meta(record)
        img = clean_and_load(record.upload_path)

        width_in = record.settings.width_in
        if record.settings.height_in:
            height_in = record.settings.height_in
        else:
            # Preserve aspect from cleaned image
            w, h = img.size
            height_in = width_in * (h / max(w, 1))

        width_mm = width_in * 25.4
        height_mm = height_in * 25.4

        record.touch(status=JobStatus.SEGMENTING, progress=0.4, message="Detecting colors and shapes")
        job_store._write_meta(record)
        regions, color_stops = segment_regions(img, width_mm, height_mm)

        design = DesignDocument(
            job_id=record.job_id,
            source_filename=record.source_filename,
            width_in=width_in,
            height_in=height_in,
            fabric=record.settings.fabric,
            mode=record.settings.mode,
            params=default_params(),
            regions=regions,
            color_stops=color_stops,
        )

        record.touch(status=JobStatus.STITCHING, progress=0.65, message="Generating stitches")
        job_store._write_meta(record)
        design = generate_stitches(design)

        design_path = record.job_dir() / "design.json"
        design_path.write_text(json.dumps(design.model_dump(), indent=2))
        record.design_path = design_path

        record.touch(status=JobStatus.EXPORTING, progress=0.85, message="Exporting DST")
        job_store._write_meta(record)
        dst_path = record.job_dir() / f"{record.job_id}.dst"
        export_dst(design, dst_path)
        record.dst_path = dst_path

        record.preview = _preview_from_design(design)
        (record.job_dir() / "preview.json").write_text(json.dumps(record.preview, indent=2))

        record.touch(status=JobStatus.COMPLETED, progress=1.0, message="Ready")
        job_store._write_meta(record)
        return record
    except Exception as exc:  # noqa: BLE001 - surface any pipeline failure to job status
        record.touch(status=JobStatus.FAILED, message="Processing failed", error=str(exc))
        job_store._write_meta(record)
        raise
