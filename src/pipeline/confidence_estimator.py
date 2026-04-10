"""Confidence estimation and review routing stage.

Runs after all extraction stages to compute an overall confidence score,
identify fields that need human review, and decide whether the proposal
can be auto-approved or must be routed to the review queue.
"""

from __future__ import annotations

import numpy as np

from config.settings import get_settings
from src.models.domain import FieldConfidence, PolicySeverity
from src.pipeline.base import PipelineContext, PipelineStage


class ConfidenceEstimationStage(PipelineStage):
    @property
    def name(self) -> str:
        return "confidence_estimation"

    async def run(self, ctx: PipelineContext) -> PipelineContext:
        settings = get_settings()

        field_confidences = [f.confidence for f in ctx.proposal_fields]
        entity_confidences = [e.confidence for e in ctx.entities]
        relation_confidences = [r.confidence for r in ctx.relations]

        all_scores = field_confidences + entity_confidences + relation_confidences

        if not all_scores:
            ctx.intermediate["overall_confidence"] = 0.0
            ctx.review_reasons.append("No metadata was extracted")
            return ctx

        overall = float(np.mean(all_scores))
        min_score = float(np.min(all_scores))
        std_dev = float(np.std(all_scores))

        ctx.intermediate["overall_confidence"] = overall
        ctx.intermediate["min_confidence"] = min_score
        ctx.intermediate["confidence_std"] = std_dev

        has_blocking_flags = any(
            f.severity == PolicySeverity.BLOCK for f in ctx.policy_flags
        )
        has_critical_flags = any(
            f.severity == PolicySeverity.CRITICAL for f in ctx.policy_flags
        )
        has_low_confidence_fields = any(
            f.confidence_band in (FieldConfidence.LOW, FieldConfidence.INSUFFICIENT_EVIDENCE)
            for f in ctx.proposal_fields
        )
        high_variance = std_dev > 0.25

        needs_review = (
            overall < settings.confidence_review_threshold
            or min_score < 0.4
            or has_blocking_flags
            or has_critical_flags
            or has_low_confidence_fields
            or high_variance
            or len(ctx.policy_flags) > 0
        )

        if needs_review:
            if overall < settings.confidence_review_threshold:
                ctx.review_reasons.append(
                    f"Overall confidence {overall:.2f} below threshold "
                    f"{settings.confidence_review_threshold}"
                )
            if min_score < 0.4:
                ctx.review_reasons.append(f"Minimum field confidence {min_score:.2f} is very low")
            if high_variance:
                ctx.review_reasons.append(f"High confidence variance (std={std_dev:.2f})")
            if has_blocking_flags:
                ctx.review_reasons.append("Blocking policy flag present")
            if has_critical_flags:
                ctx.review_reasons.append("Critical policy flag present")

        ctx.intermediate["requires_review"] = needs_review

        for field in ctx.proposal_fields:
            if field.confidence < 0.5 and not field.requires_review:
                field.requires_review = True
                field.review_reason = f"Low confidence ({field.confidence:.2f})"

        return ctx
