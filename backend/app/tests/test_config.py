from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.core.config import Settings


def _valid_prod_kwargs(**overrides) -> dict:
    base = {
        "environment": "production",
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


def test_default_settings_do_not_include_testserver(monkeypatch):
    # Remove test env overrides so we assert the true class defaults
    monkeypatch.delenv("MCP_ALLOWED_HOSTS", raising=False)
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    cfg = Settings(_env_file=None)
    assert "testserver" not in cfg.mcp_allowed_hosts_list
    assert cfg.environment == "development"


def test_test_environment_settings_allow_local_and_testserver():
    cfg = Settings(
        _env_file=None,
        environment="test",
        database_url="sqlite:///:memory:",
        jwt_secret="t" * 32,
        mcp_allowed_hosts="localhost,127.0.0.1,testserver",
    )
    assert "testserver" in cfg.mcp_allowed_hosts_list


def test_valid_production_config_passes():
    cfg = Settings(_env_file=None, **_valid_prod_kwargs())
    assert cfg.environment == "production"
    cfg.validate_production_config()


def test_production_config_accepts_eval_token_disabled_without_api_key():
    cfg = Settings(_env_file=None, **_valid_prod_kwargs(eval_token_enabled=False, eval_token_api_key=None))
    assert cfg.eval_token_enabled is False


@pytest.mark.parametrize(
    "overrides,expected_fragment",
    [
        ({"database_url": None}, "DATABASE_URL"),
        ({"database_url": "sqlite:///:memory:"}, "PostgreSQL"),
        ({"jwt_secret": None}, "JWT_SECRET"),
        ({"jwt_secret": "short"}, "32 characters"),
        ({"jwt_secret": "REPLACE_WITH_AT_LEAST_32_RANDOM_CHARACTERS"}, "placeholder"),
        ({"eval_token_enabled": True, "eval_token_api_key": None}, "EVAL_TOKEN_API_KEY"),
        ({"eval_token_enabled": True, "eval_token_api_key": "short"}, "EVAL_TOKEN_API_KEY"),
        ({"mcp_issuer_url": "http://api.twiggy.example.com"}, "https://"),
        ({"mcp_resource_server_url": "http://api.twiggy.example.com/mcp"}, "https://"),
        ({"mcp_issuer_url": "https://localhost"}, "local/test hostname"),
        ({"mcp_allowed_hosts": "api.twiggy.example.com,testserver"}, "testserver"),
        ({"mcp_allowed_hosts": "localhost"}, "localhost"),
        ({"mcp_allowed_hosts": "*"}, "*"),
        ({"mcp_allowed_hosts": ""}, "at least one production hostname"),
    ],
)
def test_production_config_rejects_unsafe_values(overrides, expected_fragment):
    with pytest.raises(ValidationError) as exc_info:
        Settings(_env_file=None, **_valid_prod_kwargs(**overrides))
    assert expected_fragment in str(exc_info.value)
    # Never leak actual secrets in error messages
    assert "strongpass" not in str(exc_info.value)
