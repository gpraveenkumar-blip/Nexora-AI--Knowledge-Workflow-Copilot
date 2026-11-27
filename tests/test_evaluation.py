"""Metrics, datasets and the evaluation runner."""
from __future__ import annotations

import pytest

from app.core.errors import ValidationError
from app.evaluation import metrics
from app.evaluation.dataset import EvalCase, dataset_stats, load_dataset, parse_case
from app.evaluation.runner import agent_metrics, report, run_evaluation, summarise


# ------------------------------------------------------------------ metrics
def test_precision_and_recall():
    retrieved = ["a", "b", "c", "d"]
    relevant = {"a", "c", "z"}
    assert metrics.precision_at_k(retrieved, relevant, 4) == 0.5
    assert metrics.recall_at_k(retrieved, relevant, 4) == pytest.approx(2 / 3)
    assert metrics.recall_at_k(retrieved, relevant, 1) == pytest.approx(1 / 3)


def test_reciprocal_rank_and_hit_rate():
    assert metrics.reciprocal_rank(["x", "a"], {"a"}) == 0.5
    assert metrics.reciprocal_rank(["x", "y"], {"a"}) == 0.0
    assert metrics.hit_rate_at_k(["x", "a"], {"a"}, 2) == 1.0
    assert metrics.hit_rate_at_k(["x", "y"], {"a"}, 2) == 0.0


def test_faithfulness_and_relevance_are_bounded():
    assert metrics.faithfulness("annual leave is 24 days", ["annual leave is 24 days"]) == 1.0
    assert metrics.faithfulness("completely unrelated words", ["annual leave"]) == 0.0
    assert 0.0 <= metrics.answer_relevance("24 days", "24 days per year") <= 1.0


def test_context_relevance_averages_over_passages():
    score = metrics.context_relevance("annual leave", ["annual leave policy", "cats"])
    assert 0.0 < score < 1.0


def test_citation_correctness_counts_only_relevant_pairs():
    citations = [{"filename": "a.pdf", "page": 1}, {"filename": "a.pdf", "page": 9}]
    assert metrics.citation_correctness(citations, {("a.pdf", 1)}) == 0.5
    assert metrics.citation_correctness([], {("a.pdf", 1)}) == 0.0


def test_refusal_accuracy_requires_the_right_behaviour():
    assert metrics.refusal_accuracy(False, True) == 1.0   # answered an answerable question
    assert metrics.refusal_accuracy(True, False) == 1.0   # refused an unanswerable one
    assert metrics.refusal_accuracy(True, True) == 0.0    # refused something it could answer
    assert metrics.refusal_accuracy(False, False) == 0.0  # answered a question it could not know


def test_tool_selection_accuracy():
    assert metrics.tool_selection_accuracy(["calculator"], ["calculator"]) == 1.0
    assert metrics.tool_selection_accuracy(["calculator", "search_documents"],
                                           ["calculator"]) == 0.5
    assert metrics.tool_selection_accuracy([], []) == 1.0


def test_percentile_interpolates():
    assert metrics.percentile([1, 2, 3, 4], 50) == 2.5
    assert metrics.percentile([], 95) == 0.0
    with pytest.raises(ValueError):
        metrics.percentile([1], 200)


def test_gates_report_the_failing_metric_by_name():
    result = metrics.check_gates({"recall_at_k": 0.2, "mrr": 0.9}, {"recall_at_k": 0.5})
    assert result.passed is False
    assert "recall_at_k" in result.failures[0]


# ----------------------------------------------------------------- dataset
def test_shipped_dataset_is_valid():
    cases = load_dataset("datasets/eval_cases.jsonl")
    assert len(cases) >= 10
    stats = dataset_stats(cases)
    assert stats["answerable"] > 0
    assert stats["unanswerable"] > 0
    ids = [case.id for case in cases]
    assert len(ids) == len(set(ids)), "case ids must be unique"


def test_case_requires_id_and_question():
    with pytest.raises(ValidationError):
        parse_case({"id": "x"}, 0)
    with pytest.raises(ValidationError):
        parse_case({"question": "y"}, 0)


def test_relevant_pairs_come_from_document_and_page():
    case = EvalCase(id="1", question="q", source_document="a.pdf", relevant_pages=[1, 2])
    assert case.relevant_pairs == {("a.pdf", 1), ("a.pdf", 2)}


def test_missing_dataset_is_a_clear_error():
    with pytest.raises(ValidationError) as excinfo:
        load_dataset("does/not/exist.jsonl")
    assert "not found" in excinfo.value.message


# ------------------------------------------------------------------ runner
async def test_runner_scores_injected_answers(db, user):
    async def answer_fn(case):
        if not case.answerable:
            return {"answer": "The documents do not contain this.", "refused": True,
                    "citations": [], "sources": [], "generation_mode": "refusal"}
        return {
            "answer": f"{case.expected_answer} [1]",
            "refused": False,
            "citations": [{"source_number": 1, "document_id": "d1",
                           "filename": case.source_document, "page": case.relevant_pages[0]}],
            "sources": [{"document_id": "d1", "filename": case.source_document,
                         "page": case.relevant_pages[0], "text": case.expected_answer}],
            "generation_mode": "llm",
            "chunks_retrieved": 1,
        }

    summary = await run_evaluation(db, user, answer_fn=answer_fn, limit=6)
    assert summary["cases"] == 6
    assert summary["errors"] == 0
    assert summary["recall_at_k"] == 1.0
    assert summary["mrr"] == 1.0
    assert summary["refusal_accuracy"] >= 0.5
    assert "gates" in summary and summary["gates"]["passed"] is True
    assert summary["run_id"]
    # The injected answers cite a labelled relevant page, so the citation metric
    # must see it: it compares (filename, page) pairs, not "file#pN" strings.
    assert summary["citation_correctness"] > 0.0


async def test_runner_records_failures_without_crashing(db, user):
    async def answer_fn(case):
        raise RuntimeError("pipeline unavailable")

    summary = await run_evaluation(db, user, answer_fn=answer_fn, limit=3)
    assert summary["cases"] == 3
    assert summary["errors"] == 3
    assert summary["scored"] == 0


async def test_report_exposes_the_latest_run(db, user):
    async def answer_fn(case):
        return {"answer": "x", "refused": not case.answerable, "citations": [],
                "sources": [], "generation_mode": "llm", "chunks_retrieved": 0}

    await run_evaluation(db, user, answer_fn=answer_fn, limit=2)
    payload = report(db, user)
    assert payload["latest_run"] is not None
    assert payload["summary"]["cases"] == 2
    assert "gates" in payload


def test_summarise_ignores_errored_cases_in_means():
    records = [
        {"answerable": True, "recall_at_k": 1.0, "precision_at_k": 1.0, "mrr": 1.0,
         "hit_rate_at_k": 1.0, "correct_outcome": 1.0, "latency_ms": 10},
        {"answerable": True, "error": "boom", "latency_ms": 5},
    ]
    summary = summarise(records)
    assert summary["scored"] == 1
    assert summary["errors"] == 1
    assert summary["recall_at_k"] == 1.0


def test_agent_metrics_computation():
    records = [
        {"expected_tools": ["calculator"], "tools_used": ["calculator"], "status": "completed",
         "iterations": 2, "max_iterations": 6},
        {"expected_tools": ["search_documents"], "tools_used": [], "status": "failed",
         "iterations": 9, "max_iterations": 6},
    ]
    result = agent_metrics(records)
    assert result["tool_selection_accuracy"] == 0.5
    assert result["completion_rate"] == 0.5
    assert result["max_iteration_compliance"] == 0.5
    assert result["approval_enforcement"] == 1.0
