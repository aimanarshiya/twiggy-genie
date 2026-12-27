from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.core.config import Settings, get_settings
from app.main import create_app


def _valid_deployed_kwargs(environment: str = "production", **overrides) -> dict:
    base = {
        "environment": environment,
        "database_url": "postgresql+psycopg://app:strongpass@db.example.com:5432/twiggy",
        "jwt_secret": "p" * 48,
        "eval_token_enabled": True,
        "eval_token_api_key": "k" * 32,
        "mcp_enabled": True,
        "mcp_allowed_hosts": "api.twiggy.example.com",
        "mcp_issuer_url": "https://api.twiggy.example.com",
        "mcp_resource_server_url": "https://api.twiggy.example.com/mcp",
    }
    base.update(overrides)
    return base


def _valid_prod_kwargs(**overrides) -> dict:
    return _valid_deployed_kwargs("production", **overrides)


def _valid_staging_kwargs(**overrides) -> dict:
    return _valid_deployed_kwargs(
        "staging",
        mcp_allowed_hosts="staging-api.twiggy.example.com",
        mcp_issuer_url="https://staging-api.twiggy.example.com",
        mcp_resource_server_url="https://staging-api.twiggy.example.com/mcp",
        **overrides,
    )


def test_default_settings_do_not_include_testserver(monkeypatch):
    # Remove test env overrides so we assert the true class defaults
    monkeypatch.delenv("MCP_ALLOWED_HOSTS", raising=False)
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    cfg = Settings(_env_file=None)
    assert "testserver" not in cfg.mcp_allowed_hosts_list
    assert cfg.environment == "development"


def test_development_environment_allows_local_defaults(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("JWT_SECRET", raising=False)
    monkeypatch.delenv("EVAL_TOKEN_API_KEY", raising=False)
    monkeypatch.delenv("MCP_ALLOWED_HOSTS", raising=False)
    monkeypatch.delenv("MCP_ISSUER_URL", raising=False)
    monkeypatch.delenv("MCP_RESOURCE_SERVER_URL", raising=False)
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    cfg = Settings(_env_file=None)
    assert cfg.environment == "development"
    assert cfg.mcp_issuer_url == "http://localhost:8000"
    assert cfg.eval_token_api_key is None


def test_test_environment_settings_allow_local_and_testserver():
    cfg = Settings(
        _env_file=None,
        environment="test",
        database_url="sqlite:///:memory:",
        jwt_secret="t" * 32,
        mcp_allowed_hosts="localhost,127.0.0.1,testserver",
    )
    assert "testserver" in cfg.mcp_allowed_hosts_list


@pytest.mark.parametrize("environment", ["development", "test"])
def test_local_environments_continue_to_accept_sqlite(environment):
    cfg = Settings(
        _env_file=None,
        environment=environment,
        database_url="sqlite:///:memory:",
    )
    assert cfg.require_database_url() == "sqlite:///:memory:"


def test_valid_production_config_passes():
    cfg = Settings(_env_file=None, **_valid_prod_kwargs())
    assert cfg.environment == "production"
    cfg.validate_production_config()


def test_valid_staging_config_passes():
    cfg = Settings(_env_file=None, **_valid_staging_kwargs())
    assert cfg.environment == "staging"
    cfg.validate_deployed_config()


def test_staging_simulator_requires_dedicated_key_when_enabled():
    with pytest.raises(ValidationError, match="TRACKING_SIMULATOR_API_KEY"):
        Settings(_env_file=None, **_valid_staging_kwargs(allow_simulated_tracking=True))
    cfg = Settings(
        _env_file=None,
        **_valid_staging_kwargs(
            allow_simulated_tracking=True,
            tracking_simulator_api_key="stage-only-" + "s" * 40,
        ),
    )
    assert cfg.simulated_tracking_enabled is True


def test_production_simulator_is_always_disabled_even_with_flag_and_key():
    cfg = Settings(
        _env_file=None,
        **_valid_prod_kwargs(
            allow_simulated_tracking=True,
            tracking_simulator_api_key="prod-mistake-" + "p" * 40,
        ),
    )
    assert cfg.allow_simulated_tracking is True
    assert cfg.simulated_tracking_enabled is False


def test_production_config_accepts_eval_token_disabled_without_api_key():
    cfg = Settings(_env_file=None, **_valid_prod_kwargs(eval_token_enabled=False, eval_token_api_key=None))
    assert cfg.eval_token_enabled is False


def test_staging_config_accepts_eval_token_disabled_without_api_key():
    cfg = Settings(_env_file=None, **_valid_staging_kwargs(eval_token_enabled=False, eval_token_api_key=None))
    assert cfg.eval_token_enabled is False


@pytest.mark.parametrize("environment", ["production", "staging"])
@pytest.mark.parametrize(
    "overrides,expected_fragment",
    [
        ({"database_url": None}, "DATABASE_URL"),
        ({"database_url": "sqlite:///:memory:"}, "PostgreSQL"),
        ({"database_url": "mysql://user:pass@db.example.com/twiggy"}, "PostgreSQL"),
        ({"database_url": "postgresql+asyncpg://user:pass@db.example.com/twiggy"}, "PostgreSQL"),
        ({"database_url": "postgresql://"}, "PostgreSQL"),
        ({"database_url": "postgresql://bad host/twiggy"}, "PostgreSQL"),
        ({"database_url": "postgresql://user:pass@db.example.com:invalid/twiggy"}, "PostgreSQL"),
        ({"jwt_secret": None}, "JWT_SECRET"),
        ({"jwt_secret": "short"}, "32 characters"),
        ({"jwt_secret": "REPLACE_WITH_AT_LEAST_32_RANDOM_CHARACTERS"}, "placeholder"),
        ({"eval_token_enabled": True, "eval_token_api_key": None}, "EVAL_TOKEN_API_KEY"),
        ({"eval_token_enabled": True, "eval_token_api_key": "short"}, "EVAL_TOKEN_API_KEY"),
        ({"eval_token_enabled": True, "eval_token_api_key": "REPLACE_WITH_KEY_123456"}, "placeholder"),
        ({"mcp_issuer_url": "http://api.twiggy.example.com"}, "https://"),
        ({"mcp_resource_server_url": "http://api.twiggy.example.com/mcp"}, "https://"),
        ({"mcp_issuer_url": "https://localhost"}, "local/test hostname"),
        ({"mcp_allowed_hosts": "api.twiggy.example.com,testserver"}, "testserver"),
        ({"mcp_allowed_hosts": "localhost"}, "localhost"),
        ({"mcp_allowed_hosts": " localhost. "}, "localhost"),
        ({"mcp_allowed_hosts": "localhost:8080"}, "localhost"),
        ({"mcp_allowed_hosts": "testserver."}, "testserver"),
        ({"mcp_allowed_hosts": "127.0.0.1"}, "127.0.0.1"),
        ({"mcp_allowed_hosts": "127.0.0.2"}, "127.0.0.2"),
        ({"mcp_allowed_hosts": "0.0.0.0"}, "0.0.0.0"),
        ({"mcp_allowed_hosts": "::1"}, "::1"),
        ({"mcp_allowed_hosts": "[::1]:8080"}, "::1"),
        ({"mcp_allowed_hosts": "127.0.0.0/8"}, "network"),
        ({"mcp_allowed_hosts": "127.0.0.1/32"}, "network"),
        ({"mcp_allowed_hosts": "::1/128"}, "network"),
        ({"mcp_allowed_hosts": "0.0.0.0/0"}, "network"),
        ({"mcp_allowed_hosts": "*.twiggy.example.com"}, "wildcard"),
        ({"mcp_allowed_hosts": "api.*.example.com"}, "wildcard"),
        ({"mcp_allowed_hosts": "*"}, "wildcard"),
        ({"mcp_allowed_hosts": ""}, "at least one"),
    ],
)
def test_deployed_config_rejects_unsafe_values(environment, overrides, expected_fragment):
    with pytest.raises(ValidationError) as exc_info:
        Settings(_env_file=None, **_valid_deployed_kwargs(environment, **overrides))
    message = str(exc_info.value)
    assert expected_fragment in message
    # Never leak actual secrets in error messages
    assert "strongpass" not in message


@pytest.mark.parametrize(
    "database_url",
    [
        "postgresql://app:pass@db.example.com:5432/twiggy",
        "postgresql+psycopg://app:pass@db.example.com:5432/twiggy",
    ],
)
def test_deployed_config_accepts_supported_postgresql_schemes(database_url):
    cfg = Settings(_env_file=None, **_valid_prod_kwargs(database_url=database_url))
    assert cfg.require_database_url() == database_url


def test_mcp_allowed_hosts_normalizes_case_whitespace_trailing_dot_and_ipv6_port():
    cfg = Settings(
        _env_file=None,
        **_valid_prod_kwargs(
            mcp_allowed_hosts=" API.Twiggy.Example.COM. , [2001:DB8::5]:443 ",
        ),
    )
    assert cfg.mcp_allowed_hosts_list == ["api.twiggy.example.com", "[2001:db8::5]:443"]


def test_mcp_allowed_hosts_preserves_non_loopback_network_entries():
    cfg = Settings(_env_file=None, **_valid_prod_kwargs(mcp_allowed_hosts="10.1.2.3/16"))
    assert cfg.mcp_allowed_hosts_list == ["10.1.0.0/16"]


def test_secret_validation_errors_redact_string_repr_and_structured_inputs():
    secret_values = (
        "db-password-not-real",
        "jwt-secret-not-real",
        "evaluation-key-not-real",
        "ai-provider-key-not-real",
    )
    with pytest.raises(ValidationError) as exc_info:
        Settings(
            _env_file=None,
            **_valid_prod_kwargs(
                database_url=f"mysql://user:{secret_values[0]}@db.example.com/twiggy",
                jwt_secret=secret_values[1],
                eval_token_api_key=secret_values[2],
                ai_api_key=secret_values[3],
            ),
        )

    error = exc_info.value
    surfaced = "\n".join((str(error), repr(error), repr(error.errors())))
    for secret in secret_values:
        assert secret not in surfaced
    assert "DATABASE_URL" in surfaced
    assert "JWT_SECRET" in surfaced


def test_alternate_pydantic_validation_paths_redact_secret_inputs():
    secret = "validation-input-secret-not-real"
    invalid_calls = (
        lambda: Settings.model_validate({"jwt_secret": {"nested": secret}}),
        lambda: Settings.model_validate_json(f'{{"jwt_secret": "{secret}"'),
    )
    for validate in invalid_calls:
        with pytest.raises(ValidationError) as exc_info:
            validate()
        surfaced = "\n".join(
            (str(exc_info.value), repr(exc_info.value), repr(exc_info.value.errors()))
        )
        assert secret not in surfaced


def test_staging_startup_fails_fast_without_jwt_secret(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "staging")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://app:supersecret@db.example.com:5432/staging")
    monkeypatch.delenv("JWT_SECRET", raising=False)
    monkeypatch.setenv("EVAL_TOKEN_ENABLED", "true")
    monkeypatch.setenv("EVAL_TOKEN_API_KEY", "s" * 32)
    monkeypatch.setenv("MCP_ENABLED", "true")
    monkeypatch.setenv("MCP_ALLOWED_HOSTS", "staging-api.twiggy.example.com")
    monkeypatch.setenv("MCP_ISSUER_URL", "https://staging-api.twiggy.example.com")
    monkeypatch.setenv("MCP_RESOURCE_SERVER_URL", "https://staging-api.twiggy.example.com/mcp")
    get_settings.cache_clear()
    try:
        with pytest.raises(ValidationError) as exc_info:
            create_app()
        assert "JWT_SECRET" in str(exc_info.value)
        assert "supersecret" not in str(exc_info.value)
    finally:
        get_settings.cache_clear()
