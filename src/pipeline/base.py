"""Base class for pipeline stages.

Every stage receives a shared PipelineContext that accumulates results across
stages.  Stages are independent and can be reordered or run in parallel where
their dependencies allow it.
"""

from __future__ import annotations

import abc
import time
from dataclasses import dataclass, field
from typing import Any

import structlog

from src.models.domain import (
    Entity,
    EvidenceSpan,
    MetadataProposal,
    PolicyFlag,
    ProposalField,
    Relation,
    SensitivityRating,
    TitleInput,
)
from src.models.taxonomy import TaxonomyVersion

logger = structlog.get_logger()


@dataclass
class PipelineContext:
    """Mutable accumulator passed through all pipeline stages."""

    title_input: TitleInput
    taxonomy: TaxonomyVersion
    proposal_fields: list[ProposalField] = field(default_factory=list)
    entities: list[Entity] = field(default_factory=list)
    relations: list[Relation] = field(default_factory=list)
    sensitivity_ratings: list[SensitivityRating] = field(default_factory=list)
    policy_flags: list[PolicyFlag] = field(default_factory=list)
    review_reasons: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    stage_timings: dict[str, float] = field(default_factory=dict)
    intermediate: dict[str, Any] = field(default_factory=dict)


class PipelineStage(abc.ABC):
    """Contract for a pipeline stage."""

    @property
    @abc.abstractmethod
    def name(self) -> str: ...

    @abc.abstractmethod
    async def run(self, ctx: PipelineContext) -> PipelineContext: ...

    async def execute(self, ctx: PipelineContext) -> PipelineContext:
        start = time.monotonic()
        try:
            ctx = await self.run(ctx)
        except Exception as exc:
            ctx.errors.append(f"[{self.name}] {exc!s}")
            logger.error("pipeline_stage_failed", stage=self.name, error=str(exc))
        finally:
            elapsed = (time.monotonic() - start) * 1000
            ctx.stage_timings[self.name] = elapsed
            logger.info("pipeline_stage_complete", stage=self.name, duration_ms=round(elapsed, 1))
        return ctx
