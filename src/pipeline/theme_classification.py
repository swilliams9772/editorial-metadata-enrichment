"""Theme, genre, and mood classification stage.

Proposes genre, subgenre, theme, and mood labels from the taxonomy.  Uses
constrained decoding: the LLM must choose from the active taxonomy's valid
IDs.  Produces ranked alternatives so reviewers see the next-best options.
"""

from __future__ import annotations

from src.llm.candidate_generator import CandidateGenerator
from src.models.domain import (
    EvidenceSpan,
    FieldConfidence,
    ProposalField,
    Provenance,
)
from src.pipeline.base import PipelineContext, PipelineStage


_CLASSIFICATION_PROMPT = """\
You are an expert editorial classifier for a streaming content catalog.

TASK: Classify this title into genres, themes, and moods from ONLY the
allowed taxonomy below. Return your top choices ranked by confidence.

ALLOWED GENRES: {genres}
ALLOWED THEMES: {themes}
ALLOWED MOODS: {moods}

Title: {title_name}
Synopsis: {synopsis}
Entities: {entities}
Production metadata: {production_metadata}

Return JSON with:
{{
  "genres": [{{"id": "...", "confidence": 0.0-1.0}}],
  "subgenres": [{{"id": "...", "confidence": 0.0-1.0}}],
  "themes": [{{"id": "...", "confidence": 0.0-1.0}}],
  "moods": [{{"id": "...", "confidence": 0.0-1.0}}],
  "reasoning": "..."
}}

Only include items with confidence >= 0.3.  If uncertain, say so.
"""


def _confidence_band(score: float) -> FieldConfidence:
    if score >= 0.85:
        return FieldConfidence.HIGH
    if score >= 0.6:
        return FieldConfidence.MEDIUM
    if score >= 0.3:
        return FieldConfidence.LOW
    return FieldConfidence.INSUFFICIENT_EVIDENCE


class ThemeClassificationStage(PipelineStage):
    def __init__(self, llm: CandidateGenerator) -> None:
        self._llm = llm

    @property
    def name(self) -> str:
        return "theme_classification"

    async def run(self, ctx: PipelineContext) -> PipelineContext:
        valid_genres = ctx.taxonomy.all_genre_ids()
        valid_themes = ctx.taxonomy.all_theme_ids()
        valid_moods = ctx.taxonomy.all_mood_ids()

        entity_summaries = [f"{e.name} ({e.entity_type})" for e in ctx.entities[:20]]

        prompt = _CLASSIFICATION_PROMPT.format(
            genres=", ".join(sorted(valid_genres)),
            themes=", ".join(sorted(valid_themes)),
            moods=", ".join(sorted(valid_moods)),
            title_name=ctx.title_input.title_id,
            synopsis=ctx.title_input.synopsis or "(not available)",
            entities="; ".join(entity_summaries) if entity_summaries else "(none extracted)",
            production_metadata=str(ctx.title_input.production_metadata),
        )

        result = await self._llm.generate_structured(
            prompt=prompt,
            response_schema={
                "type": "object",
                "properties": {
                    "genres": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "id": {"type": "string"},
                                "confidence": {"type": "number"},
                            },
                        },
                    },
                    "subgenres": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "id": {"type": "string"},
                                "confidence": {"type": "number"},
                            },
                        },
                    },
                    "themes": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "id": {"type": "string"},
                                "confidence": {"type": "number"},
                            },
                        },
                    },
                    "moods": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "id": {"type": "string"},
                                "confidence": {"type": "number"},
                            },
                        },
                    },
                    "reasoning": {"type": "string"},
                },
            },
        )

        reasoning = result.get("reasoning", "")

        for field_name, valid_ids in [
            ("genres", valid_genres),
            ("subgenres", valid_genres),
            ("themes", valid_themes),
            ("moods", valid_moods),
        ]:
            items = result.get(field_name, [])
            constrained = [i for i in items if i.get("id") in valid_ids]
            rejected = [i for i in items if i.get("id") not in valid_ids]

            if rejected:
                ctx.review_reasons.append(
                    f"[{self.name}] {len(rejected)} {field_name} IDs not in taxonomy: "
                    + ", ".join(r.get("id", "?") for r in rejected)
                )

            primary = constrained[:3]
            alternatives = constrained[3:]

            primary_values = [i["id"] for i in primary]
            avg_confidence = (
                sum(i.get("confidence", 0.5) for i in primary) / len(primary)
                if primary
                else 0.0
            )

            ctx.proposal_fields.append(
                ProposalField(
                    field_name=field_name,
                    proposed_value=primary_values,
                    confidence=avg_confidence,
                    confidence_band=_confidence_band(avg_confidence),
                    provenance=Provenance(
                        pipeline_stage=self.name,
                        model_id=self._llm.model_id,
                        evidence=[EvidenceSpan(source_type="synopsis", text=reasoning[:300])],
                        taxonomy_version=ctx.taxonomy.version,
                        reasoning=reasoning,
                    ),
                    alternatives=[
                        {"id": a["id"], "confidence": a.get("confidence", 0.0)}
                        for a in alternatives
                    ],
                    requires_review=avg_confidence < 0.7,
                    review_reason=f"Low confidence ({avg_confidence:.2f})" if avg_confidence < 0.7 else None,
                )
            )

        return ctx
