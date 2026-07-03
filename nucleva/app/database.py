# ─────────────────────────────────────────────────────────────────────────────
# DATABASE
# ─────────────────────────────────────────────────────────────────────────────
"""
SQLite via SQLAlchemy for local development (per PHASE0_BRIEF/ARCHITECTURE).
Task 3 switches this to Postgres for the hosted beta by changing DATABASE_URL
— no other code in this module needs to change for that migration.
"""
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

from .config import DATABASE_URL

engine = create_engine(
    DATABASE_URL,
    # check_same_thread=False is required for SQLite + FastAPI's threaded
    # request handling (each request may run its DB calls on a different
    # thread than the one that opened the connection).
    connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {},
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
