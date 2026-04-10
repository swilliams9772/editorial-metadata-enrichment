"""Core domain models for the editorial metadata enrichment pipeline.

These Pydantic models define the contract between pipeline stages, the review
system, policy engine, and the persistence layer.  Every model is immutable
once emitted by a pipeline stage — mutations happen through new versions.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------

class EnrichmentStatus(str, enum.Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    AWAITING_REVIEW = "awaiting_review"
    APPROVED = "approved"
    REJECTED = "rejected"
    ESCALATED = "escalated"
    FAILED = "failed"


class ReviewVerdict(str, enum.Enum):
    APPROVE = "approve"
    REJECT = "reject"
    EDIT = "edit"
    ESCALATE = "escalate"


class FieldConfidence(str, enum.Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"


class PolicySeverity(str, enum.Enum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"
    BLOCK = "block"


# ---------------------------------------------------------------------------
# Evidence & Provenance
# ---------------------------------------------------------------------------

class EvidenceSpan(BaseModel):
    """Points back to the source material that supports a metadata proposal."""
    source_type: str = Field(description="e.g. synopsis, subtitle, frame, script, catalog")
    source_id: str | None = None
    text: str | None = Field(default=None, description="Verbatim excerpt when textual")
    start_offset: int | None = None
    end_offset: int | None = None
    timestamp_ms: int | None = Field(default=None, description="For audio/video sources")
    frame_url: str | None = None
    confidence: float = Field(ge=0.0, le=1.0, default=1.0)


class Provenance(BaseModel):
    """Full lineage of how a metadata value was produced."""
    pipeline_stage: str
    model_id: str | None = None
    model_version: str | None = None
    prompt_hash: str | None = Field(default=None, description="Hash of the prompt template used")
    evidence: list[EvidenceSpan] = Field(default_factory=list)
    taxonomy_version: str | None = None
    created_at: datetime = Field(default_factory=datetime.utcnow)
    reasoning: str | None = Field(default=None, description="LLM chain-of-thought summary")


# ---------------------------------------------------------------------------
# Metadata Proposals
# ---------------------------------------------------------------------------

class ProposalField(BaseModel):
    """A single proposed metadata field with confidence and evidence."""
    field_name: str
    proposed_value: Any
    confidence: float = Field(ge=0.0, le=1.0)
    confidence_band: FieldConfidence = FieldConfidence.MEDIUM
    provenance: Provenance
    alternatives: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Ranked alternative values with their own confidence scores",
    )
    requires_review: bool = False
    review_reason: str | None = None


class SensitivityRating(BaseModel):
    dimension: str
    level: str
    confidence: float = Field(ge=0.0, le=1.0)
    evidence: list[EvidenceSpan] = Field(default_factory=list)


class PolicyFlag(BaseModel):
    """A flag raised by the policy engine about a metadata proposal."""
    flag_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    rule_id: str
    severity: PolicySeverity
    message: str
    affected_fields: list[str] = Field(default_factory=list)
    region_codes: list[str] = Field(
        default_factory=list,
        description="ISO 3166-1 alpha-2 codes where this flag applies; empty = global",
    )
    auto_resolved: bool = False
    resolution_note: str | None = None


# ---------------------------------------------------------------------------
# Entities & Relations
# ---------------------------------------------------------------------------

class Entity(BaseModel):
    entity_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    entity_type: str
    subtype: str | None = None
    name: str
    aliases: list[str] = Field(default_factory=list)
    external_ids: dict[str, str] = Field(
        default_factory=dict,
        description="Mappings to external IDs (e.g. wikidata, imdb, tmdb)",
    )
    confidence: float = Field(ge=0.0, le=1.0, default=1.0)
    provenance: Provenance | None = None


class Relation(BaseModel):
    relation_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    relation_type: str
    source_id: str
    target_id: str
    confidence: float = Field(ge=0.0, le=1.0, default=1.0)
    provenance: Provenance | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# Title & Input
# ---------------------------------------------------------------------------

class TitleInput(BaseModel):
    """Raw inputs fed into the enrichment pipeline for a single title."""
    title_id: str
    synopsis: str | None = None
    script_excerpt: str | None = None
    subtitle_text: str | None = None
    production_metadata: dict[str, Any] = Field(default_factory=dict)
    existing_catalog_tags: list[str] = Field(default_factory=list)
    region_restrictions: dict[str, Any] = Field(default_factory=dict)
    frame_urls: list[str] = Field(default_factory=list)
    audio_features: dict[str, Any] = Field(default_factory=dict)
    external_ids: dict[str, str] = Field(default_factory=dict)


class Title(BaseModel):
    """The canonical title record after enrichment and approval."""
    title_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: str
    original_language: str | None = None
    release_year: int | None = None
    content_type: str = Field(description="movie, series, episode, special, short")
    genres: list[str] = Field(default_factory=list)
    subgenres: list[str] = Field(default_factory=list)
    themes: list[str] = Field(default_factory=list)
    moods: list[str] = Field(default_factory=list)
    synopsis_short: str | None = None
    synopsis_long: str | None = None
    maturity_rating: str | None = None
    sensitivity_ratings: list[SensitivityRating] = Field(default_factory=list)
    entities: list[Entity] = Field(default_factory=list)
    relations: list[Relation] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)
    region_metadata: dict[str, dict[str, Any]] = Field(
        default_factory=dict,
        description="Region-specific overrides keyed by ISO country code",
    )
    enrichment_status: EnrichmentStatus = EnrichmentStatus.PENDING
    taxonomy_version: str | None = None
    last_enriched_at: datetime | None = None
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


# ---------------------------------------------------------------------------
# Pipeline Result
# ---------------------------------------------------------------------------

class MetadataProposal(BaseModel):
    """The aggregate output of the enrichment pipeline for one title."""
    proposal_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    title_id: str
    fields: list[ProposalField] = Field(default_factory=list)
    entities: list[Entity] = Field(default_factory=list)
    relations: list[Relation] = Field(default_factory=list)
    sensitivity_ratings: list[SensitivityRating] = Field(default_factory=list)
    policy_flags: list[PolicyFlag] = Field(default_factory=list)
    overall_confidence: float = Field(ge=0.0, le=1.0, default=0.0)
    requires_review: bool = True
    review_reasons: list[str] = Field(default_factory=list)
    taxonomy_version: str | None = None
    pipeline_version: str = "0.1.0"
    created_at: datetime = Field(default_factory=datetime.utcnow)


class PipelineResult(BaseModel):
    """Wrapper returned by the pipeline orchestrator."""
    request_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    title_id: str
    status: EnrichmentStatus
    proposal: MetadataProposal | None = None
    errors: list[str] = Field(default_factory=list)
    duration_ms: int = 0
    created_at: datetime = Field(default_factory=datetime.utcnow)


# ---------------------------------------------------------------------------
# Review
# ---------------------------------------------------------------------------

class ReviewDecision(BaseModel):
    """Captured decision from a human reviewer."""
    decision_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    proposal_id: str
    reviewer_id: str
    verdict: ReviewVerdict
    field_overrides: dict[str, Any] = Field(
        default_factory=dict,
        description="Reviewer corrections keyed by field_name",
    )
    notes: str | None = None
    escalation_reason: str | None = None
    time_spent_seconds: int | None = None
    created_at: datetime = Field(default_factory=datetime.utcnow)


# ---------------------------------------------------------------------------
# Enrichment Request (API-facing)
# ---------------------------------------------------------------------------

class EnrichmentRequest(BaseModel):
    """Request to enrich a title — the API entry point."""
    title_id: str
    title_name: str
    content_type: str = "movie"
    priority: int = Field(default=0, ge=0, le=10)
    force_reprocess: bool = False
    input_data: TitleInput | None = None
