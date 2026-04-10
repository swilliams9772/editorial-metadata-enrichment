"""SQLAlchemy ORM models and async session management.

Uses JSON columns for complex nested data (proposals, evidence) so the
relational layer tracks workflow state while preserving rich document
structure.  A production deployment would use PostgreSQL with JSONB.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from sqlalchemy import (
    Column,
    DateTime,
    Enum,
    Float,
    Integer,
    String,
    Text,
    event,
)
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from config.settings import get_settings


class Base(DeclarativeBase):
    pass


class TitleRecord(Base):
    __tablename__ = "titles"

    title_id = Column(String, primary_key=True)
    name = Column(String, nullable=False, index=True)
    content_type = Column(String, nullable=False, default="movie")
    original_language = Column(String, nullable=True)
    release_year = Column(Integer, nullable=True)
    enrichment_status = Column(String, nullable=False, default="pending", index=True)
    metadata_json = Column(Text, nullable=True)
    input_data_json = Column(Text, nullable=True)
    taxonomy_version = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class ProposalRecord(Base):
    __tablename__ = "proposals"

    proposal_id = Column(String, primary_key=True)
    title_id = Column(String, nullable=False, index=True)
    proposal_json = Column(Text, nullable=False)
    overall_confidence = Column(Float, nullable=False, default=0.0)
    requires_review = Column(Integer, nullable=False, default=1)
    review_status = Column(String, nullable=False, default="pending", index=True)
    policy_flags_json = Column(Text, nullable=True)
    taxonomy_version = Column(String, nullable=True)
    pipeline_version = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class ReviewRecord(Base):
    __tablename__ = "reviews"

    decision_id = Column(String, primary_key=True)
    proposal_id = Column(String, nullable=False, index=True)
    reviewer_id = Column(String, nullable=False, index=True)
    verdict = Column(String, nullable=False)
    field_overrides_json = Column(Text, nullable=True)
    notes = Column(Text, nullable=True)
    escalation_reason = Column(Text, nullable=True)
    time_spent_seconds = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class AuditRecord(Base):
    __tablename__ = "audit_log"

    id = Column(Integer, primary_key=True, autoincrement=True)
    event_type = Column(String, nullable=False, index=True)
    title_id = Column(String, nullable=True, index=True)
    proposal_id = Column(String, nullable=True)
    actor = Column(String, nullable=False)
    detail_json = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class PolicyFlagRecord(Base):
    __tablename__ = "policy_flags"

    flag_id = Column(String, primary_key=True)
    proposal_id = Column(String, nullable=False, index=True)
    rule_id = Column(String, nullable=False)
    severity = Column(String, nullable=False)
    message = Column(Text, nullable=False)
    affected_fields_json = Column(Text, nullable=True)
    region_codes_json = Column(Text, nullable=True)
    auto_resolved = Column(Integer, default=0)
    resolution_note = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


# ---------------------------------------------------------------------------
# Engine / Session
# ---------------------------------------------------------------------------

_engine = None
_session_factory = None


async def init_db() -> None:
    global _engine, _session_factory
    settings = get_settings()

    db_path = settings.database_url.replace("sqlite+aiosqlite:///", "")
    if db_path.startswith("./"):
        db_path = db_path[2:]
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)

    _engine = create_async_engine(settings.database_url, echo=settings.is_development)

    @event.listens_for(_engine.sync_engine, "connect")
    def set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    _session_factory = async_sessionmaker(_engine, class_=AsyncSession, expire_on_commit=False)

    async with _engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def get_session() -> AsyncSession:
    if _session_factory is None:
        await init_db()
    async with _session_factory() as session:  # type: ignore[misc]
        yield session  # type: ignore[misc]
