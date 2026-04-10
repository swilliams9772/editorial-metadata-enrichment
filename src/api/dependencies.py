"""Shared FastAPI dependencies for injection."""

from __future__ import annotations

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from config.settings import get_settings
from src.llm.candidate_generator import CandidateGenerator, MockCandidateGenerator, OpenAICandidateGenerator
from src.models.database import get_session
from src.models.taxonomy import get_taxonomy_registry
from src.pipeline.orchestrator import PipelineOrchestrator


async def get_db():
    async for session in get_session():
        yield session


def get_llm() -> CandidateGenerator:
    settings = get_settings()
    if settings.openai_api_key and settings.openai_api_key != "sk-...":
        return OpenAICandidateGenerator(
            api_key=settings.openai_api_key,
            model=settings.openai_model,
            temperature=settings.openai_temperature,
        )
    return MockCandidateGenerator()


def get_orchestrator() -> PipelineOrchestrator:
    llm = get_llm()
    taxonomy = get_taxonomy_registry().active
    return PipelineOrchestrator(llm=llm, taxonomy=taxonomy)
