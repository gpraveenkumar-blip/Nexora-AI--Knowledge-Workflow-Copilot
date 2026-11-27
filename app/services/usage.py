"""Usage accounting: the only place token counts and costs are written.

Every model call goes through :func:`record_usage`, whether it succeeded or not.
The Observability page aggregates these rows, so the numbers there are measured
rather than invented.  When a provider omits a usage block, the estimate is
flagged (``tokens_estimated``) and shown as an estimate in the UI.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.db.models import LLMUsage, User
from app.llm.schemas import Usage

logger = get_logger(__name__)


def record_usage(
    db: Session,
    *,
    usage: Usage | None,
    provider: str,
    model: str,
    operation: str,
    user: User | None = None,
    latency_ms: float = 0.0,
    status: str = "success",
    error_code: str = "",
    prompt_version: str = "",
    trace_id: str = "",
    commit: bool = True,
) -> LLMUsage:
    row = LLMUsage(
        user_id=user.id if user else None,
        organization_id=user.organization_id if user else None,
        provider=provider,
        model=model,
        operation=operation,
        input_tokens=(usage.input_tokens if usage else 0),
        output_tokens=(usage.output_tokens if usage else 0),
        cost_usd=(usage.cost_usd if usage else 0.0),
        latency_ms=latency_ms,
        status=status,
        error_code=error_code,
        tokens_estimated=bool(usage.estimated) if usage else False,
        prompt_version=prompt_version,
        trace_id=trace_id,
    )
    db.add(row)
    if commit:
        try:
            db.commit()
        except Exception as exc:
            db.rollback()
            logger.warning("Usage row could not be written: %s", exc)
    return row


def _window_start(days: int) -> datetime:
    return datetime.now(timezone.utc) - timedelta(days=days)


def usage_summary(db: Session, user: User | None = None, days: int = 30) -> dict:
    """Aggregate usage for one user (or the whole installation when ``user`` is None)."""
    query = select(
        func.count(LLMUsage.id),
        func.coalesce(func.sum(LLMUsage.input_tokens), 0),
        func.coalesce(func.sum(LLMUsage.output_tokens), 0),
        func.coalesce(func.sum(LLMUsage.cost_usd), 0.0),
        func.coalesce(func.avg(LLMUsage.latency_ms), 0.0),
        func.coalesce(func.sum(case((LLMUsage.status != "success", 1), else_=0)), 0),
        func.coalesce(func.sum(case((LLMUsage.tokens_estimated.is_(True), 1), else_=0)), 0),
    ).where(LLMUsage.created_at >= _window_start(days))
    if user is not None and not user.is_admin:
        query = query.where(LLMUsage.user_id == user.id)

    requests, input_tokens, output_tokens, cost, avg_latency, errors, estimated = db.execute(query).one()
    requests = int(requests or 0)
    return {
        "window_days": days,
        "requests": requests,
        "input_tokens": int(input_tokens or 0),
        "output_tokens": int(output_tokens or 0),
        "total_tokens": int((input_tokens or 0) + (output_tokens or 0)),
        "estimated_cost_usd": round(float(cost or 0.0), 6),
        "average_latency_ms": round(float(avg_latency or 0.0), 1),
        "errors": int(errors or 0),
        "error_rate": round(int(errors or 0) / requests, 4) if requests else 0.0,
        "estimated_token_rows": int(estimated or 0),
        "cost_note": (
            "Cost uses the published per-million prices in the provider registry. "
            "Providers without a listed price contribute 0 and are reported separately."
        ),
    }


def usage_by_provider(db: Session, user: User | None = None, days: int = 30) -> list[dict]:
    query = (
        select(
            LLMUsage.provider,
            LLMUsage.model,
            func.count(LLMUsage.id),
            func.coalesce(func.sum(LLMUsage.input_tokens), 0),
            func.coalesce(func.sum(LLMUsage.output_tokens), 0),
            func.coalesce(func.sum(LLMUsage.cost_usd), 0.0),
            func.coalesce(func.avg(LLMUsage.latency_ms), 0.0),
        )
        .where(LLMUsage.created_at >= _window_start(days))
        .group_by(LLMUsage.provider, LLMUsage.model)
        .order_by(func.count(LLMUsage.id).desc())
    )
    if user is not None and not user.is_admin:
        query = query.where(LLMUsage.user_id == user.id)
    return [
        {
            "provider": row[0] or "unknown",
            "model": row[1] or "",
            "requests": int(row[2]),
            "input_tokens": int(row[3]),
            "output_tokens": int(row[4]),
            "cost_usd": round(float(row[5]), 6),
            "average_latency_ms": round(float(row[6]), 1),
        }
        for row in db.execute(query).all()
    ]


def usage_timeline(db: Session, user: User | None = None, days: int = 14) -> list[dict]:
    """Daily series for the Observability chart."""
    start = _window_start(days)
    query = (
        select(LLMUsage.created_at, LLMUsage.input_tokens, LLMUsage.output_tokens,
               LLMUsage.cost_usd, LLMUsage.latency_ms, LLMUsage.status)
        .where(LLMUsage.created_at >= start)
        .order_by(LLMUsage.created_at)
    )
    if user is not None and not user.is_admin:
        query = query.where(LLMUsage.user_id == user.id)

    buckets: dict[str, dict] = {}
    for created_at, input_tokens, output_tokens, cost, latency, status in db.execute(query).all():
        key = created_at.date().isoformat()
        bucket = buckets.setdefault(key, {"date": key, "requests": 0, "input_tokens": 0,
                                          "output_tokens": 0, "cost_usd": 0.0,
                                          "latency_total": 0.0, "errors": 0})
        bucket["requests"] += 1
        bucket["input_tokens"] += int(input_tokens or 0)
        bucket["output_tokens"] += int(output_tokens or 0)
        bucket["cost_usd"] += float(cost or 0.0)
        bucket["latency_total"] += float(latency or 0.0)
        bucket["errors"] += 1 if status != "success" else 0

    series = []
    for key in sorted(buckets):
        bucket = buckets[key]
        requests = bucket["requests"] or 1
        series.append({
            "date": key,
            "requests": bucket["requests"],
            "input_tokens": bucket["input_tokens"],
            "output_tokens": bucket["output_tokens"],
            "cost_usd": round(bucket["cost_usd"], 6),
            "average_latency_ms": round(bucket["latency_total"] / requests, 1),
            "error_rate": round(bucket["errors"] / requests, 4),
        })
    return series


def recent_failures(db: Session, user: User | None = None, limit: int = 20) -> list[dict]:
    query = select(LLMUsage).where(LLMUsage.status != "success").order_by(LLMUsage.created_at.desc())
    if user is not None and not user.is_admin:
        query = query.where(LLMUsage.user_id == user.id)
    rows = db.execute(query.limit(limit)).scalars().all()
    return [
        {
            "provider": row.provider,
            "model": row.model,
            "operation": row.operation,
            "error_code": row.error_code,
            "latency_ms": round(row.latency_ms, 1),
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }
        for row in rows
    ]
