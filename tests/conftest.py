from __future__ import annotations

import pytest

from src.llm.candidate_generator import MockCandidateGenerator
from src.models.domain import TitleInput
from src.models.taxonomy import TaxonomyRegistry


@pytest.fixture
def taxonomy() -> TaxonomyRegistry:
    from config.settings import PROJECT_ROOT

    registry = TaxonomyRegistry()
    registry.load_from_yaml(PROJECT_ROOT / "config" / "taxonomy_v1.yaml")
    return registry


@pytest.fixture
def mock_llm() -> MockCandidateGenerator:
    return MockCandidateGenerator()


@pytest.fixture
def sample_title_input() -> TitleInput:
    return TitleInput(
        title_id="title_001",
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
        region_restrictions={"DE": {"min_age": 16}, "AU": {"classification": "MA15+"}},
    )
