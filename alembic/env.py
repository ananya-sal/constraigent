"""Alembic environment configuration.

Supports both the public and restricted schemas via multi-metadata targeting.
Run migrations with: alembic upgrade head
"""

from __future__ import annotations

import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool

from src.common.db.models import Base, RestrictedBase

# Alembic Config object
config = context.config

# Set up Python logging from alembic.ini
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Target metadata — combine both bases
target_metadata = [Base.metadata, RestrictedBase.metadata]


def get_url() -> str:
    """Get database URL from environment, falling back to alembic.ini."""
    url = os.environ.get("DATABASE_URL", "")
    if url:
        # Convert async URL to sync for Alembic
        return url.replace("+asyncpg", "+psycopg2").replace("+aiopg", "+psycopg2")
    return config.get_main_option("sqlalchemy.url", "")


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode — generates SQL script."""
    url = get_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,  # type: ignore[arg-type]
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        include_schemas=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode — connects to the database."""
    connectable = create_engine(
        get_url(),
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,  # type: ignore[arg-type]
            include_schemas=True,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
