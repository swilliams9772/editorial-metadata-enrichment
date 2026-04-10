"""Evaluation API — metrics and reporting."""

from __future__ import annotations

from fastapi import APIRouter

from src.evaluation.metrics import get_metrics_collector
from src.review.decision_logger import get_decision_log
from src.review.queue import get_review_queue

router = APIRouter(prefix="/api/evaluation", tags=["evaluation"])


@router.get("/metrics")
async def get_metrics() -> dict:
    collector = get_metrics_collector()
    return collector.compute()


@router.get("/dashboard")
async def get_dashboard_data() -> dict:
    collector = get_metrics_collector()
    decision_log = get_decision_log()
    review_queue = get_review_queue()

    return {
        "metrics": collector.compute(),
        "review_queue_stats": review_queue.stats,
        "decision_log": {
            "total_decisions": decision_log.total_decisions,
            "acceptance_rate": decision_log.acceptance_rate,
            "correction_rate": decision_log.correction_rate,
        },
    }
