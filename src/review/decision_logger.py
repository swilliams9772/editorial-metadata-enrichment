"""Decision logging — captures reviewer decisions as training data.

Every accept, reject, edit, and escalation is recorded with full context
so the system can learn from reviewer corrections over time.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import structlog

from src.models.domain import MetadataProposal, ReviewDecision, ReviewVerdict

logger = structlog.get_logger()


class DecisionLog:
    """In-memory decision log.  Production: append-only database table."""

    def __init__(self) -> None:
        self._decisions: list[ReviewDecision] = []

    def record(self, decision: ReviewDecision, proposal: MetadataProposal) -> None:
        self._decisions.append(decision)

        logger.info(
            "review_decision_recorded",
            decision_id=decision.decision_id,
            proposal_id=decision.proposal_id,
            verdict=decision.verdict.value,
            reviewer=decision.reviewer_id,
            num_overrides=len(decision.field_overrides),
            time_spent_s=decision.time_spent_seconds,
        )

    def get_decisions_for_proposal(self, proposal_id: str) -> list[ReviewDecision]:
        return [d for d in self._decisions if d.proposal_id == proposal_id]

    def get_decisions_by_reviewer(self, reviewer_id: str) -> list[ReviewDecision]:
        return [d for d in self._decisions if d.reviewer_id == reviewer_id]

    @property
    def acceptance_rate(self) -> float:
        if not self._decisions:
            return 0.0
        approved = sum(
            1 for d in self._decisions if d.verdict == ReviewVerdict.APPROVE
        )
        return approved / len(self._decisions)

    @property
    def correction_rate(self) -> float:
        if not self._decisions:
            return 0.0
        edited = sum(
            1 for d in self._decisions
            if d.verdict == ReviewVerdict.EDIT or len(d.field_overrides) > 0
        )
        return edited / len(self._decisions)

    def training_export(self) -> list[dict[str, Any]]:
        """Export decisions in a format suitable for model fine-tuning."""
        return [
            {
                "decision_id": d.decision_id,
                "proposal_id": d.proposal_id,
                "verdict": d.verdict.value,
                "field_overrides": d.field_overrides,
                "notes": d.notes,
                "created_at": d.created_at.isoformat(),
            }
            for d in self._decisions
        ]

    @property
    def total_decisions(self) -> int:
        return len(self._decisions)


_decision_log = DecisionLog()


def get_decision_log() -> DecisionLog:
    return _decision_log
