"""Job API routes."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

from app.models.design import EmbroideryMode, Fabric
from app.models.job import JobCreateResponse, JobSettings, JobStatusResponse, PreviewPayload
from app.services.job_store import job_store
from app.services.pipeline import process_job

router = APIRouter(prefix="/api/jobs", tags=["jobs"])
_executor = ThreadPoolExecutor(max_workers=2)


def _to_status(record) -> JobStatusResponse:
    return JobStatusResponse(
        job_id=record.job_id,
        status=record.status,
        progress=record.progress,
        message=record.message,
        created_at=record.created_at,
        updated_at=record.updated_at,
        error=record.error,
        settings=record.settings,
        source_filename=record.source_filename,
    )


@router.post("", response_model=JobCreateResponse)
async def create_job(
    file: UploadFile = File(...),
    width_in: float = Form(3.0),
    height_in: float | None = Form(None),
    fabric: Fabric = Form(Fabric.TWILL),
    mode: EmbroideryMode = Form(EmbroideryMode.PATCH),
) -> JobCreateResponse:
    if not file.filename:
        raise HTTPException(status_code=400, detail="Filename required")
    suffix = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
    if suffix not in {"png", "jpg", "jpeg", "svg", "webp"}:
        raise HTTPException(status_code=400, detail="Supported uploads: PNG, JPG, SVG, WEBP")

    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="Empty file")

    # SVG: rasterize later; for MVP accept and let Pillow fail clearly if unsupported
    settings = JobSettings(width_in=width_in, height_in=height_in, fabric=fabric, mode=mode)
    record = job_store.create(file.filename, data, settings)
    _executor.submit(process_job, record.job_id)
    return JobCreateResponse(job_id=record.job_id, status=record.status)


@router.get("/{job_id}", response_model=JobStatusResponse)
def get_job(job_id: str) -> JobStatusResponse:
    record = job_store.get(job_id)
    if not record:
        raise HTTPException(status_code=404, detail="Job not found")
    return _to_status(record)


@router.get("/{job_id}/preview", response_model=PreviewPayload)
def get_preview(job_id: str) -> PreviewPayload:
    record = job_store.get(job_id)
    if not record:
        raise HTTPException(status_code=404, detail="Job not found")
    if not record.preview:
        # Try disk
        preview_path = record.job_dir() / "preview.json"
        if preview_path.exists():
            record.preview = json.loads(preview_path.read_text())
        else:
            raise HTTPException(status_code=409, detail="Preview not ready")
    return PreviewPayload(**record.preview)


@router.get("/{job_id}/design.json")
def get_design(job_id: str) -> FileResponse:
    record = job_store.get(job_id)
    if not record:
        raise HTTPException(status_code=404, detail="Job not found")
    path = record.design_path or (record.job_dir() / "design.json")
    if not path.exists():
        raise HTTPException(status_code=409, detail="Design not ready")
    return FileResponse(path, media_type="application/json", filename="design.json")


@router.get("/{job_id}/export.dst")
def get_dst(job_id: str) -> FileResponse:
    record = job_store.get(job_id)
    if not record:
        raise HTTPException(status_code=404, detail="Job not found")
    path = record.dst_path or (record.job_dir() / f"{job_id}.dst")
    if not path.exists():
        raise HTTPException(status_code=409, detail="DST not ready")
    return FileResponse(
        path,
        media_type="application/octet-stream",
        filename=f"{job_id}.dst",
    )


@router.get("/{job_id}/export.pes")
def get_pes(job_id: str) -> FileResponse:
    """PES is preferred for online viewers because it carries thread colours
    natively — the DST format does not, so plain-DST viewers show a rainbow
    palette instead of the design's real threads."""
    record = job_store.get(job_id)
    if not record:
        raise HTTPException(status_code=404, detail="Job not found")
    base = record.dst_path or (record.job_dir() / f"{job_id}.dst")
    path = base.with_suffix(".pes")
    if not path.exists():
        raise HTTPException(status_code=409, detail="PES not ready")
    return FileResponse(
        path,
        media_type="application/octet-stream",
        filename=f"{job_id}.pes",
    )


@router.get("/{job_id}/export.zip")
def get_bundle(job_id: str) -> FileResponse:
    """Bundle DST + EDR + INF + PES together. DST viewers that read EDR/INF
    sidecars only see the correct colours when the sidecar sits next to the
    DST — shipping them zipped means downstream tools can extract everything
    into the same folder."""
    import zipfile

    record = job_store.get(job_id)
    if not record:
        raise HTTPException(status_code=404, detail="Job not found")
    base = record.dst_path or (record.job_dir() / f"{job_id}.dst")
    if not base.exists():
        raise HTTPException(status_code=409, detail="Job not ready")
    bundle = base.with_suffix(".zip")
    with zipfile.ZipFile(bundle, "w", zipfile.ZIP_DEFLATED) as zf:
        for suffix in (".dst", ".edr", ".inf", ".pes"):
            sidecar = base.with_suffix(suffix)
            if sidecar.exists():
                zf.write(sidecar, arcname=sidecar.name)
    return FileResponse(
        bundle,
        media_type="application/zip",
        filename=f"{job_id}.zip",
    )
