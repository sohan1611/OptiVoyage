"""Migrate using configured settings or an application-supplied connection."""

from alembic import context
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url

from optivoyage_api.db.models import Base
from optivoyage_api.settings import Settings

config = context.config
target_metadata = Base.metadata


def run_migrations() -> None:
    """Run portable migrations without putting database credentials into configuration."""
    supplied = config.attributes.get("connection")
    if supplied is not None:
        context.configure(connection=supplied, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()
        return
    url = make_url(Settings().database_url)
    if url.drivername == "postgresql":
        url = url.set(drivername="postgresql+psycopg")
    if context.is_offline_mode():
        context.configure(url=url, target_metadata=target_metadata, literal_binds=True)
        with context.begin_transaction():
            context.run_migrations()
        return
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            context.configure(connection=connection, target_metadata=target_metadata)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


run_migrations()
