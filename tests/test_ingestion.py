"""PDF ingestion, validation and chunking."""
from __future__ import annotations

import io

import pytest

from app.core.errors import IngestionError
from app.rag.chunking import chunk_document, chunk_page
from app.services.ingest import (
    content_hash,
    extract_pdf,
    safe_filename,
    validate_upload,
)


def make_pdf(pages: list[str]) -> bytes:
    """Build a real PDF in memory with PyMuPDF."""
    import pymupdf

    document = pymupdf.open()
    for text in pages:
        page = document.new_page()
        y = 72
        for line in text.split("\n"):
            page.insert_text((72, y), line, fontsize=11)
            y += 16
    buffer = io.BytesIO()
    document.save(buffer)
    document.close()
    return buffer.getvalue()


# ---------------------------------------------------------------- validation
def test_rejects_non_pdf_extension():
    with pytest.raises(IngestionError) as excinfo:
        validate_upload("notes.txt", b"%PDF-1.4 something")
    assert "not a PDF" in excinfo.value.message


def test_rejects_file_without_pdf_header():
    with pytest.raises(IngestionError) as excinfo:
        validate_upload("fake.pdf", b"this is not a pdf at all")
    assert "missing the %PDF header" in excinfo.value.message


def test_rejects_empty_file():
    with pytest.raises(IngestionError):
        validate_upload("empty.pdf", b"")


def test_rejects_oversized_file(monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "max_upload_mb", 1)
    payload = b"%PDF-1.4" + b"0" * (2 * 1024 * 1024)
    with pytest.raises(IngestionError) as excinfo:
        validate_upload("big.pdf", payload)
    assert "limit is 1 MB" in excinfo.value.message


def test_accepts_a_valid_pdf():
    validate_upload("ok.pdf", make_pdf(["hello"]))


def test_safe_filename_strips_paths():
    assert safe_filename("../../etc/passwd.pdf") == "passwd.pdf"
    assert safe_filename("my file (1).pdf") == "my file (1).pdf"
    assert safe_filename("").endswith(".pdf")


def test_content_hash_is_stable():
    payload = b"%PDF-1.4 stable"
    assert content_hash(payload) == content_hash(payload)
    assert content_hash(payload) != content_hash(b"%PDF-1.4 different")


# ---------------------------------------------------------------- extraction
def test_extract_pdf_returns_one_entry_per_page():
    result = extract_pdf(make_pdf(["First page about remote work.",
                                   "Second page about leave policy."]),
                         "sample.pdf")
    assert result.page_count == 2
    assert len(result.pages) == 2
    assert result.pages[0].page == 1
    assert "remote work" in result.pages[0].text
    assert "leave policy" in result.pages[1].text


def test_extract_pdf_raises_when_nothing_is_extractable():
    with pytest.raises(IngestionError) as excinfo:
        extract_pdf(b"%PDF-1.4\n%garbage", "broken.pdf")
    assert "could not be parsed" in excinfo.value.message or "no extractable" in excinfo.value.message


def test_scanned_page_is_flagged_and_ocr_is_optional():
    import pymupdf

    document = pymupdf.open()
    document.new_page()  # a blank page: no text layer
    buffer = io.BytesIO()
    document.save(buffer)
    document.close()

    with pytest.raises(IngestionError) as excinfo:
        extract_pdf(buffer.getvalue(), "scan.pdf", allow_ocr=False)
    assert "no extractable text" in excinfo.value.message
    assert excinfo.value.details["scanned_pages"] == [1]


def test_clean_text_repairs_hyphenation_and_whitespace():
    from app.core.text import clean_text

    assert clean_text("remote-\nwork") == "remotework"
    assert clean_text("a   b\t\tc") == "a b c"
    assert "\x00" not in clean_text("bad\x00text")


# ----------------------------------------------------------------- chunking
def test_chunking_keeps_page_numbers():
    pages = [{"page": 1, "text": "alpha beta gamma delta " * 40},
             {"page": 2, "text": "epsilon zeta eta theta " * 40}]
    chunks = chunk_document(pages, size=50, overlap=10)
    assert chunks
    assert {chunk.page for chunk in chunks} == {1, 2}
    # A chunk never spans two pages, so its page label is always truthful.
    for chunk in chunks:
        assert chunk.text
        assert chunk.page in (1, 2)


def test_chunk_indices_are_sequential():
    chunks = chunk_document([{"page": 1, "text": "word " * 500}], size=60, overlap=10)
    assert [chunk.index for chunk in chunks] == list(range(len(chunks)))


def test_chunk_size_is_respected_approximately():
    text = ". ".join(f"Sentence number {index} has some words in it" for index in range(60))
    chunks = chunk_page(text, page_number=1, size=40, overlap=5)
    for chunk in chunks:
        # Overlap can add a few words beyond the target; a hard 2x bound catches
        # a broken implementation without being brittle about sentence boundaries.
        assert len(chunk.text.split()) <= 80


def test_overlap_must_be_smaller_than_size():
    with pytest.raises(ValueError):
        chunk_page("some text", page_number=1, size=10, overlap=10)


def test_empty_page_produces_no_chunks():
    assert chunk_page("   \n\n  ", page_number=1) == []


def test_chunk_overlap_is_present_between_neighbours():
    text = " ".join(f"w{index}" for index in range(200))
    chunks = chunk_page(text, page_number=1, size=50, overlap=10)
    assert len(chunks) >= 3
    tail = chunks[0].text.split()[-5:]
    assert any(word in chunks[1].text for word in tail)
