"""Database schema initialization helper."""

from sqlalchemy import Engine

from app.db.models import Base


def init_db(engine: Engine) -> None:
    """Create all MVP SQLite tables if they do not yet exist."""
    Base.metadata.create_all(bind=engine)
