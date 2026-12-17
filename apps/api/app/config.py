from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(Path(__file__).resolve().parents[3] / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "PeopleOS API"
    api_prefix: str = "/api/v1"

    database_url: str = "postgresql+psycopg://peopleos:peopleos_dev_secret@localhost:5432/peopleos"
    test_database_url: str = "postgresql+psycopg://peopleos:peopleos_dev_secret@localhost:5432/peopleos_test"
    redis_url: str = "redis://localhost:6379/0"

    jwt_secret_key: str = "peopleos-dev-jwt-secret-change-in-production-min-32-bytes"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7

    field_encryption_key: str = "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY="
    field_encryption_key_version: int = 1
    blind_index_secret: str = "peopleos-dev-blind-index-secret-change-in-prod"

    manager_scope_subtree: bool = True
    min_anonymity_group_size: int = 5

    storage_dir: str = "/home/antigravity/peopleos/storage"

    llm_provider: str = "mock"
    llm_model: str = "peopleos-grounded-local-v1"
    openai_api_key: str = ""
    anthropic_api_key: str = ""
    gemini_api_key: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
