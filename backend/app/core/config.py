"""Application settings loaded from environment variables (never hardcoded)."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=None, extra="ignore")

    app_name: str = "Plataforma de Cartera de Inversión"
    app_env: Literal["development", "staging", "production"] = "development"

    # Network binding: a specific address only, never all interfaces.
    api_host: str = "127.0.0.1"
    api_port: int = 8000

    # Database (all required; no defaults for credentials).
    postgres_host: str = "127.0.0.1"
    postgres_port: int = 5432
    postgres_user: str
    postgres_password: SecretStr
    postgres_db: str

    # JWT / session management (used from Sub-Task 3).
    jwt_secret_key: SecretStr
    jwt_algorithm: Literal["HS256", "HS384", "HS512"] = "HS256"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 7

    # CORS: comma separated explicit origins (no wildcards).
    cors_origins: str = "http://127.0.0.1:5173,http://localhost:5173"

    # AI assistant (Sub-Task 7): any OpenAI-compatible chat-completions endpoint (watsonx, OpenAI...).
    # All three of base URL, API key and model must be set to enable the LLM; otherwise the
    # deterministic template fallback is used. The key comes from the environment only.
    llm_base_url: str | None = None
    llm_api_key: SecretStr | None = None
    llm_model: str | None = None
    llm_temperature: float = Field(default=0.2, ge=0.0, le=1.0)
    llm_max_tokens: int = Field(default=900, ge=64, le=4000)
    llm_timeout_seconds: float = Field(default=20.0, gt=0, le=120)

    @field_validator("api_host")
    @classmethod
    def _reject_all_interfaces(cls, value: str) -> str:
        if value in {"0.0.0.0", "::", ""}:
            raise ValueError("API_HOST must be a specific address, not all interfaces")
        return value

    @field_validator("jwt_secret_key")
    @classmethod
    def _require_strong_secret(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value()) < 32:
            raise ValueError("JWT_SECRET_KEY must be at least 32 characters")
        return value

    @field_validator("cors_origins")
    @classmethod
    def _reject_wildcard_origins(cls, value: str) -> str:
        if "*" in value:
            raise ValueError("CORS_ORIGINS must list explicit origins (no wildcard)")
        return value

    @field_validator("llm_base_url", "llm_api_key", "llm_model", mode="before")
    @classmethod
    def _blank_is_unset(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("llm_base_url")
    @classmethod
    def _require_https_llm(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip().rstrip("/")
        if not value.startswith("https://"):
            raise ValueError("LLM_BASE_URL must use https://")
        return value

    @property
    def llm_enabled(self) -> bool:
        return bool(self.llm_base_url and self.llm_api_key and self.llm_model)

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def database_url(self) -> URL:
        # URL.create escapes special characters in credentials.
        return URL.create(
            drivername="postgresql+asyncpg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]  # values come from the environment
