"""Portal database: users, audit log, settings, notifications. PostgreSQL, or SQLite when VAAHINI_DB_URL is not set."""
from sqlalchemy import String, create_engine
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from shared import database

from .config import DB_URL


@compiles(String, "postgresql")
def _text(element, compiler, **kw):
    """SQLite never cut or refused a long text; TEXT keeps it that way in PostgreSQL."""
    return "TEXT"


engine = database.engine() if database.on_postgres() else \
    create_engine(DB_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(bind=engine, autoflush=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
