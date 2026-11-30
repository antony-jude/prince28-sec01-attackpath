"""All settings come from environment variables or a local .env file."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "attackpath"
    app_env: Literal["local", "ci", "production"]
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    data_file: Path = Path("data/sample_records.json")
    database_url: str = "postgresql://localhost:5432/attackpath"
    # CI passes the commit SHA into the image; local development identifies itself as dev.
    git_sha: str = "dev"
    gemini_api_key: str = ""
    groq_api_key: str = ""
    llm_primary_model: str = "gemini-3.6-flash"
    llm_fallback_model: str = "openai/gpt-oss-20b"
    llm_primary_base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai"
    llm_fallback_base_url: str = "https://api.groq.com/openai/v1"
    llm_timeout_seconds: float = 30.0
    usd_inr: float = 95.0
    prompts_dir: Path = Path("prompts")
    redis_url: str = "redis://localhost:6379"
    manifest_file: Path = Path("data/manifest.jsonl")
    admin_token: str = ""
    ingest_max_tries: int = 3
    # Chunking (Day 11). Sizes are in tokens: about 4 characters each.
    chunk_strategy: Literal["fixed", "structure"] = "structure"
    chunk_tokens: int = 400  # the most a chunk may hold
    chunk_overlap: int = 60  # tokens repeated between two neighbours (fixed strategy only)
    ingest_rpm: float = 12.0


@lru_cache
def get_settings() -> Settings:
    """Build the settings once and reuse them."""
    return Settings()
