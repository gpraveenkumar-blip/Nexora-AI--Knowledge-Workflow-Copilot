"""Chunking.

Rules that matter for citations:

* a chunk never spans two pages, so the page number attached to it is always the
  page the text actually came from;
* chunk boundaries prefer sentence ends, so a quoted sentence is not cut in half;
* overlap is measured in words and is always smaller than the chunk size
  (enforced by configuration validation).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from app.core.text import clean_text
from app.core.text import words as split_words

_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
_PARAGRAPH = re.compile(r"\n\s*\n")


@dataclass
class Chunk:
    text: str
    page: int
    index: int
    token_count: int

    def as_dict(self) -> dict:
        return {"text": self.text, "page": self.page,
                "chunk_index": self.index, "token_count": self.token_count}


def _split_long_paragraph(paragraph: str, size: int) -> list[str]:
    """Break a paragraph into <= size-word pieces on sentence boundaries."""
    sentences = _SENTENCE_END.split(paragraph)
    pieces: list[str] = []
    buffer: list[str] = []
    count = 0
    for sentence in sentences:
        length = len(split_words(sentence))
        if count + length > size and buffer:
            pieces.append(" ".join(buffer).strip())
            buffer, count = [], 0
        if length > size:
            # A single enormous sentence: fall back to a hard word split.
            tokens = sentence.split()
            for start in range(0, len(tokens), size):
                pieces.append(" ".join(tokens[start:start + size]))
            continue
        buffer.append(sentence)
        count += length
    if buffer:
        pieces.append(" ".join(buffer).strip())
    return [piece for piece in pieces if piece]


def chunk_page(text: str, page_number: int, size: int = 220, overlap: int = 40,
               start_index: int = 0) -> list[Chunk]:
    """Split one page's text into overlapping chunks."""
    cleaned = clean_text(text)
    if not cleaned:
        return []
    if overlap >= size:
        raise ValueError("overlap must be smaller than size")

    paragraphs = [p.strip() for p in _PARAGRAPH.split(cleaned) if p.strip()]
    if not paragraphs:
        paragraphs = [cleaned]

    units: list[str] = []
    for paragraph in paragraphs:
        if len(split_words(paragraph)) > size:
            units.extend(_split_long_paragraph(paragraph, size))
        else:
            units.append(paragraph)

    chunks: list[Chunk] = []
    buffer: list[str] = []
    buffer_words = 0

    def flush() -> None:
        nonlocal buffer, buffer_words
        if not buffer:
            return
        body = "\n\n".join(buffer).strip()
        if body:
            chunks.append(
                Chunk(
                    text=body,
                    page=page_number,
                    index=start_index + len(chunks),
                    token_count=max(1, len(body) // 4),
                )
            )
        # Keep the tail as overlap for the next chunk.
        if overlap and buffer:
            tail_words: list[str] = []
            for unit in reversed(buffer):
                tail_words = unit.split() + tail_words
                if len(tail_words) >= overlap:
                    break
            buffer = [" ".join(tail_words[-overlap:])] if tail_words else []
            buffer_words = len(buffer[0].split()) if buffer else 0
        else:
            buffer, buffer_words = [], 0

    for unit in units:
        unit_words = len(split_words(unit))
        if buffer_words + unit_words > size and buffer:
            flush()
        buffer.append(unit)
        buffer_words += unit_words

    if buffer:
        body = "\n\n".join(buffer).strip()
        if body and (not chunks or chunks[-1].text != body):
            chunks.append(
                Chunk(text=body, page=page_number, index=start_index + len(chunks),
                      token_count=max(1, len(body) // 4))
            )
    return chunks


def chunk_document(pages: list[dict], size: int = 220, overlap: int = 40) -> list[Chunk]:
    """``pages`` is a list of ``{"page": int, "text": str}``."""
    output: list[Chunk] = []
    for page in pages:
        produced = chunk_page(
            page.get("text", ""),
            page_number=int(page.get("page", 1)),
            size=size,
            overlap=overlap,
            start_index=len(output),
        )
        output.extend(produced)
    return output
