from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
ENV_FILE = BACKEND_DIR / ".env"

_DISALLOWED_PROD_HOSTS = frozenset({"testserver", "localhost", "127.0.0.1", "::1", "*"})
_PLACEHOLDER_SECRET_MARKERS = ("replace_with", "changeme", "example", "placeholder", "your_secret")


def _looks_like_placeholder(value: str) -> bool:
    lowered = value.strip().lower()
    return any(marker in lowered for marker in _PLACEHOLDER_SECRET_MARKERS)


class Settings(BaseSettings):
    """Centralized, validated application configuration loaded from environment."""

    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE) if ENV_FILE.exists() else None,
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_name: str = "Twiggy Genie API"
    app_version: str = "1.0.0"
    environment: Literal["development", "staging", "production", "test"] = "development"
    api_prefix: str = "/api"

    # Database
    database_url: str | None = None
    db_pool_size: int = Field(default=5, ge=1, le=50)
    db_max_overflow: int = Field(default=10, ge=0, le=100)
    db_pool_pre_ping: bool = True

    # JWT authentication (secret MUST come from environment; never hardcoded)
    jwt_secret: str | None = None
    jwt_algorithm: Literal["HS256"] = "HS256"
    jwt_issuer: str = "twiggy-genie"
    jwt_audience: str = "twiggy-genie-api"
    jwt_expiry_minutes: int = Field(default=60, ge=1, le=1440)

    # Evaluation token issuance policy (F1)
    # - In non-production, unauthenticated callers may request tokens for fresh identities only
    #   (reusing an existing user_id is ALWAYS rejected without the harness API key).
    # - In production, eval token issuance requires EVAL_TOKEN_API_KEY (or must be disabled).
    eval_token_enabled: bool = True
    eval_token_api_key: str | None = None

    # Commerce / guardrails
    currency: Literal["INR"] = "INR"
    confirmation_ttl_seconds: int = Field(default=300, ge=30, le=3600)
    reconfirm_threshold_paise: int = Field(default=200_000, ge=1)  # ₹2,000.00
    max_item_quantity: int = Field(default=50, ge=1, le=100)
    strict_allergen_verification: bool = False
    allow_simulated_tracking: bool = False

    # CORS
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    # MCP server (F6: no 'testserver' in defaults; test config adds it explicitly)
    mcp_enabled: bool = True
    mcp_path: str = "/mcp"
    mcp_allowed_hosts: str = "localhost,127.0.0.1"
    mcp_issuer_url: str = "http://localhost:8000"
    mcp_resource_server_url: str = "http://localhost:8000/mcp"

    # Optional AI provider / pricing metadata (for honest eval cost reporting)
    ai_provider: str | None = None
    ai_model: str | None = None
    ai_api_key: str | None = None
    ai_input_cost_per_1m_tokens_usd: float | None = Field(default=None, ge=0)
    ai_output_cost_per_1m_tokens_usd: float | None = Field(default=None, ge=0)

    # Logging
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    log_format: Literal["json", "text"] = "json"

    @field_validator(
        "database_url",
        "jwt_secret",
        "eval_token_api_key",
        "ai_provider",
        "ai_model",
        "ai_api_key",
        mode="before",
    )
    @classmethod
    def _empty_string_to_none(cls, value: object) -> object:
        if isinstance(value, str) and value.strip() == "":
            return None
        return value

    @field_validator("mcp_path")
    @classmethod
    def _normalize_mcp_path(cls, value: str) -> str:
        normalized = value.strip() or "/mcp"
        if not normalized.startswith("/"):
            normalized = "/" + normalized
        return normalized.rstrip("/") or "/mcp"

    @model_validator(mode="after")
    def _enforce_production_safety(self) -> "Settings":
        if self.environment == "production":
            self.validate_production_config()
        return self

    def validate_production_config(self) -> None:
        """Fail fast with safe, secret-free error messages when production config is unsafe."""
        errors: list[str] = []

        if not self.database_url:
            errors.append("DATABASE_URL is required in production.")
        elif self.database_url.startswith("sqlite"):
            errors.append("DATABASE_URL must point to PostgreSQL (not SQLite) in production.")

        if not self.jwt_secret:
            errors.append("JWT_SECRET is required in production.")
        elif len(self.jwt_secret) < 32:
            errors.append("JWT_SECRET must be at least 32 characters long in production.")
        elif _looks_like_placeholder(self.jwt_secret):
            errors.append("JWT_SECRET must not use a placeholder value in production.")

        if self.eval_token_enabled:
            if not self.eval_token_api_key:
                errors.append(
                    "EVAL_TOKEN_API_KEY is required in production when EVAL_TOKEN_ENABLED=true "
                    "(or set EVAL_TOKEN_ENABLED=false)."
                )
            elif len(self.eval_token_api_key) < 16 or _looks_like_placeholder(self.eval_token_api_key):
                errors.append("EVAL_TOKEN_API_KEY must be at least 16 non-placeholder characters in production.")

        if self.mcp_enabled:
            for field_name, url_val in (
                ("MCP_ISSUER_URL", self.mcp_issuer_url),
                ("MCP_RESOURCE_SERVER_URL", self.mcp_resource_server_url),
            ):
                parsed = urlparse(url_val or "")
                if parsed.scheme != "https" or not parsed.hostname:
                    errors.append(f"{field_name} must be a valid https:// URL in production.")
                elif parsed.hostname.lower() in _DISALLOWED_PROD_HOSTS:
                    errors.append(f"{field_name} must not use a local/test hostname in production.")

            hosts = self.mcp_allowed_hosts_list
            if not hosts:
                errors.append("MCP_ALLOWED_HOSTS must contain at least one production hostname.")
            else:
                for raw_host in hosts:
                    host_only = raw_host.split(":", 1)[0].strip().lower()
                    if not host_only or "*" in host_only or host_only in _DISALLOWED_PROD_HOSTS:
                        errors.append(
                            f"MCP_ALLOWED_HOSTS contains disallowed production host entry: '{raw_host}'."
                        )

        if errors:
            raise ValueError("Invalid production configuration: " + " ".join(errors))

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def mcp_allowed_hosts_list(self) -> list[str]:
        return [host.strip() for host in self.mcp_allowed_hosts.split(",") if host.strip()]

    def require_database_url(self) -> str:
        if not self.database_url:
            raise RuntimeError("DATABASE_URL is missing from environment configuration.")
        return self.database_url

    def require_jwt_secret(self) -> str:
        if not self.jwt_secret or len(self.jwt_secret) < 32:
            raise RuntimeError(
                "JWT_SECRET must be set in environment configuration and be at least 32 characters long."
            )
        return self.jwt_secret


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance. Call get_settings.cache_clear() in tests when overriding env."""
    return Settings()
