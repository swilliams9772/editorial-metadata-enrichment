"""Tests for the policy engine and regional rules."""

from __future__ import annotations

import pytest

from src.models.domain import (
    MetadataProposal,
    PolicySeverity,
    ProposalField,
    Provenance,
    SensitivityRating,
)
from src.policy.engine import PolicyEngine


def _make_proposal(**kwargs) -> MetadataProposal:
    defaults = {
        "title_id": "test_001",
        "fields": [],
        "sensitivity_ratings": [],
        "policy_flags": [],
    }
    defaults.update(kwargs)
    return MetadataProposal(**defaults)


def _field(name: str, value, confidence: float = 0.8) -> ProposalField:
    return ProposalField(
        field_name=name,
        proposed_value=value,
        confidence=confidence,
        provenance=Provenance(pipeline_stage="test"),
    )


def test_missing_sensitivity_rule():
    engine = PolicyEngine()
    proposal = _make_proposal(
        fields=[_field("genres", ["genre_drama"]), _field("maturity_rating", "maturity_pg13")],
        sensitivity_ratings=[],
    )
    flags = engine.evaluate(proposal)
    missing_flags = [f for f in flags if f.rule_id == "missing_sensitivity"]
    assert len(missing_flags) > 0
    assert missing_flags[0].severity == PolicySeverity.CRITICAL


def test_maturity_consistency_catches_mismatch():
    engine = PolicyEngine()
    proposal = _make_proposal(
        fields=[_field("genres", ["genre_drama"]), _field("maturity_rating", "maturity_g")],
        sensitivity_ratings=[
            SensitivityRating(dimension="sens_violence", level="strong", confidence=0.9),
            SensitivityRating(dimension="sens_language", level="moderate", confidence=0.8),
            SensitivityRating(dimension="sens_sexual_content", level="none", confidence=0.9),
        ],
    )
    flags = engine.evaluate(proposal)
    consistency_flags = [f for f in flags if f.rule_id == "maturity_consistency"]
    assert len(consistency_flags) > 0


def test_minimum_metadata_rule():
    engine = PolicyEngine()
    proposal = _make_proposal(fields=[])
    flags = engine.evaluate(proposal)
    min_flags = [f for f in flags if f.rule_id == "minimum_metadata"]
    assert len(min_flags) > 0


def test_regional_rules_germany():
    engine = PolicyEngine()
    proposal = _make_proposal(
        fields=[_field("genres", ["genre_drama"]), _field("maturity_rating", "maturity_pg")],
        sensitivity_ratings=[
            SensitivityRating(dimension="sens_violence", level="moderate", confidence=0.8),
            SensitivityRating(dimension="sens_language", level="mild", confidence=0.9),
            SensitivityRating(dimension="sens_sexual_content", level="none", confidence=0.9),
        ],
    )
    flags = engine.evaluate(proposal, region_codes=["DE"])
    de_flags = [f for f in flags if f.region_codes and "DE" in f.region_codes]
    assert len(de_flags) > 0


def test_no_flags_for_complete_proposal():
    engine = PolicyEngine()
    proposal = _make_proposal(
        fields=[_field("genres", ["genre_drama"]), _field("maturity_rating", "maturity_r")],
        sensitivity_ratings=[
            SensitivityRating(dimension="sens_violence", level="strong", confidence=0.9),
            SensitivityRating(dimension="sens_language", level="moderate", confidence=0.9),
            SensitivityRating(dimension="sens_sexual_content", level="mild", confidence=0.9),
        ],
    )
    flags = engine.evaluate(proposal)
    critical_or_block = [
        f for f in flags
        if f.severity in (PolicySeverity.CRITICAL, PolicySeverity.BLOCK)
    ]
    assert len(critical_or_block) == 0


def test_must_block():
    engine = PolicyEngine()
    from src.models.domain import PolicyFlag

    flags = [PolicyFlag(rule_id="test", severity=PolicySeverity.BLOCK, message="test")]
    assert engine.must_block(flags)
    assert not engine.must_block([])
