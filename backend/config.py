"""Application configuration loaded from environment variables / .env."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    llm_provider: Literal["mock", "openrouter", "openai", "gemini", "anthropic"] = "mock"
    openrouter_api_key: str = ""
    openrouter_model: str = "nvidia/nemotron-3.5-super-vl:free"
    openrouter_fallback_models: str = (
        "google/gemma-4-31b-it:free,google/gemma-4-26b-a4b-it:free,recursive/flint-v1.1:free,openrouter/free"
    )
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-3-5-haiku-latest"
    lablens_db_path: str = "data/lablens.db"
    lablens_log_level: str = "INFO"
    lablens_allowed_origins: str = (
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173,http://127.0.0.1:4173"
    )

    @property
    def allowed_origins(self) -> set[str]:
        return {o.strip() for o in self.lablens_allowed_origins.split(",") if o.strip()}

    @property
    def db_path(self) -> Path:
        p = Path(self.lablens_db_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        return p


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
