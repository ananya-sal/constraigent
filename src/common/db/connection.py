"""Async database engine and session factories for the constraint-agent system.

Configuration is loaded from environment variables:

* ``DATABASE_URL``            -- asyncpg connection string for the **public** schema
                                 (e.g. ``postgresql+asyncpg://user:pass@host:5432/constdb``)
* ``RESTRICTED_DATABASE_URL`` -- asyncpg connection string for the **restricted** schema.
                                 Falls back to ``DATABASE_URL`` if not set (same DB,
                                 different PG schema controlled by search_path / grants).
* ``DB_ECHO``                 -- set to ``"true"`` to enable SQL echo logging (default off).
* ``DB_POOL_SIZE``            -- connection pool size (default 5).
* ``DB_MAX_OVERFLOW``         -- max overflow connections beyond pool size (default 10).

Usage::

    from src.common.db.connection import get_session, get_restricted_session

    async with get_session() as session:
        result = await session.execute(select(MeetingModel))

    async with get_restricted_session() as session:
        result = await session.execute(select(PersonIdentityModel))
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from typing import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)


# ---------------------------------------------------------------------------
# Settings helpers
# ---------------------------------------------------------------------------

def _get_env(key: str, default: str | None = None) -> str:
    """Read an environment variable, raising if missing and no default."""
    value = os.environ.get(key, default)
    if value is None:
        raise RuntimeError(
            f"Required environment variable {key!r} is not set. "
            f"Provide a PostgreSQL asyncpg connection string "
            f"(e.g. postgresql+asyncpg://user:pass@host:5432/dbname)."
        )
    return value


def _is_truthy(value: str | None) -> bool:
    return (value or "").strip().lower() in {"1", "true", "yes"}


# ---------------------------------------------------------------------------
# Engine factory
# ---------------------------------------------------------------------------

def create_engine(
    url: str,
    *,
    echo: bool = False,
    pool_size: int = 5,
    max_overflow: int = 10,
) -> AsyncEngine:
    """Create an async SQLAlchemy engine backed by asyncpg.

    Parameters
    ----------
    url:
        A ``postgresql+asyncpg://...`` connection string.
    echo:
        Mirror all SQL to the logger (useful for development).
    pool_size:
        Number of persistent connections maintained in the pool.
    max_overflow:
        Maximum temporary connections above *pool_size*.
    """
    return create_async_engine(
        url,
        echo=echo,
        pool_size=pool_size,
        max_overflow=max_overflow,
        pool_pre_ping=True,
        future=True,
    )


# ---------------------------------------------------------------------------
# Lazy engine singletons
# ---------------------------------------------------------------------------
# Engines are created on first access so that import-time side effects are
# avoided and tests can monkeypatch env vars before anything connects.

_public_engine: AsyncEngine | None = None
_restricted_engine: AsyncEngine | None = None

_public_session_factory: async_sessionmaker[AsyncSession] | None = None
_restricted_session_factory: async_sessionmaker[AsyncSession] | None = None


def _echo() -> bool:
    return _is_truthy(os.environ.get("DB_ECHO"))


def _pool_size() -> int:
    return int(os.environ.get("DB_POOL_SIZE", "5"))


def _max_overflow() -> int:
    return int(os.environ.get("DB_MAX_OVERFLOW", "10"))


def get_public_engine() -> AsyncEngine:
    """Return (or lazily create) the async engine for the public schema."""
    global _public_engine
    if _public_engine is None:
        _public_engine = create_engine(
            _get_env("DATABASE_URL"),
            echo=_echo(),
            pool_size=_pool_size(),
            max_overflow=_max_overflow(),
        )
    return _public_engine


def get_restricted_engine() -> AsyncEngine:
    """Return (or lazily create) the async engine for the restricted schema.

    Falls back to ``DATABASE_URL`` when ``RESTRICTED_DATABASE_URL`` is not set,
    which is typical for single-database deployments where schema separation is
    handled via PostgreSQL ``search_path`` and role grants.
    """
    global _restricted_engine
    if _restricted_engine is None:
        url = _get_env(
            "RESTRICTED_DATABASE_URL",
            default=os.environ.get("DATABASE_URL"),
        )
        _restricted_engine = create_engine(
            url,
            echo=_echo(),
            pool_size=_pool_size(),
            max_overflow=_max_overflow(),
        )
    return _restricted_engine


# ---------------------------------------------------------------------------
# Session factories
# ---------------------------------------------------------------------------

def _public_sessionmaker() -> async_sessionmaker[AsyncSession]:
    global _public_session_factory
    if _public_session_factory is None:
        _public_session_factory = async_sessionmaker(
            bind=get_public_engine(),
            class_=AsyncSession,
            expire_on_commit=False,
        )
    return _public_session_factory


def _restricted_sessionmaker() -> async_sessionmaker[AsyncSession]:
    global _restricted_session_factory
    if _restricted_session_factory is None:
        _restricted_session_factory = async_sessionmaker(
            bind=get_restricted_engine(),
            class_=AsyncSession,
            expire_on_commit=False,
        )
    return _restricted_session_factory


# ---------------------------------------------------------------------------
# Public context-manager helpers
# ---------------------------------------------------------------------------

@asynccontextmanager
async def get_session() -> AsyncGenerator[AsyncSession, None]:
    """Yield an ``AsyncSession`` bound to the **public** engine.

    The session is automatically committed on clean exit and rolled back on
    exception. Always use this as an async context manager::

        async with get_session() as session:
            ...
    """
    async with _public_sessionmaker()() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


@asynccontextmanager
async def get_restricted_session() -> AsyncGenerator[AsyncSession, None]:
    """Yield an ``AsyncSession`` bound to the **restricted** engine.

    Same commit/rollback semantics as :func:`get_session`.
    """
    async with _restricted_sessionmaker()() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


# ---------------------------------------------------------------------------
# Teardown (for graceful shutdown or test cleanup)
# ---------------------------------------------------------------------------

async def dispose_engines() -> None:
    """Dispose both engine connection pools.

    Call this during application shutdown or at the end of a test suite to
    release all pooled database connections cleanly.
    """
    global _public_engine, _restricted_engine
    global _public_session_factory, _restricted_session_factory

    if _public_engine is not None:
        await _public_engine.dispose()
        _public_engine = None
        _public_session_factory = None

    if _restricted_engine is not None:
        await _restricted_engine.dispose()
        _restricted_engine = None
        _restricted_session_factory = None
