"""Pipeline orchestrator.

Assembles and executes the enrichment pipeline stages in order, producing
a MetadataProposal from raw TitleInput.  The orchestrator owns the stage
ordering, error aggregation, and timing.
"""

from __future__ import annotations

import time

import structlog

from src.llm.candidate_generator import CandidateGenerator
from src.models.domain import (
    EnrichmentStatus,
    MetadataProposal,
    PipelineResult,
    TitleInput,
)
from src.models.taxonomy import TaxonomyVersion
from src.pipeline.base import PipelineContext, PipelineStage
from src.pipeline.confidence_estimator import ConfidenceEstimationStage
from src.pipeline.constrained_decoder import ConstrainedDecodingStage
from src.pipeline.entity_extraction import EntityExtractionStage
from src.pipeline.maturity_screening import MaturityScreeningStage
from src.pipeline.relation_extraction import RelationExtractionStage
from src.pipeline.theme_classification import ThemeClassificationStage

logger = structlog.get_logger()


class PipelineOrchestrator:
    def __init__(self, llm: CandidateGenerator, taxonomy: TaxonomyVersion) -> None:
        self._llm = llm
        self._taxonomy = taxonomy
        self._stages: list[PipelineStage] = self._build_default_stages()

    def _build_default_stages(self) -> list[PipelineStage]:
        return [
            EntityExtractionStage(self._llm),
            RelationExtractionStage(self._llm),
            ThemeClassificationStage(self._llm),
            MaturityScreeningStage(self._llm),
            ConstrainedDecodingStage(),
            ConfidenceEstimationStage(),
        ]

    async def enrich(self, title_input: TitleInput) -> PipelineResult:
        start = time.monotonic()
        logger.info("pipeline_start", title_id=title_input.title_id)

        ctx = PipelineContext(
            title_input=title_input,
            taxonomy=self._taxonomy,
        )

        for stage in self._stages:
            ctx = await stage.execute(ctx)

        overall_confidence = ctx.intermediate.get("overall_confidence", 0.0)
        requires_review = ctx.intermediate.get("requires_review", True)

        proposal = MetadataProposal(
            title_id=title_input.title_id,
            fields=ctx.proposal_fields,
            entities=ctx.entities,
            relations=ctx.relations,
            sensitivity_ratings=ctx.sensitivity_ratings,
            policy_flags=ctx.policy_flags,
            overall_confidence=overall_confidence,
            requires_review=requires_review,
            review_reasons=list(set(ctx.review_reasons)),
            taxonomy_version=self._taxonomy.version,
        )

        status = (
            EnrichmentStatus.AWAITING_REVIEW
            if requires_review
            else EnrichmentStatus.APPROVED
        )

        duration_ms = int((time.monotonic() - start) * 1000)
        logger.info(
            "pipeline_complete",
            title_id=title_input.title_id,
            status=status.value,
            confidence=overall_confidence,
            num_entities=len(ctx.entities),
            num_relations=len(ctx.relations),
            num_flags=len(ctx.policy_flags),
            duration_ms=duration_ms,
        )

        return PipelineResult(
            title_id=title_input.title_id,
            status=status,
            proposal=proposal,
            errors=ctx.errors,
            duration_ms=duration_ms,
        )
