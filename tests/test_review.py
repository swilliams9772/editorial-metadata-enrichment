"""Tests for review queue routing and decision logging."""

from __future__ import annotations

import pytest

from src.models.domain import (
    MetadataProposal,
    PolicyFlag,
    PolicySeverity,
    ProposalField,
    Provenance,
    ReviewDecision,
    ReviewVerdict,
    SensitivityRating,
)
from src.review.decision_logger import DecisionLog
from src.review.queue import InMemoryReviewQueue, ReviewPriority, ReviewQueue


def _proposal(**kwargs) -> MetadataProposal:
    defaults = {
        "title_id": "test_001",
        "overall_confidence": 0.75,
        "requires_review": True,
        "fields": [],
        "policy_flags": [],
    }
    defaults.update(kwargs)
    return MetadataProposal(**defaults)


def test_general_queue_routing():
    q = InMemoryReviewQueue()
    item = q.enqueue(_proposal())
    assert item.queue == ReviewQueue.GENERAL


def test_policy_queue_routing_on_critical_flag():
    q = InMemoryReviewQueue()
    proposal = _proposal(
        policy_flags=[
            PolicyFlag(rule_id="test", severity=PolicySeverity.CRITICAL, message="Critical issue")
        ]
    )
    item = q.enqueue(proposal)
    assert item.queue == ReviewQueue.POLICY
    assert item.priority in (ReviewPriority.URGENT, ReviewPriority.HIGH)


def test_sensitivity_queue_routing():
    q = InMemoryReviewQueue()
    proposal = _proposal(
        policy_flags=[
            PolicyFlag(rule_id="auto_sensitivity_violence", severity=PolicySeverity.WARNING, message="High violence")
        ]
    )
    item = q.enqueue(proposal)
    assert item.queue == ReviewQueue.SENSITIVITY


def test_auto_approve_routing():
    q = InMemoryReviewQueue()
    proposal = _proposal(requires_review=False, overall_confidence=0.95)
    item = q.enqueue(proposal)
    assert item.queue == ReviewQueue.AUTO_APPROVE


def test_queue_ordering():
    q = InMemoryReviewQueue()
    q.enqueue(_proposal(title_id="low", overall_confidence=0.9, requires_review=True))
    q.enqueue(_proposal(
        title_id="urgent",
        policy_flags=[PolicyFlag(rule_id="x", severity=PolicySeverity.BLOCK, message="block")],
    ))
    q.enqueue(_proposal(title_id="normal", overall_confidence=0.6, requires_review=True))

    items = q.get_queue()
    priorities = [i.priority for i in items]
    assert priorities[0] == ReviewPriority.URGENT


def test_queue_assignment():
    q = InMemoryReviewQueue()
    item = q.enqueue(_proposal())
    q.assign(item.proposal_id, "editor_01")
    updated = q.get_item(item.proposal_id)
    assert updated.assigned_to == "editor_01"
    assert updated.status == "in_review"


def test_decision_logging():
    log = DecisionLog()
    proposal = _proposal()
    decision = ReviewDecision(
        proposal_id=proposal.proposal_id,
        reviewer_id="editor_01",
        verdict=ReviewVerdict.APPROVE,
        time_spent_seconds=120,
    )
    log.record(decision, proposal)

    assert log.total_decisions == 1
    assert log.acceptance_rate == 1.0
    assert log.correction_rate == 0.0


def test_correction_rate():
    log = DecisionLog()
    proposal = _proposal()

    log.record(
        ReviewDecision(
            proposal_id=proposal.proposal_id,
            reviewer_id="ed1",
            verdict=ReviewVerdict.EDIT,
            field_overrides={"genres": ["genre_comedy"]},
        ),
        proposal,
    )
    log.record(
        ReviewDecision(
            proposal_id=proposal.proposal_id,
            reviewer_id="ed2",
            verdict=ReviewVerdict.APPROVE,
        ),
        proposal,
    )

    assert log.correction_rate == 0.5
    assert log.acceptance_rate == 0.5
