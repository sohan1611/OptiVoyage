"""Database construction and Alembic upgrades using the same live connection."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine
from sqlalchemy.engine import make_url


def open_database(database_url: str) -> Engine:
    """Open a SQLite or PostgreSQL engine and upgrade its schema before use."""
    url = make_url(database_url)
    if url.drivername == "postgresql":
        url = url.set(drivername="postgresql+psycopg")
    if url.get_backend_name() == "sqlite" and url.database not in {None, "", ":memory:"}:
        Path(url.database).parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(
        url, connect_args={"check_same_thread": False} if url.get_backend_name() == "sqlite" else {}
    )
    try:
        upgrade_database(engine)
    except Exception:
        engine.dispose()
        raise
    return engine


def upgrade_database(engine: Engine) -> None:
    """Apply migrations transactionally on the supplied engine, including in-memory SQLite."""
    api_root = Path(__file__).resolve().parents[3]
    config = Config(str(api_root / "alembic.ini"))
    config.set_main_option("script_location", str(api_root / "alembic"))
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")
