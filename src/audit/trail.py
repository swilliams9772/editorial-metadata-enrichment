"""Immutable audit trail.

Records every significant event: pipeline runs, proposals generated,
policy evaluations, review decisions, taxonomy changes, and manual
overrides.  The audit log is append-only and captures "what the machine
proposed and why" alongside "what the human decided."
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.database import AuditRecord

logger = structlog.get_logger()


class AuditEvent:
    PIPELINE_STARTED = "pipeline_started"
    PIPELINE_COMPLETED = "pipeline_completed"
    PIPELINE_FAILED = "pipeline_failed"
    PROPOSAL_CREATED = "proposal_created"
    POLICY_EVALUATED = "policy_evaluated"
    REVIEW_ASSIGNED = "review_assigned"
    REVIEW_DECIDED = "review_decided"
    METADATA_APPLIED = "metadata_applied"
    TAXONOMY_UPDATED = "taxonomy_updated"
    MANUAL_OVERRIDE = "manual_override"
    ESCALATION = "escalation"


class AuditTrail:
    """Append-only event log with optional database persistence."""

    def __init__(self) -> None:
        self._events: list[dict[str, Any]] = []

    async def log(
        self,
        event_type: str,
        actor: str,
        title_id: str | None = None,
        proposal_id: str | None = None,
        detail: dict[str, Any] | None = None,
        session: AsyncSession | None = None,
    ) -> None:
        event = {
            "event_type": event_type,
            "actor": actor,
            "title_id": title_id,
            "proposal_id": proposal_id,
            "detail": detail or {},
            "timestamp": datetime.utcnow().isoformat(),
        }
        self._events.append(event)

        if session:
            record = AuditRecord(
                event_type=event_type,
                title_id=title_id,
                proposal_id=proposal_id,
                actor=actor,
                detail_json=json.dumps(detail) if detail else None,
            )
            session.add(record)

        logger.info(
            "audit_event",
            event_type=event_type,
            actor=actor,
            title_id=title_id,
            proposal_id=proposal_id,
        )

    def get_events(
        self,
        title_id: str | None = None,
        event_type: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        events = self._events
        if title_id:
            events = [e for e in events if e.get("title_id") == title_id]
        if event_type:
            events = [e for e in events if e["event_type"] == event_type]
        return events[-limit:]

    async def get_events_db(
        self,
        session: AsyncSession,
        title_id: str | None = None,
        event_type: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        stmt = select(AuditRecord).order_by(AuditRecord.created_at.desc()).limit(limit)
        if title_id:
            stmt = stmt.where(AuditRecord.title_id == title_id)
        if event_type:
            stmt = stmt.where(AuditRecord.event_type == event_type)

        result = await session.execute(stmt)
        records = result.scalars().all()
        return [
            {
                "id": r.id,
                "event_type": r.event_type,
                "title_id": r.title_id,
                "proposal_id": r.proposal_id,
                "actor": r.actor,
                "detail": json.loads(r.detail_json) if r.detail_json else {},
                "timestamp": r.created_at.isoformat() if r.created_at else None,
            }
            for r in records
        ]

    @property
    def total_events(self) -> int:
        return len(self._events)


_trail = AuditTrail()


def get_audit_trail() -> AuditTrail:
    return _trail
