"""Database construction and Alembic upgrades using the same live connection."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url


def open_database(database_url: str) -> Engine:
    """Open a SQLite or PostgreSQL engine and upgrade its schema before use."""
    engine = database_engine(database_url)
    try:
        upgrade_database(engine)
    except Exception:
        engine.dispose()
        raise
    return engine


def database_engine(database_url: str) -> Engine:
    """Build the application or migration engine with the configured driver's pool settings."""
    url = make_url(database_url)
    if url.drivername == "postgresql":
        url = url.set(drivername="postgresql+psycopg")
    backend = url.get_backend_name()
    if backend == "sqlite":
        if url.database not in {None, "", ":memory:"}:
            Path(url.database).parent.mkdir(parents=True, exist_ok=True)
        return create_engine(url, connect_args={"check_same_thread": False}, hide_parameters=True)
    if url.drivername == "postgresql+psycopg":
        return create_engine(
            url,
            pool_size=2,
            max_overflow=1,
            pool_pre_ping=True,
            pool_recycle=240,
            connect_args={"connect_timeout": 15, "prepare_threshold": None},
            hide_parameters=True,
        )
    return create_engine(url, hide_parameters=True)


def upgrade_database(engine: Engine) -> None:
    """Apply migrations transactionally on the supplied engine, including in-memory SQLite."""
    config = Config()
    config.set_main_option("script_location", "optivoyage_api:migrations")
    with engine.begin() as connection:
        if engine.dialect.name == "postgresql":
            connection.execute(text("SELECT pg_advisory_xact_lock(724002)"))
        config.attributes["connection"] = connection
        command.upgrade(config, "head")
