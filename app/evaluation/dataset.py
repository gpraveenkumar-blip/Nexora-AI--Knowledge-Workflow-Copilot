"""Evaluation datasets: loading, validation, and the shipped seed set.

A case is a question with a known answer and the document/page that answers it.
Relevance is expressed as ``(filename, page)`` pairs rather than chunk ids,
because chunk ids change on every re-index while a page reference does not.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from app.core.config import settings
from app.core.errors import ValidationError

REQUIRED_FIELDS = ("id", "question")


@dataclass
class EvalCase:
    id: str
    question: str
    expected_answer: str = ""
    source_document: str = ""
    relevant_pages: list[int] = field(default_factory=list)
    answerable: bool = True
    expected_tools: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)

    @property
    def relevant_pairs(self) -> set[tuple[str, int]]:
        return {(self.source_document, page) for page in self.relevant_pages}

    def as_dict(self) -> dict:
        return {
            "id": self.id,
            "question": self.question,
            "expected_answer": self.expected_answer,
            "source_document": self.source_document,
            "relevant_pages": self.relevant_pages,
            "answerable": self.answerable,
            "expected_tools": self.expected_tools,
            "tags": self.tags,
        }


def parse_case(raw: dict, index: int) -> EvalCase:
    missing = [name for name in REQUIRED_FIELDS if not raw.get(name)]
    if missing:
        raise ValidationError(
            f"Evaluation case #{index + 1} is missing {', '.join(missing)}",
            details={"case_index": index, "missing": missing},
        )
    return EvalCase(
        id=str(raw["id"]),
        question=str(raw["question"]),
        expected_answer=str(raw.get("expected_answer", "")),
        source_document=str(raw.get("source_document", "")),
        relevant_pages=[int(page) for page in raw.get("relevant_pages", [])],
        answerable=bool(raw.get("answerable", True)),
        expected_tools=list(raw.get("expected_tools", [])),
        tags=list(raw.get("tags", [])),
    )


def load_dataset(path: str | Path | None = None) -> list[EvalCase]:
    """Read JSONL (one case per line) or a JSON array."""
    target = Path(path or settings.evaluation_dataset)
    if not target.is_absolute():
        target = settings.resolve(target)
    if not target.exists():
        raise ValidationError(
            f"Evaluation dataset not found at {target}. "
            "Ship one at datasets/eval_cases.jsonl or pass dataset_path.",
            details={"path": str(target)},
        )

    text = target.read_text(encoding="utf-8").strip()
    if not text:
        raise ValidationError(f"Evaluation dataset at {target} is empty")

    if text.startswith("["):
        rows = json.loads(text)
    else:
        rows = [json.loads(line) for line in text.splitlines() if line.strip()]
    if not rows:
        raise ValidationError(f"Evaluation dataset at {target} contains no cases")
    return [parse_case(row, index) for index, row in enumerate(rows)]


def dataset_stats(cases: list[EvalCase]) -> dict:
    return {
        "cases": len(cases),
        "answerable": sum(1 for case in cases if case.answerable),
        "unanswerable": sum(1 for case in cases if not case.answerable),
        "documents": sorted({case.source_document for case in cases if case.source_document}),
        "with_expected_tools": sum(1 for case in cases if case.expected_tools),
    }
