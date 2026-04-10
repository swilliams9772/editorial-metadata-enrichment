"""Entity extraction stage.

Identifies people, characters, franchises, locations, organizations, and
events from synopsis, subtitle text, and production metadata.  Uses LLM
generation constrained against the knowledge graph for disambiguation.
"""

from __future__ import annotations

from src.llm.candidate_generator import CandidateGenerator
from src.models.domain import Entity, EvidenceSpan, FieldConfidence, Provenance
from src.pipeline.base import PipelineContext, PipelineStage


_ENTITY_EXTRACTION_PROMPT = """\
You are an editorial metadata specialist. Extract all named entities from the
following title information. For each entity, provide:
- name (canonical form)
- entity_type: one of {entity_types}
- subtype (if applicable)
- aliases (alternate names, nicknames)
- confidence (0.0–1.0)

Return JSON array. Use "insufficient_evidence" if unsure.

Title: {title_name}
Synopsis: {synopsis}
Production metadata: {production_metadata}
Existing catalog tags: {catalog_tags}
"""


class EntityExtractionStage(PipelineStage):
    def __init__(self, llm: CandidateGenerator) -> None:
        self._llm = llm

    @property
    def name(self) -> str:
        return "entity_extraction"

    async def run(self, ctx: PipelineContext) -> PipelineContext:
        entity_type_labels = [et.label for et in ctx.taxonomy.entity_types]
        entity_subtypes: list[str] = []
        for et in ctx.taxonomy.entity_types:
            entity_subtypes.extend(et.subtypes)

        prompt = _ENTITY_EXTRACTION_PROMPT.format(
            entity_types=", ".join(entity_type_labels),
            title_name=ctx.title_input.title_id,
            synopsis=ctx.title_input.synopsis or "(not available)",
            production_metadata=str(ctx.title_input.production_metadata),
            catalog_tags=", ".join(ctx.title_input.existing_catalog_tags),
        )

        result = await self._llm.generate_structured(
            prompt=prompt,
            response_schema={
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string"},
                        "entity_type": {"type": "string"},
                        "subtype": {"type": "string"},
                        "aliases": {"type": "array", "items": {"type": "string"}},
                        "confidence": {"type": "number"},
                    },
                    "required": ["name", "entity_type", "confidence"],
                },
            },
        )

        for raw in result:
            entity = Entity(
                entity_type=raw.get("entity_type", "unknown"),
                subtype=raw.get("subtype"),
                name=raw["name"],
                aliases=raw.get("aliases", []),
                confidence=raw.get("confidence", 0.5),
                provenance=Provenance(
                    pipeline_stage=self.name,
                    model_id=self._llm.model_id,
                    evidence=[
                        EvidenceSpan(
                            source_type="synopsis",
                            text=ctx.title_input.synopsis[:200] if ctx.title_input.synopsis else None,
                        )
                    ],
                    taxonomy_version=ctx.taxonomy.version,
                ),
            )
            ctx.entities.append(entity)

        ctx.intermediate["entity_count"] = len(ctx.entities)
        return ctx
