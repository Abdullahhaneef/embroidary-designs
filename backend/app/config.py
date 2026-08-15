"""Application settings."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="EMB_")

    app_name: str = "Embroidery Digitizing API"
    storage_root: Path = Path(__file__).resolve().parent.parent / "storage"
    cors_origins: list[str] = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]
    # Stitch defaults (mm). Densities are intentionally tight — 0.4mm thread
    # laid at 0.35-0.30mm spacing gives 15-30% overlap so fills read as solid
    # coverage both in digital viewers and on fabric. Loose spacings show as
    # visible parallel lines in third-party DST viewers.
    satin_density_mm: float = 0.30
    fill_density_mm: float = 0.35
    pull_compensation_mm: float = 0.3
    default_fabric: str = "twill"


settings = Settings()
settings.storage_root.mkdir(parents=True, exist_ok=True)
(settings.storage_root / "uploads").mkdir(exist_ok=True)
(settings.storage_root / "jobs").mkdir(exist_ok=True)
