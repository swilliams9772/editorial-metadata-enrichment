from __future__ import annotations

from pathlib import Path
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    app_debug: bool = True
    app_host: str = "0.0.0.0"
    app_port: int = 8000

    database_url: str = f"sqlite+aiosqlite:///{PROJECT_ROOT / 'data' / 'editorial.db'}"

    openai_api_key: str = ""
    openai_model: str = "gpt-4o"
    openai_temperature: float = 0.1

    policy_escalation_threshold: float = 0.7
    confidence_review_threshold: float = 0.8

    max_review_queue_size: int = 500
    review_sla_hours: int = 24

    taxonomy_path: str = str(PROJECT_ROOT / "config" / "taxonomy_v1.yaml")

    @property
    def is_development(self) -> bool:
        return self.app_env == "development"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
