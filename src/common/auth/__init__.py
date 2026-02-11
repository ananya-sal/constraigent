"""Auth/RBAC module — V0 token-based, V1 JWT with Azure AD.

Provides FastAPI dependencies for authentication and role-based access control.
Dev bypass requires explicit ALLOW_DEV_AUTH_BYPASS=true env var.
"""

from __future__ import annotations

import logging
import os
import uuid
from dataclasses import dataclass, field
from enum import StrEnum, unique

from fastapi import Depends, HTTPException, Request

logger = logging.getLogger("const_agent.auth")


@unique
class Role(StrEnum):
    HR_ADMIN = "hr_admin"
    HR_VIEWER = "hr_viewer"


@dataclass
class AuthUser:
    """Authenticated user with role claims."""

    person_id: uuid.UUID
    email: str
    roles: set[Role] = field(default_factory=set)


# V0: simple token → user mapping from env var
# Format: DASHBOARD_API_TOKENS="token1:email1:role1,role2;token2:email2:role1"
def _load_token_map() -> dict[str, AuthUser]:
    """Parse DASHBOARD_API_TOKENS env var into a token → AuthUser map."""
    raw = os.environ.get("DASHBOARD_API_TOKENS", "")
    if not raw:
        return {}

    token_map: dict[str, AuthUser] = {}
    for entry in raw.split(";"):
        entry = entry.strip()
        if not entry:
            continue
        parts = entry.split(":")
        if len(parts) < 2:
            logger.warning("Malformed token entry (expected token:email[:roles]): %s", entry)
            continue
        token = parts[0].strip()
        email = parts[1].strip()
        roles_str = parts[2].strip() if len(parts) > 2 else "hr_viewer"
        roles = set()
        for r in roles_str.split(","):
            r = r.strip()
            try:
                roles.add(Role(r))
            except ValueError:
                logger.warning("Unknown role '%s' in token entry for %s", r, email)
        token_map[token] = AuthUser(
            person_id=uuid.uuid5(uuid.NAMESPACE_DNS, email),
            email=email,
            roles=roles,
        )
    return token_map


_token_map: dict[str, AuthUser] | None = None


def _get_token_map() -> dict[str, AuthUser]:
    """Lazy-load token map (cached after first call)."""
    global _token_map
    if _token_map is None:
        _token_map = _load_token_map()
    return _token_map


def reset_token_cache() -> None:
    """Reset the cached token map. For testing."""
    global _token_map
    _token_map = None


async def get_current_user(request: Request) -> AuthUser:
    """FastAPI dependency: extract and validate Bearer token.

    If DASHBOARD_API_TOKENS is not configured, allows all requests
    with a default dev user (for local development only).
    """
    token_map = _get_token_map()

    # If no tokens configured, check for explicit dev bypass
    if not token_map:
        if os.environ.get("ALLOW_DEV_AUTH_BYPASS", "").lower() == "true":
            return AuthUser(
                person_id=uuid.UUID("00000000-0000-0000-0000-000000000000"),
                email="dev@localhost",
                roles={Role.HR_ADMIN, Role.HR_VIEWER},
            )
        raise HTTPException(
            status_code=401,
            detail="No auth tokens configured. Set DASHBOARD_API_TOKENS or ALLOW_DEV_AUTH_BYPASS=true",
        )

    # Extract Bearer token
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing or invalid Authorization header")

    token = auth_header[7:].strip()
    user = token_map.get(token)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid token")

    return user


def require_role(*required_roles: Role):
    """FastAPI dependency factory: checks current user has at least one required role."""

    async def check_role(user: AuthUser = Depends(get_current_user)) -> AuthUser:
        if not user.roles.intersection(required_roles):
            raise HTTPException(
                status_code=403,
                detail=f"Insufficient permissions. Required roles: {[r.value for r in required_roles]}",
            )
        return user

    return Depends(check_role)


def validate_auth_config() -> None:
    """Validate auth configuration at startup.

    In production (APP_ENV=production):
    - DASHBOARD_API_TOKENS must be configured
    - ALLOW_DEV_AUTH_BYPASS=true triggers a warning
    """
    app_env = os.environ.get("APP_ENV", "development")
    has_tokens = bool(os.environ.get("DASHBOARD_API_TOKENS", "").strip())
    bypass_enabled = os.environ.get("ALLOW_DEV_AUTH_BYPASS", "").lower() == "true"

    if app_env == "production":
        if not has_tokens:
            raise RuntimeError(
                "DASHBOARD_API_TOKENS must be configured in production. "
                "Set APP_ENV=development for local dev."
            )
        if bypass_enabled:
            logger.warning(
                "ALLOW_DEV_AUTH_BYPASS=true in production — this should be removed"
            )
    elif not has_tokens and not bypass_enabled:
        logger.info(
            "No DASHBOARD_API_TOKENS configured and ALLOW_DEV_AUTH_BYPASS not set. "
            "Auth will reject all requests. Set ALLOW_DEV_AUTH_BYPASS=true for dev mode."
        )
