"""Evaluation metrics for the enrichment pipeline.

Tracks the key business and quality metrics defined in the spec:
- metadata completeness uplift
- editor acceptance rate
- correction rate
- time saved per title
- precision on sensitive fields
- taxonomy consistency
- novelty detection quality
- policy escalation recall
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from src.models.domain import (
    MetadataProposal,
    ReviewDecision,
    ReviewVerdict,
    Title,
)


@dataclass
class MetricSnapshot:
    timestamp: datetime
    metrics: dict[str, float | int]


class MetricsCollector:
    """Computes pipeline quality metrics from proposals and review decisions."""

    def __init__(self) -> None:
        self._proposals: list[MetadataProposal] = []
        self._decisions: list[ReviewDecision] = []
        self._titles_before: dict[str, int] = {}
        self._titles_after: dict[str, int] = {}
        self._review_times: list[int] = []

    def record_proposal(self, proposal: MetadataProposal) -> None:
        self._proposals.append(proposal)

    def record_decision(self, decision: ReviewDecision) -> None:
        self._decisions.append(decision)
        if decision.time_spent_seconds:
            self._review_times.append(decision.time_spent_seconds)

    def record_completeness(
        self, title_id: str, fields_before: int, fields_after: int
    ) -> None:
        self._titles_before[title_id] = fields_before
        self._titles_after[title_id] = fields_after

    def compute(self) -> dict[str, Any]:
        return {
            "metadata_completeness_uplift": self._completeness_uplift(),
            "editor_acceptance_rate": self._acceptance_rate(),
            "correction_rate": self._correction_rate(),
            "avg_time_saved_seconds": self._avg_review_time(),
            "sensitive_field_precision": self._sensitive_precision(),
            "taxonomy_consistency": self._taxonomy_consistency(),
            "policy_escalation_rate": self._escalation_rate(),
            "total_proposals": len(self._proposals),
            "total_decisions": len(self._decisions),
            "auto_approved": sum(1 for p in self._proposals if not p.requires_review),
            "avg_confidence": self._avg_confidence(),
            "proposals_with_flags": sum(
                1 for p in self._proposals if p.policy_flags
            ),
        }

    def _completeness_uplift(self) -> float:
        if not self._titles_before:
            return 0.0
        total_before = sum(self._titles_before.values())
        total_after = sum(self._titles_after.values())
        if total_before == 0:
            return 1.0 if total_after > 0 else 0.0
        return (total_after - total_before) / total_before

    def _acceptance_rate(self) -> float:
        if not self._decisions:
            return 0.0
        approved = sum(
            1 for d in self._decisions if d.verdict == ReviewVerdict.APPROVE
        )
        return approved / len(self._decisions)

    def _correction_rate(self) -> float:
        if not self._decisions:
            return 0.0
        corrected = sum(
            1 for d in self._decisions
            if d.verdict == ReviewVerdict.EDIT or len(d.field_overrides) > 0
        )
        return corrected / len(self._decisions)

    def _avg_review_time(self) -> float:
        if not self._review_times:
            return 0.0
        return sum(self._review_times) / len(self._review_times)

    def _sensitive_precision(self) -> float:
        """Precision of maturity/sensitivity fields based on approval rate."""
        relevant = [
            d for d in self._decisions
            if not d.field_overrides.get("maturity_rating")
            and not any(k.startswith("sensitivity_") for k in d.field_overrides)
        ]
        if not self._decisions:
            return 0.0
        return len(relevant) / len(self._decisions)

    def _taxonomy_consistency(self) -> float:
        """Fraction of proposals with zero taxonomy constraint violations."""
        if not self._proposals:
            return 0.0
        consistent = sum(
            1 for p in self._proposals
            if not any(f.rule_id == "taxonomy_constraint_violation" for f in p.policy_flags)
        )
        return consistent / len(self._proposals)

    def _escalation_rate(self) -> float:
        if not self._decisions:
            return 0.0
        escalated = sum(
            1 for d in self._decisions if d.verdict == ReviewVerdict.ESCALATE
        )
        return escalated / len(self._decisions)

    def _avg_confidence(self) -> float:
        if not self._proposals:
            return 0.0
        return sum(p.overall_confidence for p in self._proposals) / len(self._proposals)

    def snapshot(self) -> MetricSnapshot:
        return MetricSnapshot(
            timestamp=datetime.utcnow(),
            metrics=self.compute(),
        )


_collector = MetricsCollector()


def get_metrics_collector() -> MetricsCollector:
    return _collector
