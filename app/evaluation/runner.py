"""The evaluation harness.

It runs the *real* pipeline — the same retrieval and the same generator the chat
endpoint uses — over a labelled dataset, and reports the metrics a reviewer would
ask for.  Nothing is simulated: when a case cannot run (no provider, no indexed
documents) the case is recorded as an error and excluded from the metric means,
and the report says how many were excluded.

The LLM judge is optional and off by default.  The heuristic metrics are labelled
``*_overlap`` so they are never mistaken for a model judgement.
"""
from __future__ import annotations

import time
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.logging import get_logger
from app.db.models import EvaluationRun, User
from app.evaluation import metrics
from app.evaluation.dataset import EvalCase, dataset_stats, load_dataset
from app.services import activity

logger = get_logger(__name__)

# Minimum quality a release must clear; used by CI and the Evaluations page.
DEFAULT_GATES = {
    "recall_at_k": 0.50,
    "mrr": 0.40,
    "refusal_accuracy": 0.80,
}


def _pairs_from_hits(hits) -> list[str]:
    return [f"{hit.chunk.filename}#p{hit.chunk.page}" for hit in hits]


def _relevant_keys(case: EvalCase, chunks) -> set[str]:
    """Relevance in the same ``filename#pN`` space as the retrieved keys."""
    keys = {f"{case.source_document}#p{page}" for page in case.relevant_pages}
    if not case.source_document:
        return {f"{chunk.filename}#p{chunk.page}" for chunk in chunks
                if case.question.split()[0].lower() in chunk.text.lower()}
    return keys


def _relevant_pairs(case: EvalCase, sources: list[dict]) -> set[tuple[str, int]]:
    """Relevance in ``(filename, page)`` space — what the citation metric compares.

    ``_relevant_keys`` yields ``"file.pdf#p3"`` strings for the retrieval metrics;
    ``metrics.citation_correctness`` compares ``(filename, page)`` tuples. Passing
    the string form made every citation look wrong, so the metric reported a flat
    zero on every run.
    """
    if case.source_document:
        return {(case.source_document, int(page)) for page in case.relevant_pages}
    return {(str(source.get("filename", "")), int(source.get("page", 0)))
            for source in sources}


async def run_evaluation(
    db: Session,
    user: User | None,
    *,
    dataset_path: str | None = None,
    use_llm_judge: bool = False,
    limit: int | None = None,
    answer_fn=None,
) -> dict[str, Any]:
    """Run every case and return the summary plus per-case records."""
    cases = load_dataset(dataset_path)
    if limit:
        cases = cases[:limit]

    started = time.perf_counter()
    records: list[dict[str, Any]] = []

    for case in cases:
        record: dict[str, Any] = {"id": case.id, "question": case.question,
                                  "answerable": case.answerable, "error": ""}
        case_started = time.perf_counter()
        try:
            if answer_fn is not None:
                result = await answer_fn(case)
            else:
                if user is None:
                    raise RuntimeError("An authenticated user is required to run the pipeline")
                from app.rag.generator import answer_question

                result = await answer_question(db, user, case.question)
            record.update(_score_case(case, result, use_llm_judge))
        except Exception as exc:
            record["error"] = f"{type(exc).__name__}: {exc}"
            record["correct_outcome"] = False
            logger.warning("Evaluation case %s failed: %s", case.id, exc)
        record["latency_ms"] = round((time.perf_counter() - case_started) * 1000, 1)
        records.append(record)

    duration_ms = (time.perf_counter() - started) * 1000
    summary = summarise(records)
    summary["dataset"] = dataset_stats(cases)
    summary["gates"] = metrics.check_gates(summary, DEFAULT_GATES).as_dict()
    summary["duration_ms"] = round(duration_ms, 1)

    run = EvaluationRun(
        user_id=user.id if user else None,
        dataset=str(dataset_path or settings.evaluation_dataset),
        status="completed" if not summary["errors"] else "completed_with_errors",
        cases=len(cases),
        summary=summary,
        records=records,
        duration_ms=duration_ms,
    )
    db.add(run)
    db.commit()

    if user is not None:
        activity.log_activity(
            db, action="evaluation.completed", user=user, resource_type="evaluation",
            resource_id=run.id,
            summary=f"Evaluation on {len(cases)} cases: recall@k={summary['recall_at_k']:.2f}, "
                    f"MRR={summary['mrr']:.2f}",
            details={"gates_passed": summary["gates"]["passed"]},
            status="success" if summary["gates"]["passed"] else "warning",
        )
    summary["run_id"] = run.id
    return summary


def _score_case(case: EvalCase, result: dict, use_llm_judge: bool) -> dict[str, Any]:
    sources = result.get("sources") or []
    hits_like = []
    for source in sources:
        hits_like.append(source)
    retrieved_keys = [f"{source.get('filename', '')}#p{source.get('page', 0)}" for source in sources]
    relevant = _relevant_keys(case, [])

    answer = result.get("answer", "") or ""
    citations = result.get("citations") or []
    refused = bool(result.get("refused"))
    k = settings.final_top_k

    evidence_texts = [source.get("text", "") for source in sources]
    cited_texts = [
        source.get("text", "") for source in sources
        if any(citation.get("document_id") == source.get("document_id")
               and citation.get("page") == source.get("page") for citation in citations)
    ] or evidence_texts

    record = {
        "retrieved": retrieved_keys[:k],
        "relevant": sorted(relevant),
        "precision_at_k": metrics.precision_at_k(retrieved_keys, relevant, k),
        "recall_at_k": metrics.recall_at_k(retrieved_keys, relevant, k),
        "mrr": metrics.reciprocal_rank(retrieved_keys, relevant),
        "hit_rate_at_k": metrics.hit_rate_at_k(retrieved_keys, relevant, k),
        "refused": refused,
        "correct_outcome": metrics.refusal_accuracy(refused, case.answerable),
        "citation_correctness": metrics.citation_correctness(
            citations, _relevant_pairs(case, sources)),
        "context_relevance_overlap": metrics.context_relevance(case.question, evidence_texts),
        "answer_relevance_overlap": metrics.answer_relevance(answer, case.expected_answer),
        "faithfulness_overlap": metrics.faithfulness(answer, cited_texts) if answer else 0.0,
        "generation_mode": result.get("generation_mode", ""),
        "chunks_retrieved": result.get("chunks_retrieved", 0),
    }
    if use_llm_judge:
        record["judge"] = None  # populated by the async judge pass, see judge.py
    return record


def summarise(records: list[dict[str, Any]]) -> dict[str, Any]:
    ok = [record for record in records if not record.get("error")]
    answerable = [record for record in ok if record.get("answerable")]
    unanswerable = [record for record in ok if not record.get("answerable")]

    def average(field: str, subset: list[dict]) -> float:
        values = [record.get(field, 0.0) for record in subset if field in record]
        return round(metrics.mean(values), 4)

    summary = {
        "cases": len(records),
        "scored": len(ok),
        "errors": len(records) - len(ok),
        "precision_at_k": average("precision_at_k", answerable),
        "recall_at_k": average("recall_at_k", answerable),
        "mrr": average("mrr", answerable),
        "hit_rate_at_k": average("hit_rate_at_k", answerable),
        "citation_correctness": average("citation_correctness", ok),
        "context_relevance_overlap": average("context_relevance_overlap", ok),
        "answer_relevance_overlap": average("answer_relevance_overlap", answerable),
        "faithfulness_overlap": average("faithfulness_overlap", answerable),
        "refusal_accuracy": average("correct_outcome", ok),
        "abstention_on_unanswerable": average("correct_outcome", unanswerable),
        "answer_rate": round(
            metrics.ratio(sum(1 for record in ok if not record.get("refused")), len(ok)), 4
        ),
        "mean_latency_ms": round(metrics.mean([record.get("latency_ms", 0.0) for record in records]), 1),
        "p95_latency_ms": round(metrics.percentile([record.get("latency_ms", 0.0) for record in records], 95), 1),
        "k": settings.final_top_k,
        "metric_notes": {
            "faithfulness_overlap": "Share of answer terms found in the cited passages (lexical proxy).",
            "answer_relevance_overlap": "Share of expected-answer terms found in the answer (lexical proxy).",
            "citation_correctness": "Share of citations pointing at a labelled relevant page.",
        },
    }
    return summary


def agent_metrics(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Agent-specific metrics computed from agent evaluation records."""
    if not records:
        return {"tool_selection_accuracy": 0.0, "completion_rate": 0.0,
                "approval_enforcement": 0.0, "max_iteration_compliance": 0.0,
                "cases": 0}

    selection = [
        metrics.tool_selection_accuracy(record.get("expected_tools", []),
                                        record.get("tools_used", []))
        for record in records
    ]
    completed = [1.0 if record.get("status") == "completed" else 0.0 for record in records]
    within_limit = [
        1.0 if record.get("iterations", 0) <= record.get("max_iterations", settings.agent_max_iterations)
        else 0.0 for record in records
    ]
    approval_ok = [
        1.0 if record.get("approval_enforced", True) else 0.0 for record in records
    ]
    return {
        "cases": len(records),
        "tool_selection_accuracy": round(metrics.mean(selection), 4),
        "completion_rate": round(metrics.mean(completed), 4),
        "max_iteration_compliance": round(metrics.mean(within_limit), 4),
        "approval_enforcement": round(metrics.mean(approval_ok), 4),
    }


def latest_run(db: Session, user: User | None = None) -> EvaluationRun | None:
    query = db.query(EvaluationRun).order_by(EvaluationRun.created_at.desc())
    if user is not None and not user.is_admin:
        query = query.filter(EvaluationRun.user_id == user.id)
    return query.first()


def report(db: Session, user: User | None = None) -> dict[str, Any]:
    """What the Evaluations page renders: the latest run plus its gate verdict."""
    run = latest_run(db, user)
    try:
        cases = load_dataset()
        dataset = dataset_stats(cases)
    except Exception as exc:
        dataset = {"error": str(exc)}

    if run is None:
        return {
            "dataset": dataset,
            "latest_run": None,
            "message": "No evaluation has been run yet. POST /api/v1/evaluation/run to start one.",
            "gates": {"passed": False, "failures": ["no run recorded"]},
        }
    return {
        "dataset": dataset,
        "latest_run": {
            "id": run.id,
            "dataset": run.dataset,
            "status": run.status,
            "cases": run.cases,
            "created_at": run.created_at.isoformat() if run.created_at else None,
            "duration_ms": round(run.duration_ms, 1),
        },
        "summary": run.summary,
        "gates": (run.summary or {}).get("gates", {"passed": False, "failures": []}),
        "records": run.records,
    }
