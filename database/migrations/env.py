"""Alembic environment for AgentOS migrations."""

from typing import Any

from alembic import context
from alembic.util import CommandError
from sqlalchemy import create_engine

from agentos.core.errors import ConfigurationError
from agentos.core.settings import load_settings
from agentos.infrastructure.storage.postgres.models import Base

config = context.config
target_metadata = Base.metadata


def _database_url() -> Any:
    url = config.attributes.get("database_url")
    if url:
        return url
    try:
        return load_settings().database_url()
    except ConfigurationError as exc:
        # `FAILED: <message>` and a non-zero exit, with no traceback.
        raise CommandError(str(exc)) from None


def run_migrations_offline() -> None:
    url = _database_url()
    context.configure(
        url=url, target_metadata=target_metadata, literal_binds=True, compare_type=True
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    url = _database_url()
    connectable = create_engine(url)
    try:
        with connectable.connect() as connection:
            context.configure(
                connection=connection, target_metadata=target_metadata, compare_type=True
            )
            with context.begin_transaction():
                context.run_migrations()
    finally:
        connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
