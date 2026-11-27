"""PDF extraction and document validation.

Extraction is page-by-page so every chunk can carry the page it came from — the
whole citation story depends on this.  A page with almost no extractable text is
flagged as scanned; OCR is attempted only if the optional ``ocr`` extra is
installed, and the result is recorded either way.  A document is never silently
"indexed" when nothing was extracted.
"""
from __future__ import annotations

import hashlib
import io
import re
from dataclasses import dataclass, field
from pathlib import Path

from app.core.config import settings
from app.core.errors import IngestionError
from app.core.logging import get_logger
from app.core.text import clean_text

logger = get_logger(__name__)

SCANNED_PAGE_CHAR_THRESHOLD = 50
PDF_MAGIC = b"%PDF-"


@dataclass
class PageText:
    page: int
    text: str
    is_scanned: bool = False

    @property
    def char_count(self) -> int:
        return len(self.text)


@dataclass
class ExtractionResult:
    pages: list[PageText]
    page_count: int
    scanned_pages: list[int] = field(default_factory=list)
    ocr_applied: bool = False
    metadata: dict = field(default_factory=dict)

    @property
    def empty(self) -> bool:
        return not any(page.text.strip() for page in self.pages)


def validate_upload(filename: str, content: bytes) -> None:
    """Reject bad uploads with a reason the user can act on."""
    if not filename.lower().endswith(".pdf"):
        raise IngestionError(
            f"'{filename}' is not a PDF. Only .pdf files are accepted.",
            details={"filename": filename},
        )
    if not content:
        raise IngestionError(f"'{filename}' is empty.", details={"filename": filename})
    max_bytes = settings.max_upload_mb * 1024 * 1024
    if len(content) > max_bytes:
        raise IngestionError(
            f"'{filename}' is {len(content) / 1_048_576:.1f} MB; the limit is "
            f"{settings.max_upload_mb} MB (MAX_UPLOAD_MB).",
            details={"filename": filename, "size_bytes": len(content)},
        )
    if not content.startswith(PDF_MAGIC):
        raise IngestionError(
            f"'{filename}' is not a valid PDF (missing the %PDF header). "
            "The file may be renamed or corrupted.",
            details={"filename": filename},
        )


def content_hash(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _ocr_page(pdf_bytes: bytes, page_number: int) -> str:
    """Optional OCR. Returns "" when the toolchain is unavailable."""
    try:
        import fitz  # PyMuPDF
        import pytesseract
        from PIL import Image
    except Exception:
        return ""
    try:
        document = fitz.open(stream=pdf_bytes, filetype="pdf")
        page = document.load_page(page_number - 1)
        pixmap = page.get_pixmap(dpi=200)
        image = Image.open(io.BytesIO(pixmap.tobytes("png")))
        return clean_text(pytesseract.image_to_string(image))
    except Exception as exc:  # OCR failures are recorded, not fatal
        logger.warning("OCR failed on page %s: %s", page_number, exc)
        return ""


def extract_pdf(content: bytes, filename: str = "document.pdf", allow_ocr: bool = True) -> ExtractionResult:
    """Extract page text. Raises :class:`IngestionError` for unreadable files."""
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover
        raise IngestionError(
            "pypdf is required to read PDFs. Run: pip install pypdf"
        ) from exc

    try:
        reader = PdfReader(io.BytesIO(content))
        if getattr(reader, "is_encrypted", False):
            try:
                reader.decrypt("")
            except Exception as exc:
                raise IngestionError(
                    f"'{filename}' is password protected. Remove the password and upload again.",
                    details={"filename": filename},
                ) from exc
        page_count = len(reader.pages)
    except IngestionError:
        raise
    except Exception as exc:
        raise IngestionError(
            f"'{filename}' could not be parsed as a PDF: {type(exc).__name__}. "
            "It may be corrupted or use an unsupported encoding.",
            details={"filename": filename},
        ) from exc

    if page_count == 0:
        raise IngestionError(f"'{filename}' has no pages.", details={"filename": filename})

    pages: list[PageText] = []
    scanned: list[int] = []
    ocr_used = False

    for number in range(1, page_count + 1):
        raw = ""
        try:
            raw = reader.pages[number - 1].extract_text() or ""
        except Exception as exc:
            logger.warning("Page %s of %s failed to extract: %s", number, filename, exc)

        text = clean_text(raw)
        is_scanned = len(text) < SCANNED_PAGE_CHAR_THRESHOLD
        if is_scanned:
            scanned.append(number)
            if allow_ocr:
                ocr_text = _ocr_page(content, number)
                if len(ocr_text) > len(text):
                    text = ocr_text
                    ocr_used = True
                    is_scanned = len(text) < SCANNED_PAGE_CHAR_THRESHOLD
        pages.append(PageText(page=number, text=text, is_scanned=is_scanned))

    metadata: dict = {}
    try:
        info = reader.metadata or {}
        metadata = {str(key).strip("/"): str(value) for key, value in info.items() if value}
    except Exception:
        metadata = {}

    result = ExtractionResult(
        pages=pages,
        page_count=page_count,
        scanned_pages=scanned,
        ocr_applied=ocr_used,
        metadata=metadata,
    )
    if result.empty:
        raise IngestionError(
            f"'{filename}' has {page_count} page(s) but no extractable text. "
            "It looks like a scanned document and OCR is not available on this server. "
            "Install the OCR extra (pip install pymupdf pytesseract pillow) or upload a text PDF.",
            details={"filename": filename, "scanned_pages": scanned[:20]},
        )
    return result


def safe_filename(filename: str) -> str:
    """Strip any path component and dangerous characters from a client filename."""
    base = Path(filename or "document.pdf").name
    cleaned = re.sub(r"[^A-Za-z0-9._ ()-]", "_", base).strip() or "document.pdf"
    return cleaned[:180]
