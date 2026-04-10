"""Maturity rating and sensitivity screening stage.

Proposes maturity rating and per-dimension sensitivity scores.  Because
mislabeling here has legal and policy consequences, this stage always
flags outputs for human review and applies conservative confidence
thresholds.
"""

from __future__ import annotations

from src.llm.candidate_generator import CandidateGenerator
from src.models.domain import (
    EvidenceSpan,
    FieldConfidence,
    PolicyFlag,
    PolicySeverity,
    ProposalField,
    Provenance,
    SensitivityRating,
)
from src.pipeline.base import PipelineContext, PipelineStage


_MATURITY_PROMPT = """\
You are a content safety and maturity rating specialist.

Analyze the following title and produce:
1. An overall maturity rating from: {maturity_ids}
2. Sensitivity ratings for each dimension.

Sensitivity dimensions and their valid levels:
{sensitivity_spec}

Title: {title_name}
Synopsis: {synopsis}
Entities: {entities}
Production metadata: {production_metadata}

Return JSON:
{{
  "maturity_rating": {{"id": "...", "confidence": 0.0-1.0, "reasoning": "..."}},
  "sensitivity": [
    {{"dimension": "...", "level": "...", "confidence": 0.0-1.0, "evidence_text": "..."}}
  ]
}}

Be CONSERVATIVE — when uncertain, choose the MORE restrictive rating.
Flag anything that could vary by region.
"""


class MaturityScreeningStage(PipelineStage):
    def __init__(self, llm: CandidateGenerator) -> None:
        self._llm = llm

    @property
    def name(self) -> str:
        return "maturity_screening"

    async def run(self, ctx: PipelineContext) -> PipelineContext:
        maturity_ids = [mr.id for mr in ctx.taxonomy.maturity_ratings]
        sensitivity_spec = "\n".join(
            f"  - {dim.id} ({dim.label}): {', '.join(dim.levels)}"
            for dim in ctx.taxonomy.sensitivity_dimensions
        )

        entity_summaries = [f"{e.name} ({e.entity_type})" for e in ctx.entities[:10]]

        prompt = _MATURITY_PROMPT.format(
            maturity_ids=", ".join(maturity_ids),
            sensitivity_spec=sensitivity_spec,
            title_name=ctx.title_input.title_id,
            synopsis=ctx.title_input.synopsis or "(not available)",
            entities="; ".join(entity_summaries) if entity_summaries else "(none)",
            production_metadata=str(ctx.title_input.production_metadata),
        )

        result = await self._llm.generate_structured(
            prompt=prompt,
            response_schema={
                "type": "object",
                "properties": {
                    "maturity_rating": {
                        "type": "object",
                        "properties": {
                            "id": {"type": "string"},
                            "confidence": {"type": "number"},
                            "reasoning": {"type": "string"},
                        },
                    },
                    "sensitivity": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "dimension": {"type": "string"},
                                "level": {"type": "string"},
                                "confidence": {"type": "number"},
                                "evidence_text": {"type": "string"},
                            },
                        },
                    },
                },
            },
        )

        maturity = result.get("maturity_rating", {})
        maturity_id = maturity.get("id", "maturity_pg13")
        maturity_conf = maturity.get("confidence", 0.5)

        if maturity_id not in maturity_ids:
            ctx.review_reasons.append(
                f"[{self.name}] Proposed maturity '{maturity_id}' not in taxonomy"
            )
            maturity_id = "maturity_pg13"

        ctx.proposal_fields.append(
            ProposalField(
                field_name="maturity_rating",
                proposed_value=maturity_id,
                confidence=maturity_conf,
                confidence_band=FieldConfidence.LOW if maturity_conf < 0.8 else FieldConfidence.MEDIUM,
                provenance=Provenance(
                    pipeline_stage=self.name,
                    model_id=self._llm.model_id,
                    evidence=[
                        EvidenceSpan(
                            source_type="synopsis",
                            text=maturity.get("reasoning", ""),
                        )
                    ],
                    taxonomy_version=ctx.taxonomy.version,
                    reasoning=maturity.get("reasoning"),
                ),
                requires_review=True,
                review_reason="Maturity ratings always require human review",
            )
        )

        for raw_sens in result.get("sensitivity", []):
            dim = raw_sens.get("dimension", "")
            level = raw_sens.get("level", "none")
            conf = raw_sens.get("confidence", 0.5)

            if not ctx.taxonomy.valid_sensitivity_level(dim, level):
                ctx.review_reasons.append(
                    f"[{self.name}] Invalid sensitivity level '{level}' for dimension '{dim}'"
                )
                continue

            ctx.sensitivity_ratings.append(
                SensitivityRating(
                    dimension=dim,
                    level=level,
                    confidence=conf,
                    evidence=[
                        EvidenceSpan(
                            source_type="synopsis",
                            text=raw_sens.get("evidence_text", ""),
                        )
                    ],
                )
            )

            high_sensitivity_levels = {"strong", "extreme", "explicit", "detailed", "high"}
            if level in high_sensitivity_levels:
                ctx.policy_flags.append(
                    PolicyFlag(
                        rule_id=f"auto_sensitivity_{dim}",
                        severity=PolicySeverity.WARNING,
                        message=f"High sensitivity detected: {dim} = {level}",
                        affected_fields=[f"sensitivity_{dim}"],
                    )
                )
                ctx.review_reasons.append(
                    f"High sensitivity: {dim} rated '{level}'"
                )

        return ctx
