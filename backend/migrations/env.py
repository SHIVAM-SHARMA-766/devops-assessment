"""Alembic's entry point, wired to the application's own settings and models.

Two things are deliberate. The database URL comes from `app.config`, not from
alembic.ini, so a migration cannot be run against a database the application is
not using. And the whole model package is imported for its side effect of
registering every table on `Base.metadata`, which is what autogenerate compares
against — importing only `Base` would produce a migration that drops everything.
"""

from __future__ import annotations

from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from app.config import settings
from app.db import Base
import app.models  # noqa: F401  (registers every table on Base.metadata)

config = context.config
# Only when Alembic is being run on its own. Started by the application, logging
# is already configured to emit JSON with the request id on it, and alembic.ini's
# own handlers would replace that for the rest of the process.
if config.config_file_name is not None and "connection" not in config.attributes:
    fileConfig(config.config_file_name)

config.set_main_option("sqlalchemy.url", settings.database_url.replace("%", "%%"))
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        compare_type=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = context.config.attributes.get("connection", None)
    if connectable is None:
        connectable = engine_from_config(
            config.get_section(config.config_ini_section, {}),
            prefix="sqlalchemy.",
            poolclass=pool.NullPool,
        )
        with connectable.connect() as connection:
            context.configure(connection=connection, target_metadata=target_metadata,
                              compare_type=True)
            with context.begin_transaction():
                context.run_migrations()
    else:
        context.configure(connection=connectable, target_metadata=target_metadata,
                          compare_type=True)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
