"""Review queue management.

Routes proposals to the appropriate review queue based on policy flags,
confidence scores, and content sensitivity.  Tracks SLA deadlines and
supports priority ordering.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

import structlog

from config.settings import get_settings
from src.models.domain import (
    EnrichmentStatus,
    MetadataProposal,
    PolicyFlag,
    PolicySeverity,
)

logger = structlog.get_logger()


class ReviewPriority(str, enum.Enum):
    URGENT = "urgent"
    HIGH = "high"
    NORMAL = "normal"
    LOW = "low"


class ReviewQueue(str, enum.Enum):
    POLICY = "policy"
    SENSITIVITY = "sensitivity"
    GENERAL = "general"
    AUTO_APPROVE = "auto_approve"


@dataclass
class ReviewItem:
    proposal_id: str
    title_id: str
    queue: ReviewQueue
    priority: ReviewPriority
    overall_confidence: float
    review_reasons: list[str]
    policy_flag_count: int
    has_blocking_flags: bool
    sla_deadline: datetime
    created_at: datetime = field(default_factory=datetime.utcnow)
    assigned_to: str | None = None
    status: str = "pending"


class ReviewRouter:
    """Decides which queue and priority a proposal should be routed to."""

    def route(self, proposal: MetadataProposal) -> ReviewItem:
        settings = get_settings()

        queue = self._select_queue(proposal)
        priority = self._select_priority(proposal, queue)
        sla_hours = self._sla_hours(priority, settings.review_sla_hours)

        item = ReviewItem(
            proposal_id=proposal.proposal_id,
            title_id=proposal.title_id,
            queue=queue,
            priority=priority,
            overall_confidence=proposal.overall_confidence,
            review_reasons=proposal.review_reasons,
            policy_flag_count=len(proposal.policy_flags),
            has_blocking_flags=any(
                f.severity == PolicySeverity.BLOCK for f in proposal.policy_flags
            ),
            sla_deadline=datetime.utcnow() + timedelta(hours=sla_hours),
        )

        logger.info(
            "review_routed",
            proposal_id=proposal.proposal_id,
            queue=queue.value,
            priority=priority.value,
            sla_hours=sla_hours,
        )

        return item

    def _select_queue(self, proposal: MetadataProposal) -> ReviewQueue:
        if not proposal.requires_review:
            return ReviewQueue.AUTO_APPROVE

        has_blocking = any(
            f.severity == PolicySeverity.BLOCK for f in proposal.policy_flags
        )
        has_critical = any(
            f.severity == PolicySeverity.CRITICAL for f in proposal.policy_flags
        )

        if has_blocking or has_critical:
            return ReviewQueue.POLICY

        sensitivity_flags = any(
            f.rule_id.startswith("auto_sensitivity") for f in proposal.policy_flags
        )
        if sensitivity_flags:
            return ReviewQueue.SENSITIVITY

        return ReviewQueue.GENERAL

    def _select_priority(
        self, proposal: MetadataProposal, queue: ReviewQueue
    ) -> ReviewPriority:
        if queue == ReviewQueue.POLICY:
            if any(f.severity == PolicySeverity.BLOCK for f in proposal.policy_flags):
                return ReviewPriority.URGENT
            return ReviewPriority.HIGH

        if queue == ReviewQueue.SENSITIVITY:
            return ReviewPriority.HIGH

        if proposal.overall_confidence < 0.5:
            return ReviewPriority.HIGH
        if proposal.overall_confidence < 0.7:
            return ReviewPriority.NORMAL
        return ReviewPriority.LOW

    def _sla_hours(self, priority: ReviewPriority, base_sla: int) -> int:
        multipliers = {
            ReviewPriority.URGENT: 0.25,
            ReviewPriority.HIGH: 0.5,
            ReviewPriority.NORMAL: 1.0,
            ReviewPriority.LOW: 2.0,
        }
        return int(base_sla * multipliers.get(priority, 1.0))


class InMemoryReviewQueue:
    """In-memory review queue for development.  Production would use a
    persistent queue (Redis, SQS, database-backed)."""

    def __init__(self) -> None:
        self._items: dict[str, ReviewItem] = {}
        self._router = ReviewRouter()

    def enqueue(self, proposal: MetadataProposal) -> ReviewItem:
        item = self._router.route(proposal)
        self._items[item.proposal_id] = item
        return item

    def get_queue(
        self,
        queue: ReviewQueue | None = None,
        status: str = "pending",
        limit: int = 50,
    ) -> list[ReviewItem]:
        items = list(self._items.values())
        if queue:
            items = [i for i in items if i.queue == queue]
        items = [i for i in items if i.status == status]

        priority_order = {
            ReviewPriority.URGENT: 0,
            ReviewPriority.HIGH: 1,
            ReviewPriority.NORMAL: 2,
            ReviewPriority.LOW: 3,
        }
        items.sort(key=lambda i: (priority_order.get(i.priority, 99), i.created_at))
        return items[:limit]

    def assign(self, proposal_id: str, reviewer_id: str) -> ReviewItem | None:
        item = self._items.get(proposal_id)
        if item:
            item.assigned_to = reviewer_id
            item.status = "in_review"
        return item

    def complete(self, proposal_id: str) -> ReviewItem | None:
        item = self._items.get(proposal_id)
        if item:
            item.status = "completed"
        return item

    def get_item(self, proposal_id: str) -> ReviewItem | None:
        return self._items.get(proposal_id)

    @property
    def stats(self) -> dict[str, Any]:
        items = list(self._items.values())
        return {
            "total": len(items),
            "pending": sum(1 for i in items if i.status == "pending"),
            "in_review": sum(1 for i in items if i.status == "in_review"),
            "completed": sum(1 for i in items if i.status == "completed"),
            "by_queue": {
                q.value: sum(1 for i in items if i.queue == q)
                for q in ReviewQueue
            },
            "by_priority": {
                p.value: sum(1 for i in items if i.priority == p)
                for p in ReviewPriority
            },
            "overdue": sum(
                1 for i in items
                if i.status == "pending" and i.sla_deadline < datetime.utcnow()
            ),
        }


_queue = InMemoryReviewQueue()


def get_review_queue() -> InMemoryReviewQueue:
    return _queue
