"""In-memory job registry with disk persistence for artifacts."""

from __future__ import annotations

import json
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.config import settings
from app.models.job import JobSettings, JobStatus


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class JobRecord:
    def __init__(
        self,
        job_id: str,
        source_filename: str,
        upload_path: Path,
        settings_in: JobSettings,
    ) -> None:
        now = _utcnow()
        self.job_id = job_id
        self.source_filename = source_filename
        self.upload_path = upload_path
        self.settings = settings_in
        self.status = JobStatus.UPLOADED
        self.progress = 0.05
        self.message = "Uploaded"
        self.error: str | None = None
        self.created_at = now
        self.updated_at = now
        self.design_path: Path | None = None
        self.dst_path: Path | None = None
        self.preview: dict[str, Any] | None = None

    def touch(
        self,
        *,
        status: JobStatus | None = None,
        progress: float | None = None,
        message: str | None = None,
        error: str | None = None,
    ) -> None:
        if status is not None:
            self.status = status
        if progress is not None:
            self.progress = progress
        if message is not None:
            self.message = message
        if error is not None:
            self.error = error
        self.updated_at = _utcnow()

    def job_dir(self) -> Path:
        path = settings.storage_root / "jobs" / self.job_id
        path.mkdir(parents=True, exist_ok=True)
        return path


class JobStore:
    def __init__(self) -> None:
        self._jobs: dict[str, JobRecord] = {}

    def create(self, filename: str, data: bytes, job_settings: JobSettings) -> JobRecord:
        job_id = uuid.uuid4().hex[:12]
        upload_dir = settings.storage_root / "uploads"
        upload_dir.mkdir(parents=True, exist_ok=True)
        suffix = Path(filename).suffix.lower() or ".png"
        upload_path = upload_dir / f"{job_id}{suffix}"
        upload_path.write_bytes(data)

        record = JobRecord(job_id, filename, upload_path, job_settings)
        # Copy into job folder for durability
        dest = record.job_dir() / f"source{suffix}"
        shutil.copy2(upload_path, dest)
        record.upload_path = dest
        self._jobs[job_id] = record
        self._write_meta(record)
        return record

    def get(self, job_id: str) -> JobRecord | None:
        return self._jobs.get(job_id)

    def _write_meta(self, record: JobRecord) -> None:
        meta = {
            "job_id": record.job_id,
            "status": record.status.value,
            "progress": record.progress,
            "message": record.message,
            "error": record.error,
            "source_filename": record.source_filename,
            "settings": record.settings.model_dump(),
            "created_at": record.created_at.isoformat(),
            "updated_at": record.updated_at.isoformat(),
        }
        (record.job_dir() / "meta.json").write_text(json.dumps(meta, indent=2))


job_store = JobStore()
