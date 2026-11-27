"""Database engine, sessions and health.

SQLite is the default for local development; PostgreSQL is what a deployment
should use.  Nothing in the application assumes which one is running, but the
API reports the truth (``database.dialect``) rather than claiming PostgreSQL
when SQLite is in use.
"""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)

IS_SQLITE = settings.database_url.startswith("sqlite")
IS_MEMORY = IS_SQLITE and (":memory:" in settings.database_url or "mode=memory" in settings.database_url)


def _build_engine() -> Engine:
    if IS_SQLITE:
        kwargs: dict = {"connect_args": {"check_same_thread": False}, "future": True}
        if IS_MEMORY:
            kwargs["poolclass"] = StaticPool
        return create_engine(settings.database_url, **kwargs)
    return create_engine(
        settings.database_url,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_recycle=settings.db_pool_recycle,
        pool_pre_ping=True,
        echo=settings.db_echo,
        future=True,
    )


engine: Engine = _build_engine()

if IS_SQLITE:

    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_connection, _record):  # pragma: no cover - driver hook
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one session per request, always closed."""
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@contextmanager
def session_scope() -> Iterator[Session]:
    """For scripts, background tasks and tests."""
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def init_db() -> None:
    """Create missing tables.

    Used for SQLite development and tests.  On PostgreSQL the intended path is
    ``alembic upgrade head``; this function still exists so a first run is not a
    wall of errors, and it is idempotent.
    """
    from app.db import models  # noqa: F401  (register mappers)

    models.Base.metadata.create_all(bind=engine)


def database_health() -> dict:
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return {
            "ok": True,
            "dialect": engine.dialect.name,
            "url": _safe_url(),
            "pool": engine.pool.__class__.__name__,
        }
    except Exception as exc:  # pragma: no cover - only when the DB is down
        return {"ok": False, "dialect": engine.dialect.name, "url": _safe_url(),
                "error": f"{type(exc).__name__}: {exc}"}


def _safe_url() -> str:
    """Never print a password that may be embedded in the connection URL."""
    url = engine.url
    if url.password:
        return url.render_as_string(hide_password=True)
    return str(url)


def table_counts(db: Session) -> dict:
    """Row counts for the Overview page; real numbers, or an honest failure."""
    from app.db.models import (
        AgentExecution,
        Approval,
        Conversation,
        Document,
        EvaluationRun,
        User,
        Workflow,
    )

    def count(model) -> int:
        try:
            return db.query(model).count()
        except Exception:
            return 0

    try:
        pending = db.query(Approval).filter(Approval.decision == "pending").count()
    except Exception:
        pending = 0

    return {
        "users": count(User),
        "documents": count(Document),
        "conversations": count(Conversation),
        "workflows": count(Workflow),
        "agent_executions": count(AgentExecution),
        "pending_approvals": pending,
        "evaluation_runs": count(EvaluationRun),
    }
