"""Citation parsing and validation.

A model that cites ``[7]`` when only four sources were supplied is not grounded.
This module checks every marker against the evidence that was actually sent, so
the UI can flag unsupported citations instead of displaying them as if they were
verified.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

MARKER = re.compile(r"\[(\d{1,3})\]")
PAGE_CLAIM = re.compile(r"\bpage\s+(\d{1,4})\b", re.IGNORECASE)


@dataclass
class CitationCheck:
    cited: list[int] = field(default_factory=list)
    invalid: list[int] = field(default_factory=list)
    sources_available: int = 0
    has_citation: bool = False
    claims_page_numbers: bool = False

    @property
    def valid(self) -> bool:
        return not self.invalid and (self.has_citation or self.sources_available == 0)

    def as_dict(self) -> dict:
        return {
            "cited": self.cited,
            "invalid": self.invalid,
            "sources_available": self.sources_available,
            "has_citation": self.has_citation,
            "valid": self.valid,
        }


def check_citations(answer: str, sources_available: int) -> CitationCheck:
    numbers: list[int] = []
    for match in MARKER.finditer(answer or ""):
        value = int(match.group(1))
        if value not in numbers:
            numbers.append(value)

    invalid = [number for number in numbers if number < 1 or number > sources_available]
    return CitationCheck(
        cited=[number for number in numbers if 1 <= number <= sources_available],
        invalid=invalid,
        sources_available=sources_available,
        has_citation=bool(numbers),
        claims_page_numbers=bool(PAGE_CLAIM.search(answer or "")),
    )


def used_citations(answer: str, citations: list[dict]) -> list[dict]:
    """Filter the citation list down to the sources the answer actually cited."""
    check = check_citations(answer, len(citations))
    if not check.cited:
        return []
    return [item for item in citations if item.get("source_number") in check.cited]


def strip_markers(text: str) -> str:
    """Remove citation markers, e.g. for plain-text export."""
    return MARKER.sub("", text or "").strip()


def verify_page_claims(answer: str, citations: list[dict]) -> list[int]:
    """Page numbers the answer mentions that no citation supports.

    Used by the evaluation harness: a model that writes "page 7" when no source
    has page 7 is fabricating a citation detail.
    """
    known_pages = {int(item.get("page", 0)) for item in citations}
    claimed = {int(match.group(1)) for match in PAGE_CLAIM.finditer(answer or "")}
    return sorted(claimed - known_pages)
