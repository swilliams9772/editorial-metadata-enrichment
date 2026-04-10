"""Pipeline API — trigger enrichment, check status, retrieve proposals."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.dependencies import get_db, get_orchestrator
from src.audit.trail import AuditEvent, get_audit_trail
from src.evaluation.metrics import get_metrics_collector
from src.models.database import ProposalRecord, TitleRecord
from src.models.domain import (
    EnrichmentRequest,
    EnrichmentStatus,
    PipelineResult,
    TitleInput,
)
from src.pipeline.orchestrator import PipelineOrchestrator
from src.policy.engine import PolicyEngine
from src.review.queue import get_review_queue

router = APIRouter(prefix="/api/pipeline", tags=["pipeline"])


@router.post("/enrich", response_model=PipelineResult)
async def enrich_title(
    request: EnrichmentRequest,
    db: AsyncSession = Depends(get_db),
    orchestrator: PipelineOrchestrator = Depends(get_orchestrator),
) -> PipelineResult:
    audit = get_audit_trail()
    metrics = get_metrics_collector()

    await audit.log(
        AuditEvent.PIPELINE_STARTED,
        actor="system",
        title_id=request.title_id,
        detail={"title_name": request.title_name, "content_type": request.content_type},
        session=db,
    )

    title_input = request.input_data or TitleInput(
        title_id=request.title_id,
        synopsis=None,
        production_metadata={"title_name": request.title_name, "content_type": request.content_type},
    )

    result = await orchestrator.enrich(title_input)

    if result.proposal:
        policy_engine = PolicyEngine()
        region_codes = list(title_input.region_restrictions.keys()) if title_input.region_restrictions else None
        policy_flags = policy_engine.evaluate(result.proposal, region_codes)
        result.proposal.policy_flags.extend(policy_flags)

        if policy_engine.must_block(policy_flags):
            result.status = EnrichmentStatus.ESCALATED
        elif policy_engine.must_escalate(policy_flags):
            result.proposal.requires_review = True

        proposal_record = ProposalRecord(
            proposal_id=result.proposal.proposal_id,
            title_id=request.title_id,
            proposal_json=result.proposal.model_dump_json(),
            overall_confidence=result.proposal.overall_confidence,
            requires_review=1 if result.proposal.requires_review else 0,
            review_status="pending" if result.proposal.requires_review else "auto_approved",
            policy_flags_json=json.dumps([f.model_dump() for f in result.proposal.policy_flags], default=str),
            taxonomy_version=result.proposal.taxonomy_version,
            pipeline_version=result.proposal.pipeline_version,
        )
        db.add(proposal_record)

        if result.proposal.requires_review:
            review_queue = get_review_queue()
            review_queue.enqueue(result.proposal)

        metrics.record_proposal(result.proposal)

        await audit.log(
            AuditEvent.PROPOSAL_CREATED,
            actor="pipeline",
            title_id=request.title_id,
            proposal_id=result.proposal.proposal_id,
            detail={
                "confidence": result.proposal.overall_confidence,
                "requires_review": result.proposal.requires_review,
                "num_entities": len(result.proposal.entities),
                "num_flags": len(result.proposal.policy_flags),
            },
            session=db,
        )

    title_record = TitleRecord(
        title_id=request.title_id,
        name=request.title_name,
        content_type=request.content_type,
        enrichment_status=result.status.value,
        input_data_json=title_input.model_dump_json(),
    )
    await db.merge(title_record)
    await db.commit()

    return result


@router.get("/status/{title_id}")
async def get_enrichment_status(
    title_id: str,
    db: AsyncSession = Depends(get_db),
) -> dict:
    from sqlalchemy import select

    stmt = select(TitleRecord).where(TitleRecord.title_id == title_id)
    result = await db.execute(stmt)
    title = result.scalar_one_or_none()
    if not title:
        raise HTTPException(status_code=404, detail="Title not found")

    stmt2 = (
        select(ProposalRecord)
        .where(ProposalRecord.title_id == title_id)
        .order_by(ProposalRecord.created_at.desc())
        .limit(1)
    )
    result2 = await db.execute(stmt2)
    proposal = result2.scalar_one_or_none()

    return {
        "title_id": title_id,
        "name": title.name,
        "enrichment_status": title.enrichment_status,
        "latest_proposal_id": proposal.proposal_id if proposal else None,
        "proposal_confidence": proposal.overall_confidence if proposal else None,
        "requires_review": bool(proposal.requires_review) if proposal else None,
    }
