"""Tests for auth/RBAC module — token parsing, dev mode, role checking."""

from __future__ import annotations

import uuid
from unittest.mock import MagicMock

import pytest

from src.common.auth import (
    AuthUser,
    Role,
    _load_token_map,
    get_current_user,
    require_role,
    reset_token_cache,
    validate_auth_config,
)


# ---------------------------------------------------------------------------
# Token parsing
# ---------------------------------------------------------------------------


class TestLoadTokenMap:
    """_load_token_map parsing of DASHBOARD_API_TOKENS env var."""

    def test_empty_returns_empty(self, monkeypatch):
        monkeypatch.setenv("DASHBOARD_API_TOKENS", "")
        assert _load_token_map() == {}

    def test_unset_returns_empty(self, monkeypatch):
        monkeypatch.delenv("DASHBOARD_API_TOKENS", raising=False)
        assert _load_token_map() == {}

    def test_single_token_with_default_role(self, monkeypatch):
        monkeypatch.setenv("DASHBOARD_API_TOKENS", "tok1:alice@example.com")
        result = _load_token_map()
        assert len(result) == 1
        user = result["tok1"]
        assert user.email == "alice@example.com"
        assert Role.HR_VIEWER in user.roles

    def test_single_token_with_explicit_role(self, monkeypatch):
        monkeypatch.setenv("DASHBOARD_API_TOKENS", "tok1:alice@example.com:hr_admin")
        result = _load_token_map()
        user = result["tok1"]
        assert Role.HR_ADMIN in user.roles

    def test_multiple_roles(self, monkeypatch):
        monkeypatch.setenv("DASHBOARD_API_TOKENS", "tok1:alice@example.com:hr_admin,hr_viewer")
        result = _load_token_map()
        user = result["tok1"]
        assert user.roles == {Role.HR_ADMIN, Role.HR_VIEWER}

    def test_multiple_tokens(self, monkeypatch):
        monkeypatch.setenv(
            "DASHBOARD_API_TOKENS",
            "tok1:alice@example.com:hr_admin;tok2:bob@example.com:hr_viewer",
        )
        result = _load_token_map()
        assert len(result) == 2
        assert result["tok1"].email == "alice@example.com"
        assert result["tok2"].email == "bob@example.com"

    def test_malformed_entry_skipped(self, monkeypatch):
        monkeypatch.setenv("DASHBOARD_API_TOKENS", "just-a-token;tok2:bob@example.com")
        result = _load_token_map()
        assert len(result) == 1
        assert "tok2" in result

    def test_unknown_role_skipped(self, monkeypatch):
        monkeypatch.setenv("DASHBOARD_API_TOKENS", "tok1:alice@example.com:super_admin")
        result = _load_token_map()
        user = result["tok1"]
        # Unknown role is skipped, so roles set is empty
        assert len(user.roles) == 0

    def test_person_id_deterministic(self, monkeypatch):
        """Same email always produces the same person_id (uuid5)."""
        monkeypatch.setenv("DASHBOARD_API_TOKENS", "tok1:alice@example.com")
        result1 = _load_token_map()
        monkeypatch.setenv("DASHBOARD_API_TOKENS", "tok2:alice@example.com")
        result2 = _load_token_map()
        assert result1["tok1"].person_id == result2["tok2"].person_id


# ---------------------------------------------------------------------------
# get_current_user dependency
# ---------------------------------------------------------------------------


class TestGetCurrentUser:
    """get_current_user FastAPI dependency."""

    @pytest.fixture(autouse=True)
    def _reset_cache(self):
        """Reset token cache before each test."""
        reset_token_cache()
        yield
        reset_token_cache()

    @pytest.mark.asyncio
    async def test_dev_mode_no_tokens(self, monkeypatch):
        """No tokens configured → dev mode, all roles granted."""
        monkeypatch.delenv("DASHBOARD_API_TOKENS", raising=False)
        request = MagicMock()
        user = await get_current_user(request)
        assert user.email == "dev@localhost"
        assert Role.HR_ADMIN in user.roles
        assert Role.HR_VIEWER in user.roles

    @pytest.mark.asyncio
    async def test_valid_bearer_token(self, monkeypatch):
        monkeypatch.setenv("DASHBOARD_API_TOKENS", "secret-tok:admin@example.com:hr_admin,hr_viewer")
        request = MagicMock()
        request.headers = {"Authorization": "Bearer secret-tok"}
        user = await get_current_user(request)
        assert user.email == "admin@example.com"
        assert Role.HR_ADMIN in user.roles

    @pytest.mark.asyncio
    async def test_missing_auth_header_401(self, monkeypatch):
        monkeypatch.setenv("DASHBOARD_API_TOKENS", "secret-tok:admin@example.com:hr_admin")
        request = MagicMock()
        request.headers = {}
        from fastapi import HTTPException

        with pytest.raises(HTTPException) as exc_info:
            await get_current_user(request)
        assert exc_info.value.status_code == 401

    @pytest.mark.asyncio
    async def test_invalid_token_401(self, monkeypatch):
        monkeypatch.setenv("DASHBOARD_API_TOKENS", "secret-tok:admin@example.com:hr_admin")
        request = MagicMock()
        request.headers = {"Authorization": "Bearer wrong-token"}
        from fastapi import HTTPException

        with pytest.raises(HTTPException) as exc_info:
            await get_current_user(request)
        assert exc_info.value.status_code == 401

    @pytest.mark.asyncio
    async def test_non_bearer_auth_header_401(self, monkeypatch):
        monkeypatch.setenv("DASHBOARD_API_TOKENS", "secret-tok:admin@example.com:hr_admin")
        request = MagicMock()
        request.headers = {"Authorization": "Basic dXNlcjpwYXNz"}
        from fastapi import HTTPException

        with pytest.raises(HTTPException) as exc_info:
            await get_current_user(request)
        assert exc_info.value.status_code == 401


# ---------------------------------------------------------------------------
# require_role dependency
# ---------------------------------------------------------------------------


class TestRequireRole:
    """require_role dependency factory."""

    def test_returns_depends_object(self):
        dep = require_role(Role.HR_ADMIN)
        # Should be a Depends instance
        from fastapi.params import Depends as DependsType

        assert isinstance(dep, DependsType)


# ---------------------------------------------------------------------------
# Dev bypass hardening (B2)
# ---------------------------------------------------------------------------


class TestDevBypassHardening:
    """ALLOW_DEV_AUTH_BYPASS env var controls dev mode."""

    @pytest.fixture(autouse=True)
    def _reset_cache(self):
        reset_token_cache()
        yield
        reset_token_cache()

    @pytest.mark.asyncio
    async def test_bypass_enabled_returns_dev_user(self, monkeypatch):
        """ALLOW_DEV_AUTH_BYPASS=true + no tokens → dev user."""
        monkeypatch.delenv("DASHBOARD_API_TOKENS", raising=False)
        monkeypatch.setenv("ALLOW_DEV_AUTH_BYPASS", "true")
        request = MagicMock()
        user = await get_current_user(request)
        assert user.email == "dev@localhost"
        assert Role.HR_ADMIN in user.roles

    @pytest.mark.asyncio
    async def test_bypass_not_set_no_tokens_401(self, monkeypatch):
        """No tokens + no bypass → 401."""
        monkeypatch.delenv("DASHBOARD_API_TOKENS", raising=False)
        monkeypatch.setenv("ALLOW_DEV_AUTH_BYPASS", "false")
        request = MagicMock()
        from fastapi import HTTPException

        with pytest.raises(HTTPException) as exc_info:
            await get_current_user(request)
        assert exc_info.value.status_code == 401
        assert "ALLOW_DEV_AUTH_BYPASS" in exc_info.value.detail

    @pytest.mark.asyncio
    async def test_bypass_missing_env_no_tokens_401(self, monkeypatch):
        """No tokens + ALLOW_DEV_AUTH_BYPASS not set at all → 401."""
        monkeypatch.delenv("DASHBOARD_API_TOKENS", raising=False)
        monkeypatch.delenv("ALLOW_DEV_AUTH_BYPASS", raising=False)
        request = MagicMock()
        from fastapi import HTTPException

        with pytest.raises(HTTPException) as exc_info:
            await get_current_user(request)
        assert exc_info.value.status_code == 401

    @pytest.mark.asyncio
    async def test_bypass_ignored_when_tokens_configured(self, monkeypatch):
        """When tokens are configured, bypass setting is irrelevant."""
        monkeypatch.setenv("DASHBOARD_API_TOKENS", "tok:admin@test.com:hr_admin")
        monkeypatch.setenv("ALLOW_DEV_AUTH_BYPASS", "true")
        request = MagicMock()
        request.headers = {"Authorization": "Bearer tok"}
        user = await get_current_user(request)
        assert user.email == "admin@test.com"


# ---------------------------------------------------------------------------
# validate_auth_config (B2)
# ---------------------------------------------------------------------------


class TestValidateAuthConfig:
    """validate_auth_config startup check."""

    def test_production_no_tokens_raises(self, monkeypatch):
        monkeypatch.setenv("APP_ENV", "production")
        monkeypatch.setenv("DASHBOARD_API_TOKENS", "")
        with pytest.raises(RuntimeError, match="DASHBOARD_API_TOKENS must be configured"):
            validate_auth_config()

    def test_production_with_tokens_ok(self, monkeypatch):
        monkeypatch.setenv("APP_ENV", "production")
        monkeypatch.setenv("DASHBOARD_API_TOKENS", "tok:admin@test.com:hr_admin")
        monkeypatch.setenv("ALLOW_DEV_AUTH_BYPASS", "false")
        validate_auth_config()  # Should not raise

    def test_production_bypass_enabled_warns(self, monkeypatch, caplog):
        monkeypatch.setenv("APP_ENV", "production")
        monkeypatch.setenv("DASHBOARD_API_TOKENS", "tok:admin@test.com:hr_admin")
        monkeypatch.setenv("ALLOW_DEV_AUTH_BYPASS", "true")
        import logging
        with caplog.at_level(logging.WARNING, logger="const_agent.auth"):
            validate_auth_config()
        assert "ALLOW_DEV_AUTH_BYPASS" in caplog.text

    def test_development_no_tokens_no_bypass_info(self, monkeypatch, caplog):
        monkeypatch.setenv("APP_ENV", "development")
        monkeypatch.setenv("DASHBOARD_API_TOKENS", "")
        monkeypatch.setenv("ALLOW_DEV_AUTH_BYPASS", "false")
        import logging
        with caplog.at_level(logging.INFO, logger="const_agent.auth"):
            validate_auth_config()
        assert "ALLOW_DEV_AUTH_BYPASS" in caplog.text
