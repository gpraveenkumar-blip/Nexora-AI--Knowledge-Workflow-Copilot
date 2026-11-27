"""Word-level helpers shared by the embedder, BM25 and the refusal guard."""
from __future__ import annotations

import re
import unicodedata

STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "being", "of", "to",
    "in", "on", "at", "for", "with", "by", "from", "as", "and", "or", "but", "if",
    "then", "than", "that", "this", "these", "those", "it", "its", "i", "we", "you",
    "they", "he", "she", "my", "our", "your", "their", "me", "us", "them", "do",
    "does", "did", "can", "could", "should", "would", "will", "shall", "may",
    "might", "must", "have", "has", "had", "not", "no", "so", "such", "there",
    "what", "which", "who", "whom", "when", "where", "why", "how", "any", "all",
    "about", "into", "over", "also", "more", "most", "some", "please", "tell",
}

_WHITESPACE = re.compile(r"[ \t\u00a0]+")
_MULTI_NEWLINE = re.compile(r"\n{3,}")
_HYPHEN_BREAK = re.compile(r"(\w)-\n(\w)")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def normalise_unicode(text: str) -> str:
    return unicodedata.normalize("NFKC", text)


def clean_text(text: str) -> str:
    """Make extracted PDF text predictable without destroying meaning.

    * normalise unicode (ligatures, non-breaking spaces)
    * repair words hyphenated across a line break
    * collapse horizontal whitespace and runs of blank lines
    * drop control characters
    """
    if not text:
        return ""
    cleaned = normalise_unicode(text)
    cleaned = cleaned.replace("\r\n", "\n").replace("\r", "\n")
    cleaned = _CONTROL.sub(" ", cleaned)
    cleaned = _HYPHEN_BREAK.sub(r"\1\2", cleaned)
    cleaned = _WHITESPACE.sub(" ", cleaned)
    cleaned = "\n".join(line.strip() for line in cleaned.split("\n"))
    cleaned = _MULTI_NEWLINE.sub("\n\n", cleaned)
    return cleaned.strip()


def words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def content_words(text: str) -> list[str]:
    """Words that carry meaning: no stopwords, nothing shorter than three."""
    return [w for w in words(text) if len(w) > 2 and w not in STOPWORDS]


def lexical_overlap(query: str, text: str) -> float:
    """Fraction of the query's content words present in ``text``."""
    query_terms = set(content_words(query))
    if not query_terms:
        return 0.0
    return len(query_terms & set(content_words(text))) / len(query_terms)


def truncate(text: str, limit: int, suffix: str = "…") -> str:
    if len(text) <= limit:
        return text
    return text[: max(0, limit - len(suffix))].rstrip() + suffix


def approx_tokens(text: str) -> int:
    """Cheap token estimate (~4 characters per token).

    Only used when a provider does not return usage numbers; the value is
    flagged as estimated wherever it surfaces.
    """
    return max(1, len(text) // 4)
