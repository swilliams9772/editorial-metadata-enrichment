"""Review API — queue management, decision capture, audit trail."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.dependencies import get_db
from src.audit.trail import AuditEvent, get_audit_trail
from src.evaluation.metrics import get_metrics_collector
from src.models.database import ProposalRecord, ReviewRecord, TitleRecord
from src.models.domain import (
    EnrichmentStatus,
    MetadataProposal,
    ReviewDecision,
    ReviewVerdict,
)
from src.review.decision_logger import get_decision_log
from src.review.queue import ReviewQueue, get_review_queue

router = APIRouter(prefix="/api/review", tags=["review"])


class ReviewDecisionRequest(BaseModel):
    reviewer_id: str
    verdict: ReviewVerdict
    field_overrides: dict[str, Any] = {}
    notes: str | None = None
    escalation_reason: str | None = None
    time_spent_seconds: int | None = None


@router.get("/queue")
async def get_queue(
    queue: str | None = None,
    status: str = "pending",
    limit: int = 50,
) -> dict:
    rq = get_review_queue()

    queue_filter = None
    if queue:
        try:
            queue_filter = ReviewQueue(queue)
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Invalid queue: {queue}")

    items = rq.get_queue(queue=queue_filter, status=status, limit=limit)
    return {
        "items": [
            {
                "proposal_id": i.proposal_id,
                "title_id": i.title_id,
                "queue": i.queue.value,
                "priority": i.priority.value,
                "overall_confidence": i.overall_confidence,
                "review_reasons": i.review_reasons,
                "policy_flag_count": i.policy_flag_count,
                "has_blocking_flags": i.has_blocking_flags,
                "sla_deadline": i.sla_deadline.isoformat(),
                "assigned_to": i.assigned_to,
                "status": i.status,
                "created_at": i.created_at.isoformat(),
            }
            for i in items
        ],
        "total": len(items),
        "stats": rq.stats,
    }


@router.get("/proposal/{proposal_id}")
async def get_proposal(
    proposal_id: str,
    db: AsyncSession = Depends(get_db),
) -> dict:
    stmt = select(ProposalRecord).where(ProposalRecord.proposal_id == proposal_id)
    result = await db.execute(stmt)
    record = result.scalar_one_or_none()
    if not record:
        raise HTTPException(status_code=404, detail="Proposal not found")

    proposal = json.loads(record.proposal_json)
    return {
        "proposal_id": record.proposal_id,
        "title_id": record.title_id,
        "review_status": record.review_status,
        "overall_confidence": record.overall_confidence,
        "taxonomy_version": record.taxonomy_version,
        "created_at": record.created_at.isoformat() if record.created_at else None,
        "proposal": proposal,
    }


@router.post("/proposal/{proposal_id}/decide")
async def submit_decision(
    proposal_id: str,
    request: ReviewDecisionRequest,
    db: AsyncSession = Depends(get_db),
) -> dict:
    audit = get_audit_trail()
    metrics = get_metrics_collector()
    decision_log = get_decision_log()
    rq = get_review_queue()

    stmt = select(ProposalRecord).where(ProposalRecord.proposal_id == proposal_id)
    result = await db.execute(stmt)
    record = result.scalar_one_or_none()
    if not record:
        raise HTTPException(status_code=404, detail="Proposal not found")

    proposal = MetadataProposal.model_validate_json(record.proposal_json)

    decision = ReviewDecision(
        proposal_id=proposal_id,
        reviewer_id=request.reviewer_id,
        verdict=request.verdict,
        field_overrides=request.field_overrides,
        notes=request.notes,
        escalation_reason=request.escalation_reason,
        time_spent_seconds=request.time_spent_seconds,
    )

    review_record = ReviewRecord(
        decision_id=decision.decision_id,
        proposal_id=proposal_id,
        reviewer_id=request.reviewer_id,
        verdict=request.verdict.value,
        field_overrides_json=json.dumps(request.field_overrides, default=str) if request.field_overrides else None,
        notes=request.notes,
        escalation_reason=request.escalation_reason,
        time_spent_seconds=request.time_spent_seconds,
    )
    db.add(review_record)

    status_map = {
        ReviewVerdict.APPROVE: "approved",
        ReviewVerdict.REJECT: "rejected",
        ReviewVerdict.EDIT: "approved",
        ReviewVerdict.ESCALATE: "escalated",
    }
    record.review_status = status_map[request.verdict]

    title_status_map = {
        ReviewVerdict.APPROVE: EnrichmentStatus.APPROVED.value,
        ReviewVerdict.REJECT: EnrichmentStatus.REJECTED.value,
        ReviewVerdict.EDIT: EnrichmentStatus.APPROVED.value,
        ReviewVerdict.ESCALATE: EnrichmentStatus.ESCALATED.value,
    }
    stmt2 = select(TitleRecord).where(TitleRecord.title_id == record.title_id)
    result2 = await db.execute(stmt2)
    title = result2.scalar_one_or_none()
    if title:
        title.enrichment_status = title_status_map[request.verdict]

    await db.commit()

    decision_log.record(decision, proposal)
    metrics.record_decision(decision)
    rq.complete(proposal_id)

    await audit.log(
        AuditEvent.REVIEW_DECIDED,
        actor=request.reviewer_id,
        title_id=record.title_id,
        proposal_id=proposal_id,
        detail={
            "verdict": request.verdict.value,
            "field_overrides": list(request.field_overrides.keys()),
            "time_spent_seconds": request.time_spent_seconds,
        },
        session=db,
    )
    await db.commit()

    return {
        "decision_id": decision.decision_id,
        "proposal_id": proposal_id,
        "verdict": request.verdict.value,
        "new_status": record.review_status,
    }


@router.get("/audit/{title_id}")
async def get_audit_log(
    title_id: str,
    limit: int = 50,
) -> dict:
    audit = get_audit_trail()
    events = audit.get_events(title_id=title_id, limit=limit)
    return {"title_id": title_id, "events": events}
