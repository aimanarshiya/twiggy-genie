from __future__ import annotations

import ipaddress
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, Self
from urllib.parse import urlparse

from pydantic import BaseModel, Field, SecretStr, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
ENV_FILE = BACKEND_DIR / ".env"

_DEPLOYED_ENVIRONMENTS = frozenset({"staging", "production"})
_DISALLOWED_DEPLOYED_HOSTS = frozenset({"testserver", "localhost"})
_PLACEHOLDER_SECRET_MARKERS = ("replace_with", "changeme", "example", "placeholder", "your_secret")
_SENSITIVE_FIELDS = frozenset({"database_url", "jwt_secret", "eval_token_api_key", "tracking_simulator_api_key", "ai_api_key"})
_DNS_LABEL = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


def _secret_value(value: SecretStr | str | None) -> str | None:
    if isinstance(value, SecretStr):
        return value.get_secret_value()
    return value


def _redact_validation_input(value: object) -> object:
    if isinstance(value, SecretStr):
        return "**********"
    if isinstance(value, BaseModel):
        return _redact_validation_input(value.model_dump(mode="python"))
    if isinstance(value, dict):
        return {
            key: (
                "**********"
                if isinstance(key, str) and key.lower() in _SENSITIVE_FIELDS
                else _redact_validation_input(item)
            )
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_redact_validation_input(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_redact_validation_input(item) for item in value)
    return value


def _redact_validation_error(error: dict[str, object]) -> dict[str, object]:
    safe_error = dict(error)
    location = safe_error.get("loc", ())
    if (
        isinstance(location, tuple)
        and location
        and isinstance(location[0], str)
        and location[0].lower() in _SENSITIVE_FIELDS
    ):
        if "input" in safe_error:
            safe_error["input"] = "**********"
    elif not location and isinstance(safe_error.get("input"), str):
        safe_error["input"] = "[redacted configuration input]"
    elif "input" in safe_error:
        safe_error["input"] = _redact_validation_input(safe_error["input"])
    return safe_error


def _normalize_mcp_host_entry(entry: str) -> str:
    raw = entry.strip()
    if not raw:
        raise ValueError("empty host")
    if "*" in raw:
        raise ValueError("wildcard hosts are not allowed")
    if "/" in raw:
        try:
            network = ipaddress.ip_network(raw, strict=False)
        except ValueError:
            raise ValueError("malformed host or IP network") from None
        disallowed_networks = (
            ipaddress.ip_network("127.0.0.0/8"),
            ipaddress.ip_network("::1/128"),
            ipaddress.ip_network("0.0.0.0/32"),
            ipaddress.ip_network("::/128"),
        )
        if any(
            network.version == disallowed.version and network.overlaps(disallowed)
            for disallowed in disallowed_networks
        ):
            raise ValueError("loopback or unspecified IP networks are not allowed")
        return str(network)

    try:
        address = ipaddress.ip_address(raw)
    except ValueError:
        address = None
    if address is not None:
        return f"[{address.compressed}]" if address.version == 6 else address.compressed
    if "%" in raw:
        raise ValueError("scoped IP addresses are not valid host entries")

    try:
        parsed = urlparse(f"//{raw}")
        hostname = parsed.hostname
        port = parsed.port
    except ValueError:
        raise ValueError("malformed host or port") from None
    if (
        not hostname
        or parsed.path
        or parsed.query
        or parsed.fragment
        or parsed.username is not None
        or parsed.password is not None
    ):
        raise ValueError("malformed host entry")

    if hostname.endswith("."):
        hostname = hostname[:-1]
    if not hostname:
        raise ValueError("empty hostname")
    try:
        address = ipaddress.ip_address(hostname)
    except ValueError:
        try:
            hostname = hostname.encode("idna").decode("ascii").lower()
        except UnicodeError:
            raise ValueError("malformed hostname") from None
        labels = hostname.split(".")
        if (
            len(hostname) > 253
            or any(not _DNS_LABEL.fullmatch(label) for label in labels)
            or all(label.isdigit() for label in labels)
        ):
            raise ValueError("malformed hostname")
    else:
        hostname = address.compressed
        if address.version == 6:
            hostname = f"[{hostname}]"

    if port is not None and not 1 <= port <= 65535:
        raise ValueError("invalid port")
    return f"{hostname}:{port}" if port is not None else hostname


def _host_is_disallowed(host_entry: str) -> bool:
    normalized = _normalize_mcp_host_entry(host_entry)
    if "/" in normalized:
        return False
    host = urlparse(f"//{normalized}").hostname or normalized
    if host.startswith("[") and host.endswith("]"):
        host = host[1:-1]
    if host.rstrip(".").lower() in _DISALLOWED_DEPLOYED_HOSTS:
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return address.is_loopback or address.is_unspecified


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
        hide_input_in_errors=True,
    )

    # Application
    app_name: str = "Twiggy Genie API"
    app_version: str = "1.0.0"
    environment: Literal["development", "staging", "production", "test"] = "development"
    api_prefix: str = "/api"

    # Database
    database_url: SecretStr | None = None
    db_pool_size: int = Field(default=5, ge=1, le=50)
    db_max_overflow: int = Field(default=10, ge=0, le=100)
    db_pool_pre_ping: bool = True

    # JWT authentication (secret MUST come from environment; never hardcoded)
    jwt_secret: SecretStr | None = None
    jwt_algorithm: Literal["HS256"] = "HS256"
    jwt_issuer: str = "twiggy-genie"
    jwt_audience: str = "twiggy-genie-api"
    jwt_expiry_minutes: int = Field(default=60, ge=1, le=1440)

    # Separate Supabase customer-token verification; opt-in to preserve evaluation deployments.
    supabase_customer_auth_enabled: bool = False
    supabase_url: str | None = None
    supabase_auth_audience: Literal["authenticated"] = "authenticated"

    # Evaluation token issuance policy (F1)
    # - In local development/test, unauthenticated callers may request tokens for fresh identities only
    #   (reusing an existing user_id is ALWAYS rejected without the harness API key).
    # - In staging and production, eval token issuance requires EVAL_TOKEN_API_KEY (or must be disabled).
    eval_token_enabled: bool = True
    eval_token_api_key: SecretStr | None = None

    # Commerce / guardrails
    currency: Literal["INR"] = "INR"
    confirmation_ttl_seconds: int = Field(default=300, ge=30, le=3600)
    reconfirm_threshold_paise: int = Field(default=200_000, ge=1)  # ₹2,000.00
    max_item_quantity: int = Field(default=50, ge=1, le=100)
    strict_allergen_verification: bool = False
    allow_simulated_tracking: bool = False
    tracking_simulator_api_key: SecretStr | None = None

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
    ai_api_key: SecretStr | None = None
    ai_input_cost_per_1m_tokens_usd: float | None = Field(default=None, ge=0)
    ai_output_cost_per_1m_tokens_usd: float | None = Field(default=None, ge=0)

    # Genie AI conversational orchestrator limits
    genie_enabled: bool = True
    genie_thinking_level: Literal["minimal", "low", "medium", "high", "xhigh"] | None = "low"
    genie_request_timeout_seconds: float = Field(default=30.0, ge=1.0, le=120.0)
    genie_turn_timeout_seconds: float = Field(default=90.0, ge=5.0, le=180.0)
    genie_max_tool_rounds: int = Field(default=6, ge=1, le=10)
    genie_max_tool_calls_per_turn: int = Field(default=12, ge=1, le=25)
    genie_max_output_tokens: int = Field(default=1024, ge=64, le=4096)
    genie_max_message_chars: int = Field(default=2000, ge=50, le=8000)

    # Logging
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    log_format: Literal["json", "text"] = "json"

    def __init__(self, **values: object) -> None:
        try:
            super().__init__(**values)
        except ValidationError as exc:
            raise self._safe_validation_error(exc) from None

    @classmethod
    def _safe_validation_error(cls, exc: ValidationError) -> ValidationError:
        safe_errors = [_redact_validation_error(error) for error in exc.errors()]
        return ValidationError.from_exception_data(cls.__name__, safe_errors)

    @classmethod
    def model_validate(cls, obj: Any, **kwargs: Any) -> Self:
        try:
            return super().model_validate(obj, **kwargs)
        except ValidationError as exc:
            raise cls._safe_validation_error(exc) from None

    @classmethod
    def model_validate_json(cls, json_data: str | bytes | bytearray, **kwargs: Any) -> Self:
        try:
            return super().model_validate_json(json_data, **kwargs)
        except ValidationError as exc:
            raise cls._safe_validation_error(exc) from None

    @classmethod
    def model_validate_strings(cls, obj: Any, **kwargs: Any) -> Self:
        try:
            return super().model_validate_strings(obj, **kwargs)
        except ValidationError as exc:
            raise cls._safe_validation_error(exc) from None

    @field_validator(
        "database_url",
        "jwt_secret",
        "eval_token_api_key",
        "tracking_simulator_api_key",
        "ai_provider",
        "ai_model",
        "ai_api_key",
        "genie_thinking_level",
        "supabase_url",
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
    def _enforce_deployed_safety(self) -> "Settings":
        if self.supabase_customer_auth_enabled:
            self._supabase_project_base_url()
        if self.environment in _DEPLOYED_ENVIRONMENTS:
            self.validate_deployed_config()
        return self

    def _supabase_project_base_url(self) -> str:
        """Validate the trusted project URL and return its origin without a trailing slash."""
        if not self.supabase_url:
            raise ValueError("SUPABASE_URL is required when Supabase customer authentication is enabled.")

        raw_url = self.supabase_url
        try:
            parsed = urlparse(raw_url)
            hostname = parsed.hostname
            parsed.port
        except ValueError:
            raise ValueError("SUPABASE_URL must be a valid project URL.") from None

        if (
            raw_url != raw_url.strip()
            or any(character.isspace() for character in raw_url)
            or parsed.scheme.lower() not in {"http", "https"}
            or not parsed.netloc
            or not hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.path not in {"", "/"}
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("SUPABASE_URL must be a valid project origin without credentials or URL components.")

        if self.environment in _DEPLOYED_ENVIRONMENTS:
            if parsed.scheme.lower() != "https":
                raise ValueError("SUPABASE_URL must use HTTPS in staging and production.")
            if _host_is_disallowed(hostname):
                raise ValueError("SUPABASE_URL must not use a local or test hostname in staging and production.")

        return f"{parsed.scheme.lower()}://{parsed.netloc}"

    @property
    def supabase_auth_issuer(self) -> str:
        """Return the issuer derived from the configured Supabase project URL."""
        return f"{self._supabase_project_base_url()}/auth/v1"

    @property
    def supabase_jwks_url(self) -> str:
        """Return the trusted project's JWKS URL; never derive it from token claims."""
        return f"{self.supabase_auth_issuer}/.well-known/jwks.json"

    def validate_deployed_config(self) -> None:
        """Fail fast with safe, secret-free error messages for staging and production configs."""
        env = self.environment
        errors: list[str] = []

        database_url = _secret_value(self.database_url)
        jwt_secret = _secret_value(self.jwt_secret)
        eval_token_api_key = _secret_value(self.eval_token_api_key)
        tracking_simulator_api_key = _secret_value(self.tracking_simulator_api_key)

        if not database_url:
            errors.append(f"DATABASE_URL is required in {env}.")
        else:
            try:
                parsed_database_url = urlparse(database_url)
                database_url_valid = (
                    parsed_database_url.scheme in {"postgresql", "postgresql+psycopg"}
                    and bool(parsed_database_url.hostname)
                    and bool(parsed_database_url.path.strip("/"))
                )
                parsed_database_url.port
                if database_url_valid:
                    _normalize_mcp_host_entry(parsed_database_url.hostname or "")
            except ValueError:
                database_url_valid = False
            if not database_url_valid:
                errors.append(f"DATABASE_URL must be a valid PostgreSQL URL in {env}.")

        if not jwt_secret:
            errors.append(f"JWT_SECRET is required in {env}.")
        elif len(jwt_secret) < 32:
            errors.append(f"JWT_SECRET must be at least 32 characters long in {env}.")
        elif _looks_like_placeholder(jwt_secret):
            errors.append(f"JWT_SECRET must not use a placeholder value in {env}.")

        if self.eval_token_enabled:
            if not eval_token_api_key:
                errors.append(
                    f"EVAL_TOKEN_API_KEY is required in {env} when EVAL_TOKEN_ENABLED=true "
                    "(or set EVAL_TOKEN_ENABLED=false)."
                )
            elif len(eval_token_api_key) < 16 or _looks_like_placeholder(eval_token_api_key):
                errors.append(f"EVAL_TOKEN_API_KEY must be at least 16 non-placeholder characters in {env}.")

        if env == "staging" and self.allow_simulated_tracking:
            if not tracking_simulator_api_key:
                errors.append("TRACKING_SIMULATOR_API_KEY is required when simulated tracking is enabled in staging.")
            elif len(tracking_simulator_api_key) < 32 or _looks_like_placeholder(tracking_simulator_api_key):
                errors.append("TRACKING_SIMULATOR_API_KEY must be at least 32 non-placeholder characters in staging.")

        if self.mcp_enabled:
            for field_name, url_val in (
                ("MCP_ISSUER_URL", self.mcp_issuer_url),
                ("MCP_RESOURCE_SERVER_URL", self.mcp_resource_server_url),
            ):
                parsed = urlparse(url_val or "")
                if parsed.scheme != "https" or not parsed.hostname:
                    errors.append(f"{field_name} must be a valid https:// URL in {env}.")
                elif _host_is_disallowed(parsed.hostname):
                    errors.append(f"{field_name} must not use a local/test hostname in {env}.")

            hosts = self.mcp_allowed_hosts_list
            if not hosts:
                errors.append(f"MCP_ALLOWED_HOSTS must contain at least one {env} hostname.")
            else:
                for raw_host in hosts:
                    try:
                        normalized_host = _normalize_mcp_host_entry(raw_host)
                        disallowed = _host_is_disallowed(normalized_host)
                    except ValueError as exc:
                        errors.append(
                            f"MCP_ALLOWED_HOSTS contains disallowed {env} host entry: {exc}."
                        )
                        continue
                    if disallowed:
                        errors.append(
                            f"MCP_ALLOWED_HOSTS contains disallowed {env} host entry: '{normalized_host}'."
                        )

        if errors:
            raise ValueError(f"Invalid {env} configuration: " + " ".join(errors))

    def validate_production_config(self) -> None:
        """Backwards-compatible alias enforcing deployed config validation."""
        self.validate_deployed_config()

    @property
    def simulated_tracking_enabled(self) -> bool:
        """The simulator is available only in explicitly configured staging."""
        return self.environment == "staging" and self.allow_simulated_tracking

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def mcp_allowed_hosts_list(self) -> list[str]:
        hosts: list[str] = []
        for host in self.mcp_allowed_hosts.split(","):
            normalized = host.strip()
            if not normalized:
                continue
            try:
                normalized = _normalize_mcp_host_entry(normalized)
            except ValueError:
                pass
            hosts.append(normalized)
        return hosts

    @property
    def resolved_ai_model(self) -> str:
        """Return the configured AI model or the approved default Gemini model."""
        if self.ai_model and self.ai_model.strip():
            return self.ai_model.strip()
        return "gemini-3.5-flash-lite"

    @property
    def resolved_ai_provider(self) -> str:
        """Return the normalized AI provider name (defaults to 'gemini')."""
        if self.ai_provider and self.ai_provider.strip():
            return self.ai_provider.strip().lower()
        return "gemini"

    def require_database_url(self) -> str:
        database_url = _secret_value(self.database_url)
        if not database_url:
            raise RuntimeError("DATABASE_URL is missing from environment configuration.")
        return database_url

    def require_jwt_secret(self) -> str:
        jwt_secret = _secret_value(self.jwt_secret)
        if not jwt_secret or len(jwt_secret) < 32:
            raise RuntimeError(
                "JWT_SECRET must be set in environment configuration and be at least 32 characters long."
            )
        return jwt_secret


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance. Call get_settings.cache_clear() in tests when overriding env."""
    return Settings()
