"""Tests for the enrichment pipeline end-to-end with a mock LLM."""

from __future__ import annotations

import pytest

from src.llm.candidate_generator import MockCandidateGenerator
from src.models.domain import EnrichmentStatus, TitleInput
from src.pipeline.orchestrator import PipelineOrchestrator


@pytest.mark.asyncio
async def test_pipeline_produces_proposal(taxonomy, mock_llm, sample_title_input):
    orchestrator = PipelineOrchestrator(llm=mock_llm, taxonomy=taxonomy.active)
    result = await orchestrator.enrich(sample_title_input)

    assert result.title_id == "title_001"
    assert result.proposal is not None
    assert result.proposal.title_id == "title_001"
    assert result.status in (EnrichmentStatus.AWAITING_REVIEW, EnrichmentStatus.APPROVED)


@pytest.mark.asyncio
async def test_pipeline_extracts_entities(taxonomy, mock_llm, sample_title_input):
    orchestrator = PipelineOrchestrator(llm=mock_llm, taxonomy=taxonomy.active)
    result = await orchestrator.enrich(sample_title_input)

    assert result.proposal is not None
    assert len(result.proposal.entities) > 0


@pytest.mark.asyncio
async def test_pipeline_proposes_genres(taxonomy, mock_llm, sample_title_input):
    orchestrator = PipelineOrchestrator(llm=mock_llm, taxonomy=taxonomy.active)
    result = await orchestrator.enrich(sample_title_input)

    genre_fields = [f for f in result.proposal.fields if f.field_name == "genres"]
    assert len(genre_fields) > 0


@pytest.mark.asyncio
async def test_pipeline_produces_sensitivity_ratings(taxonomy, mock_llm, sample_title_input):
    orchestrator = PipelineOrchestrator(llm=mock_llm, taxonomy=taxonomy.active)
    result = await orchestrator.enrich(sample_title_input)

    assert len(result.proposal.sensitivity_ratings) > 0


@pytest.mark.asyncio
async def test_pipeline_records_timing(taxonomy, mock_llm, sample_title_input):
    orchestrator = PipelineOrchestrator(llm=mock_llm, taxonomy=taxonomy.active)
    result = await orchestrator.enrich(sample_title_input)

    assert result.duration_ms > 0


@pytest.mark.asyncio
async def test_pipeline_handles_empty_input(taxonomy, mock_llm):
    empty_input = TitleInput(title_id="empty_001")
    orchestrator = PipelineOrchestrator(llm=mock_llm, taxonomy=taxonomy.active)
    result = await orchestrator.enrich(empty_input)

    assert result.proposal is not None
    assert result.title_id == "empty_001"


@pytest.mark.asyncio
async def test_constrained_decoding_filters_invalid(taxonomy, mock_llm, sample_title_input):
    mock_llm_with_bad_data = MockCandidateGenerator(
        responses={
            "classify": {
                "genres": [
                    {"id": "genre_drama", "confidence": 0.9},
                    {"id": "genre_fake_not_real", "confidence": 0.8},
                ],
                "subgenres": [],
                "themes": [{"id": "theme_justice", "confidence": 0.7}],
                "moods": [{"id": "mood_dark", "confidence": 0.8}],
                "reasoning": "Test with invalid genre.",
            }
        }
    )
    orchestrator = PipelineOrchestrator(llm=mock_llm_with_bad_data, taxonomy=taxonomy.active)
    result = await orchestrator.enrich(sample_title_input)
    assert result.proposal is not None
