"""Document lifecycle: upload → validate → extract → chunk → embed → index.

This is the only module that writes documents, pages and chunks.  It owns the
rules that protect users from each other:

* a document belongs to exactly one owner and one organization;
* every read checks ownership (admins may read within their organization);
* deleting a document removes its chunks, its file and its index entries.

Indexing is synchronous here because the corpus is small and the API is honest
about it: the upload response carries the final status, and a failure returns the
real reason instead of a "processing" state that never resolves.
"""
from __future__ import annotations

import time
from pathlib import Path

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import ConflictError, IngestionError, NotFoundError, PermissionDeniedError
from app.core.logging import get_logger
from app.db.models import Document, DocumentChunk, DocumentPage, User
from app.rag.chunking import chunk_document
from app.rag.embeddings import embed_with_cache, get_embedding_provider
from app.services import activity
from app.services.ingest import content_hash, extract_pdf, safe_filename, validate_upload
from app.services.knowledge_index import get_index

logger = get_logger(__name__)


# ------------------------------------------------------------------ access
def get_owned_document(db: Session, user: User, document_id: str) -> Document:
    document = db.get(Document, document_id)
    if document is None:
        raise NotFoundError("Document not found", details={"document_id": document_id})
    if document.owner_id != user.id:
        if user.is_admin and document.organization_id == user.organization_id:
            return document
        # Deliberately the same error as "not found": a 403 would confirm that
        # the id exists, which is itself information leakage.
        raise NotFoundError("Document not found", details={"document_id": document_id})
    return document


def _assert_owner(user: User, document: Document) -> None:
    if document.owner_id != user.id and not user.is_admin:
        raise PermissionDeniedError("You do not own this document")


# ------------------------------------------------------------------ upload
def create_document(db: Session, user: User, filename: str, content: bytes) -> Document:
    safe_name = safe_filename(filename)
    validate_upload(safe_name, content)
    digest = content_hash(content)

    existing = db.execute(
        select(Document).where(Document.owner_id == user.id, Document.content_hash == digest)
    ).scalar_one_or_none()
    if existing is not None:
        raise ConflictError(
            f"'{safe_name}' is already in your knowledge base as '{existing.filename}'.",
            details={"document_id": existing.id, "filename": existing.filename},
        )

    upload_dir = settings.resolve(settings.upload_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)
    from app.core.ids import new_id

    document_id = new_id()
    target = upload_dir / f"{document_id}.pdf"
    target.write_bytes(content)

    document = Document(
        id=document_id,
        organization_id=user.organization_id,
        owner_id=user.id,
        filename=safe_name,
        storage_path=str(target),
        content_hash=digest,
        size_bytes=len(content),
        status="processing",
    )
    db.add(document)
    db.commit()

    activity.log_activity(
        db, action="document.uploaded", user=user, resource_type="document",
        resource_id=document.id, summary=f"Uploaded {safe_name}",
        details={"size_bytes": len(content)},
    )

    try:
        index_document(db, document, content, user=user)
    except IngestionError as exc:
        document.status = "failed"
        document.error = exc.message
        db.commit()
        activity.log_activity(
            db, action="document.failed", user=user, resource_type="document",
            resource_id=document.id, summary=f"{safe_name}: {exc.message[:150]}",
            status="error",
        )
        raise
    return document


# --------------------------------------------------------------- indexing
def index_document(db: Session, document: Document, content: bytes | None = None,
                   user: User | None = None) -> Document:
    """Extract, chunk and embed one document. Idempotent: chunks are replaced."""
    started = time.perf_counter()
    if content is None:
        path = Path(document.storage_path)
        if not path.exists():
            raise IngestionError(
                "The stored file for this document is missing, so it cannot be re-indexed. "
                "Delete it and upload again.",
                details={"document_id": document.id},
            )
        content = path.read_bytes()

    extraction = extract_pdf(content, document.filename)
    chunks = chunk_document(
        [{"page": page.page, "text": page.text} for page in extraction.pages],
        size=settings.chunk_size,
        overlap=settings.chunk_overlap,
    )
    if not chunks:
        raise IngestionError(
            f"'{document.filename}' produced no chunks: the extracted text was empty.",
            details={"document_id": document.id},
        )

    provider = get_embedding_provider()
    vectors = embed_with_cache([chunk.text for chunk in chunks], provider)

    # Replace any previous pages/chunks for this document.
    db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document.id))
    db.execute(delete(DocumentPage).where(DocumentPage.document_id == document.id))

    for page in extraction.pages:
        db.add(DocumentPage(
            document_id=document.id, page_number=page.page, text=page.text,
            char_count=page.char_count, is_scanned=page.is_scanned,
        ))

    from app.core.ids import new_id

    for chunk, _vector in zip(chunks, vectors, strict=False):
        db.add(DocumentChunk(
            id=new_id(),
            document_id=document.id,
            owner_id=document.owner_id,
            page_number=chunk.page,
            chunk_index=chunk.index,
            text=chunk.text,
            token_count=chunk.token_count,
            filename=document.filename,
            embedding_fingerprint=provider.fingerprint,
        ))

    document.page_count = extraction.page_count
    document.chunk_count = len(chunks)
    document.scanned_pages = extraction.scanned_pages
    document.ocr_applied = extraction.ocr_applied
    document.embedding_fingerprint = provider.fingerprint
    document.status = "indexed"
    document.error = ""
    document.meta = {
        **(document.meta or {}),
        "pdf_metadata": extraction.metadata,
        "embedding": {"provider": provider.name, "model": provider.model,
                      "dimension": provider.dimension},
        "chunking": {"size": settings.chunk_size, "overlap": settings.chunk_overlap},
    }
    from app.db.models import utcnow

    document.indexed_at = utcnow()
    db.commit()

    get_index().invalidate()
    get_index().rebuild(db)

    elapsed = (time.perf_counter() - started) * 1000
    activity.log_activity(
        db, action="document.indexed", user=user, resource_type="document",
        resource_id=document.id,
        summary=f"Indexed {document.filename}: {document.page_count} pages, {document.chunk_count} chunks",
        details={"latency_ms": round(elapsed, 1), "scanned_pages": len(extraction.scanned_pages),
                 "ocr_applied": extraction.ocr_applied,
                 "embedding": provider.name},
    )
    logger.info("Indexed %s in %.0f ms", document.filename, elapsed)
    return document


def reindex_document(db: Session, user: User, document_id: str) -> Document:
    document = get_owned_document(db, user, document_id)
    _assert_owner(user, document)
    document.status = "processing"
    db.commit()
    try:
        index_document(db, document, user=user)
    except IngestionError as exc:
        document.status = "failed"
        document.error = exc.message
        db.commit()
        raise
    activity.log_activity(
        db, action="document.reindexed", user=user, resource_type="document",
        resource_id=document.id, summary=f"Re-indexed {document.filename}",
    )
    return document


# --------------------------------------------------------------- querying
def list_documents(db: Session, user: User, *, status: str = "", search: str = "",
                   limit: int = 100, offset: int = 0) -> tuple[list[Document], int]:
    query = select(Document)
    if user.is_admin and user.organization_id:
        query = query.where(Document.organization_id == user.organization_id)
    else:
        query = query.where(Document.owner_id == user.id)
    if status:
        query = query.where(Document.status == status)
    if search:
        query = query.where(Document.filename.ilike(f"%{search}%"))

    total = db.execute(select(func.count()).select_from(query.subquery())).scalar_one()
    rows = db.execute(
        query.order_by(Document.created_at.desc()).limit(limit).offset(offset)
    ).scalars().all()
    return rows, int(total)


def document_detail(db: Session, user: User, document_id: str) -> dict:
    document = get_owned_document(db, user, document_id)
    pages = db.execute(
        select(DocumentPage.page_number, DocumentPage.char_count, DocumentPage.is_scanned)
        .where(DocumentPage.document_id == document.id)
        .order_by(DocumentPage.page_number)
    ).all()
    return {
        **serialise(document),
        "pages": [{"page": row[0], "char_count": row[1], "is_scanned": row[2]} for row in pages],
    }


def delete_document(db: Session, user: User, document_id: str) -> None:
    document = get_owned_document(db, user, document_id)
    _assert_owner(user, document)
    filename = document.filename
    path = Path(document.storage_path) if document.storage_path else None
    db.delete(document)  # pages and chunks cascade
    db.commit()
    if path and path.exists():
        try:
            path.unlink()
        except OSError as exc:
            logger.warning("Could not remove %s: %s", path, exc)
    get_index().invalidate()
    get_index().rebuild(db)
    activity.log_activity(
        db, action="document.deleted", user=user, resource_type="document",
        resource_id=document_id, summary=f"Deleted {filename}",
    )


def serialise(document: Document) -> dict:
    return {
        "id": document.id,
        "filename": document.filename,
        "status": document.status,
        "page_count": document.page_count,
        "chunk_count": document.chunk_count,
        "size_bytes": document.size_bytes,
        "error": document.error,
        "scanned_pages": document.scanned_pages or [],
        "ocr_applied": document.ocr_applied,
        "embedding_fingerprint": document.embedding_fingerprint,
        "owner_id": document.owner_id,
        "meta": document.meta or {},
        "created_at": document.created_at.isoformat() if document.created_at else None,
        "indexed_at": document.indexed_at.isoformat() if document.indexed_at else None,
    }


def needs_reindex(db: Session, user: User) -> list[dict]:
    """Documents embedded with a different model than the one configured now."""
    current = get_embedding_provider().fingerprint
    rows = db.execute(
        select(Document).where(
            Document.owner_id == user.id,
            Document.status == "indexed",
            Document.embedding_fingerprint != current,
        )
    ).scalars().all()
    return [{"id": row.id, "filename": row.filename,
             "stored_fingerprint": row.embedding_fingerprint,
             "current_fingerprint": current} for row in rows]
