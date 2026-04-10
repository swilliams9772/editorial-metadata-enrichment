"""Relation extraction stage.

Identifies relationships between the title and entities (sequel, spinoff,
adaptation, set-in-location, etc.) using the extracted entities from the
previous stage and retrieval from the metadata knowledge graph.
"""

from __future__ import annotations

from src.llm.candidate_generator import CandidateGenerator
from src.models.domain import EvidenceSpan, Provenance, Relation
from src.pipeline.base import PipelineContext, PipelineStage


_RELATION_PROMPT = """\
You are an editorial metadata specialist. Given a title and its extracted
entities, identify relationships.

Valid relation types: {relation_types}

Title: {title_name}
Entities found: {entities}
Synopsis: {synopsis}
Existing catalog tags: {catalog_tags}

Return a JSON array of relations. Each relation must have:
- relation_type (from the valid list above)
- source_name
- target_name
- confidence (0.0–1.0)
- reasoning (brief explanation)

Only include relations with evidence. Use "insufficient_evidence" for uncertain cases.
"""


class RelationExtractionStage(PipelineStage):
    def __init__(self, llm: CandidateGenerator) -> None:
        self._llm = llm

    @property
    def name(self) -> str:
        return "relation_extraction"

    async def run(self, ctx: PipelineContext) -> PipelineContext:
        if not ctx.entities:
            return ctx

        relation_types = [rt.label for rt in ctx.taxonomy.relation_types]
        entity_summaries = [
            f"{e.name} ({e.entity_type})" for e in ctx.entities
        ]

        prompt = _RELATION_PROMPT.format(
            relation_types=", ".join(relation_types),
            title_name=ctx.title_input.title_id,
            entities="; ".join(entity_summaries),
            synopsis=ctx.title_input.synopsis or "(not available)",
            catalog_tags=", ".join(ctx.title_input.existing_catalog_tags),
        )

        result = await self._llm.generate_structured(
            prompt=prompt,
            response_schema={
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "relation_type": {"type": "string"},
                        "source_name": {"type": "string"},
                        "target_name": {"type": "string"},
                        "confidence": {"type": "number"},
                        "reasoning": {"type": "string"},
                    },
                    "required": ["relation_type", "source_name", "target_name", "confidence"],
                },
            },
        )

        entity_id_by_name = {e.name.lower(): e.entity_id for e in ctx.entities}

        for raw in result:
            if "source_name" not in raw or "target_name" not in raw:
                continue
            source_id = entity_id_by_name.get(raw["source_name"].lower(), raw["source_name"])
            target_id = entity_id_by_name.get(raw["target_name"].lower(), raw["target_name"])

            relation = Relation(
                relation_type=raw["relation_type"],
                source_id=source_id,
                target_id=target_id,
                confidence=raw.get("confidence", 0.5),
                provenance=Provenance(
                    pipeline_stage=self.name,
                    model_id=self._llm.model_id,
                    evidence=[
                        EvidenceSpan(source_type="synopsis", text=raw.get("reasoning")),
                    ],
                    taxonomy_version=ctx.taxonomy.version,
                    reasoning=raw.get("reasoning"),
                ),
            )
            ctx.relations.append(relation)

        return ctx
