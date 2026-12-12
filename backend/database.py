"""SQLAlchemy engine, session, and Base for Sanadi AI."""
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from backend.config import secure_database_url, settings

connect_args = (
    {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
)

# hide_parameters: database errors and logs never include the stored values
# (secrets, health details), only the SQL shape.
# A remote PostgreSQL database is always reached over TLS (item 16).
engine = create_engine(secure_database_url(settings.database_url), connect_args=connect_args,
                       hide_parameters=True, pool_pre_ping=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def get_db():
    """FastAPI dependency that yields a scoped DB session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """Create all tables. Imports models so they register on Base.metadata."""
    from backend import models  # noqa: F401
    from backend.services import audit  # noqa: F401  (append-only triggers)

    Base.metadata.create_all(bind=engine)
