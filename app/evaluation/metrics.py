"""Evaluation metrics as pure functions.

Pure functions are the point: they can be unit-tested without a model, a database
or a network, and their definitions are readable by whoever reviews the numbers.
Every metric here is a standard definition — nothing is invented to look good.
"""
from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field


def precision_at_k(retrieved: Sequence[str], relevant: set[str], k: int = 5) -> float:
    top = list(retrieved)[:k]
    if not top:
        return 0.0
    return sum(1 for item in top if item in relevant) / len(top)


def recall_at_k(retrieved: Sequence[str], relevant: set[str], k: int = 5) -> float:
    if not relevant:
        return 0.0
    return sum(1 for item in list(retrieved)[:k] if item in relevant) / len(relevant)


def reciprocal_rank(retrieved: Sequence[str], relevant: set[str]) -> float:
    for rank, item in enumerate(retrieved, start=1):
        if item in relevant:
            return 1.0 / rank
    return 0.0


def hit_rate_at_k(retrieved: Sequence[str], relevant: set[str], k: int = 5) -> float:
    return 1.0 if any(item in relevant for item in list(retrieved)[:k]) else 0.0


def mean(values: Iterable[float]) -> float:
    items = list(values)
    return sum(items) / len(items) if items else 0.0


def ratio(numerator: int, denominator: int) -> float:
    return numerator / denominator if denominator else 0.0


def token_set(text: str) -> set[str]:
    from app.core.text import content_words

    return set(content_words(text or ""))


def answer_relevance(answer: str, expected: str) -> float:
    """Overlap between the answer and the expected answer.

    A cheap, deterministic proxy for relevance: it is reported as
    ``answer_relevance_overlap`` so nobody confuses it with an LLM judgement.
    """
    expected_terms = token_set(expected)
    if not expected_terms:
        return 0.0
    return len(expected_terms & token_set(answer)) / len(expected_terms)


def faithfulness(answer: str, evidence_texts: Sequence[str]) -> float:
    """Fraction of the answer's content terms that appear in the cited evidence."""
    answer_terms = token_set(answer)
    if not answer_terms:
        return 0.0
    evidence_terms: set[str] = set()
    for text in evidence_texts:
        evidence_terms |= token_set(text)
    return len(answer_terms & evidence_terms) / len(answer_terms)


def context_relevance(question: str, evidence_texts: Sequence[str]) -> float:
    """Mean lexical overlap between the question and each retrieved passage."""
    question_terms = token_set(question)
    if not question_terms or not evidence_texts:
        return 0.0
    scores = [len(question_terms & token_set(text)) / len(question_terms) for text in evidence_texts]
    return mean(scores)


def citation_correctness(citations: Sequence[dict], relevant_pairs: set[tuple[str, int]]) -> float:
    """Share of citations that point at a genuinely relevant document/page."""
    if not citations:
        return 0.0
    good = sum(
        1 for citation in citations
        if (str(citation.get("filename", "")), int(citation.get("page", 0))) in relevant_pairs
    )
    return good / len(citations)


def refusal_accuracy(refused: bool, answerable: bool) -> float:
    """1.0 when the system answered an answerable question, or refused an unanswerable one."""
    return 1.0 if bool(refused) == (not bool(answerable)) else 0.0


def tool_selection_accuracy(expected: Sequence[str], used: Sequence[str]) -> float:
    if not expected:
        return 1.0 if not used else 0.0
    return len(set(expected) & set(used)) / len(set(expected))


def percentile(values: Sequence[float], p: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return 0.0
    if not 0 <= p <= 100:
        raise ValueError("Percentile must be between 0 and 100")
    position = (len(ordered) - 1) * p / 100
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    fraction = position - lower
    return ordered[lower] * (1 - fraction) + ordered[upper] * fraction


@dataclass
class GateResult:
    passed: bool
    failures: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {"passed": self.passed, "failures": self.failures}


def check_gates(summary: dict, gates: dict[str, float]) -> GateResult:
    failures = [
        f"{metric} {summary.get(metric, 0.0):.3f} < required {threshold:.3f}"
        for metric, threshold in gates.items()
        if summary.get(metric, 0.0) < threshold
    ]
    return GateResult(passed=not failures, failures=failures)
