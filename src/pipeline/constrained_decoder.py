"""Constrained decoding / taxonomy validation stage.

Runs as a final validation pass to ensure every proposed value exists in the
active taxonomy.  Rejects or flags values that fall outside the ontology,
preventing hallucinated categories from reaching reviewers.
"""

from __future__ import annotations

from src.models.domain import PolicyFlag, PolicySeverity
from src.pipeline.base import PipelineContext, PipelineStage


class ConstrainedDecodingStage(PipelineStage):
    @property
    def name(self) -> str:
        return "constrained_decoding"

    async def run(self, ctx: PipelineContext) -> PipelineContext:
        valid_genres = ctx.taxonomy.all_genre_ids()
        valid_themes = ctx.taxonomy.all_theme_ids()
        valid_moods = ctx.taxonomy.all_mood_ids()
        valid_maturity = {mr.id for mr in ctx.taxonomy.maturity_ratings}

        validation_map: dict[str, set[str]] = {
            "genres": valid_genres,
            "subgenres": valid_genres,
            "themes": valid_themes,
            "moods": valid_moods,
            "maturity_rating": valid_maturity,
        }

        for field in ctx.proposal_fields:
            valid_set = validation_map.get(field.field_name)
            if valid_set is None:
                continue

            if isinstance(field.proposed_value, list):
                invalid = [v for v in field.proposed_value if v not in valid_set]
                if invalid:
                    field.proposed_value = [v for v in field.proposed_value if v in valid_set]
                    ctx.policy_flags.append(
                        PolicyFlag(
                            rule_id="taxonomy_constraint_violation",
                            severity=PolicySeverity.WARNING,
                            message=(
                                f"Removed {len(invalid)} invalid {field.field_name} "
                                f"values: {', '.join(invalid)}"
                            ),
                            affected_fields=[field.field_name],
                        )
                    )
                    ctx.review_reasons.append(
                        f"Taxonomy violations in {field.field_name}: {', '.join(invalid)}"
                    )

            elif isinstance(field.proposed_value, str):
                if field.proposed_value not in valid_set:
                    ctx.policy_flags.append(
                        PolicyFlag(
                            rule_id="taxonomy_constraint_violation",
                            severity=PolicySeverity.WARNING,
                            message=(
                                f"Invalid {field.field_name} value: "
                                f"'{field.proposed_value}' not in taxonomy"
                            ),
                            affected_fields=[field.field_name],
                        )
                    )
                    field.requires_review = True
                    field.review_reason = (
                        f"Value '{field.proposed_value}' not in active taxonomy"
                    )

        valid_entity_types = {et.id for et in ctx.taxonomy.entity_types}
        valid_entity_labels = {et.label.lower() for et in ctx.taxonomy.entity_types}
        for entity in ctx.entities:
            normalized = entity.entity_type.lower()
            if (
                entity.entity_type not in valid_entity_types
                and normalized not in valid_entity_labels
            ):
                ctx.review_reasons.append(
                    f"Entity '{entity.name}' has unrecognized type '{entity.entity_type}'"
                )

        valid_relation_types = {rt.id for rt in ctx.taxonomy.relation_types}
        valid_relation_labels = {rt.label.lower() for rt in ctx.taxonomy.relation_types}
        for relation in ctx.relations:
            normalized = relation.relation_type.lower()
            if (
                relation.relation_type not in valid_relation_types
                and normalized not in valid_relation_labels
            ):
                ctx.review_reasons.append(
                    f"Relation type '{relation.relation_type}' not in taxonomy"
                )

        return ctx
