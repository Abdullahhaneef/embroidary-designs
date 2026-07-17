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
    # MVP stitch defaults (mm)
    satin_density_mm: float = 0.38
    fill_density_mm: float = 0.48
    pull_compensation_mm: float = 0.3
    default_fabric: str = "twill"


settings = Settings()
settings.storage_root.mkdir(parents=True, exist_ok=True)
(settings.storage_root / "uploads").mkdir(exist_ok=True)
(settings.storage_root / "jobs").mkdir(exist_ok=True)
