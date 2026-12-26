from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str = Field(
        default="postgresql+asyncpg://localhost:5432/rto_intercept"
    )
    tms_base_url: str = Field(default="https://d2fx6o52qv8n2b.cloudfront.net")
    tms_api_key: str = Field(default="")
    tms_test_api_key: str = Field(default="")

    llm_provider: str = Field(default="gemini")
    llm_api_key: str = Field(default="")
    llm_model: str = Field(default="gemini-3.5-flash-lite")

    enable_eval_hooks: bool = Field(default=False)
    ops_password: str = Field(default="")
    app_encryption_key: str = Field(default="")
    shadow_mode: bool = Field(default=False)
    chaos_enabled: bool = Field(default=False)
    require_confirmation_in_eval: bool = Field(default=False)

    poll_interval_seconds: int = Field(default=30)
    tms_rpm_limit: int = Field(default=24)
    tms_max_retries: int = Field(default=4)
    tms_timeout_seconds: float = Field(default=8.0)
    log_level: str = Field(default="INFO")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
