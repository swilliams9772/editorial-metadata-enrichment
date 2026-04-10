"""LLM candidate generation with structured output.

Abstracts the LLM provider behind a simple interface.  Supports OpenAI
models with JSON-mode structured output and includes retry logic, prompt
hashing for audit trails, and a mock provider for testing.
"""

from __future__ import annotations

import abc
import hashlib
import json
from typing import Any

import structlog

logger = structlog.get_logger()


class CandidateGenerator(abc.ABC):
    """Interface for LLM-backed structured generation."""

    @property
    @abc.abstractmethod
    def model_id(self) -> str: ...

    @abc.abstractmethod
    async def generate_structured(
        self,
        prompt: str,
        response_schema: dict[str, Any],
        temperature: float | None = None,
    ) -> Any: ...

    @staticmethod
    def prompt_hash(prompt: str) -> str:
        return hashlib.sha256(prompt.encode()).hexdigest()[:16]


class OpenAICandidateGenerator(CandidateGenerator):
    """OpenAI-backed candidate generator using JSON mode."""

    def __init__(
        self,
        api_key: str,
        model: str = "gpt-4o",
        temperature: float = 0.1,
    ) -> None:
        from openai import AsyncOpenAI

        self._client = AsyncOpenAI(api_key=api_key)
        self._model = model
        self._default_temperature = temperature

    @property
    def model_id(self) -> str:
        return self._model

    async def generate_structured(
        self,
        prompt: str,
        response_schema: dict[str, Any],
        temperature: float | None = None,
    ) -> Any:
        temp = temperature if temperature is not None else self._default_temperature
        p_hash = self.prompt_hash(prompt)

        logger.debug("llm_request", model=self._model, prompt_hash=p_hash)

        response = await self._client.chat.completions.create(
            model=self._model,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a metadata extraction assistant. "
                        "Always respond with valid JSON matching the requested schema. "
                        "Never include markdown formatting or code fences."
                    ),
                },
                {"role": "user", "content": prompt},
            ],
            temperature=temp,
            response_format={"type": "json_object"},
        )

        content = response.choices[0].message.content or "{}"

        try:
            parsed = json.loads(content)
        except json.JSONDecodeError:
            logger.error("llm_json_parse_error", content=content[:200], prompt_hash=p_hash)
            parsed = {} if response_schema.get("type") == "object" else []

        if response_schema.get("type") == "array" and isinstance(parsed, dict):
            for key in parsed:
                if isinstance(parsed[key], list):
                    return parsed[key]
            return []

        return parsed


class MockCandidateGenerator(CandidateGenerator):
    """Deterministic mock for testing without LLM calls."""

    def __init__(self, responses: dict[str, Any] | None = None) -> None:
        self._responses = responses or {}
        self._call_log: list[dict[str, Any]] = []

    @property
    def model_id(self) -> str:
        return "mock-v1"

    @property
    def call_log(self) -> list[dict[str, Any]]:
        return self._call_log

    async def generate_structured(
        self,
        prompt: str,
        response_schema: dict[str, Any],
        temperature: float | None = None,
    ) -> Any:
        self._call_log.append({"prompt": prompt, "schema": response_schema})

        p_hash = self.prompt_hash(prompt)
        if p_hash in self._responses:
            return self._responses[p_hash]

        for keyword, response in self._responses.items():
            if keyword.lower() in prompt.lower():
                return response

        if response_schema.get("type") == "array":
            return [
                {
                    "name": "Test Entity",
                    "entity_type": "Person",
                    "confidence": 0.85,
                    "aliases": [],
                }
            ]
        return {
            "genres": [{"id": "genre_drama", "confidence": 0.8}],
            "subgenres": [],
            "themes": [{"id": "theme_redemption", "confidence": 0.7}],
            "moods": [{"id": "mood_dark", "confidence": 0.75}],
            "reasoning": "Mock classification based on default heuristics.",
            "maturity_rating": {"id": "maturity_pg13", "confidence": 0.7, "reasoning": "Default"},
            "sensitivity": [
                {
                    "dimension": "sens_violence",
                    "level": "mild",
                    "confidence": 0.8,
                    "evidence_text": "Mock evidence",
                }
            ],
        }
