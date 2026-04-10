#!/usr/bin/env python3
"""Run the enrichment pipeline on a sample title (uses mock LLM)."""

import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config.settings import get_settings
from src.llm.candidate_generator import MockCandidateGenerator
from src.models.domain import TitleInput
from src.models.taxonomy import get_taxonomy_registry
from src.pipeline.orchestrator import PipelineOrchestrator
from src.policy.engine import PolicyEngine


async def main():
    settings = get_settings()
    registry = get_taxonomy_registry()
    taxonomy = registry.load_from_yaml(settings.taxonomy_path)

    llm = MockCandidateGenerator()
    orchestrator = PipelineOrchestrator(llm=llm, taxonomy=taxonomy)

    title_input = TitleInput(
        title_id="demo_cold_rain",
        synopsis=(
            "A retired detective returns to solve one last case when a series "
            "of murders echoes a cold case from 20 years ago. Set in rain-soaked "
            "Portland, the investigation forces her to confront her own past and "
            "the partner she lost. Stars Maria Chen and David Okafor."
        ),
        production_metadata={
            "title_name": "Cold Rain",
            "content_type": "movie",
            "release_year": 2026,
            "director": "James Nakamura",
            "original_language": "en",
        },
        existing_catalog_tags=["thriller", "mystery", "detective"],
        region_restrictions={"DE": {"min_age": 16}, "GB": {"bbfc": "15"}},
    )

    print("=" * 60)
    print("Running enrichment pipeline...")
    print("=" * 60)

    result = await orchestrator.enrich(title_input)

    print(f"\nStatus: {result.status.value}")
    print(f"Duration: {result.duration_ms}ms")
    print(f"Errors: {result.errors}")

    if result.proposal:
        p = result.proposal
        print(f"\nProposal ID: {p.proposal_id}")
        print(f"Overall confidence: {p.overall_confidence:.2f}")
        print(f"Requires review: {p.requires_review}")
        print(f"Review reasons: {p.review_reasons}")

        print(f"\n--- Proposed Fields ({len(p.fields)}) ---")
        for f in p.fields:
            print(f"  {f.field_name}: {f.proposed_value} "
                  f"(confidence={f.confidence:.2f}, review={f.requires_review})")

        print(f"\n--- Entities ({len(p.entities)}) ---")
        for e in p.entities:
            print(f"  {e.name} ({e.entity_type}) confidence={e.confidence:.2f}")

        print(f"\n--- Relations ({len(p.relations)}) ---")
        for r in p.relations:
            print(f"  {r.source_id} --[{r.relation_type}]--> {r.target_id}")

        print(f"\n--- Sensitivity ({len(p.sensitivity_ratings)}) ---")
        for s in p.sensitivity_ratings:
            print(f"  {s.dimension}: {s.level} (confidence={s.confidence:.2f})")

        print(f"\n--- Policy Evaluation ---")
        engine = PolicyEngine()
        flags = engine.evaluate(p, region_codes=["DE", "GB"])
        for flag in flags:
            print(f"  [{flag.severity.value}] {flag.rule_id}: {flag.message}")
            if flag.region_codes:
                print(f"    Regions: {', '.join(flag.region_codes)}")

        print(f"\nTotal policy flags: {len(flags)}")
        print(f"Must block: {engine.must_block(flags)}")
        print(f"Must escalate: {engine.must_escalate(flags)}")


if __name__ == "__main__":
    asyncio.run(main())
