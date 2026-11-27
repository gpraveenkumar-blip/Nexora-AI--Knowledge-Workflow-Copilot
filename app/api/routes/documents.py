"""Document upload, listing, metadata, deletion and re-indexing."""
from __future__ import annotations

from fastapi import APIRouter, File, Query, UploadFile, status

from app.api.deps import DB, CurrentUser
from app.core.config import settings
from app.core.errors import ConflictError, IngestionError, NexoraError, ValidationError
from app.schemas.api import DocumentListResponse, UploadResponse
from app.services import documents as document_service

router = APIRouter(prefix="/documents", tags=["documents"])


@router.post("/upload", response_model=UploadResponse,
             status_code=status.HTTP_201_CREATED,
             summary="Upload one or more PDFs and index them")
async def upload_documents(
    user: CurrentUser,
    db: DB,
    files: list[UploadFile] = File(..., description="One or more PDF files"),
):
    if not files:
        raise ValidationError("No files were sent")
    if len(files) > settings.max_documents_per_upload:
        raise ValidationError(
            f"At most {settings.max_documents_per_upload} files per upload "
            f"({len(files)} were sent)."
        )

    created: list[dict] = []
    failed: list[dict] = []
    first_error: NexoraError | None = None

    for upload in files:
        name = upload.filename or "document.pdf"
        try:
            content = await upload.read()
            document = document_service.create_document(db, user, name, content)
            created.append(document_service.serialise(document))
        except (IngestionError, ConflictError) as exc:
            first_error = first_error or exc
            failed.append({"filename": name, "error": exc.message})
        except NexoraError as exc:
            first_error = first_error or exc
            failed.append({"filename": name, "error": exc.message})
        except Exception as exc:
            failed.append({"filename": name, "error": f"{type(exc).__name__}: {exc}"})
        finally:
            await upload.close()

    if not created and failed:
        # Everything failed. Re-raise the first real error (a duplicate is a 409,
        # not a generic 422) so the client gets the actionable status.
        if first_error is not None:
            raise first_error
        raise IngestionError(
            "No document could be processed: " + "; ".join(f"{item['filename']}: {item['error']}"
                                                           for item in failed[:3]),
            details={"failed": failed},
        )
    return {"documents": created, "failed": failed}


@router.get("", response_model=DocumentListResponse, summary="List your documents")
def list_documents(
    user: CurrentUser,
    db: DB,
    status_filter: str = Query(default="", alias="status"),
    search: str = Query(default=""),
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    rows, total = document_service.list_documents(
        db, user, status=status_filter, search=search, limit=limit, offset=offset
    )
    return {
        "documents": [document_service.serialise(row) for row in rows],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get("/needs-reindex", summary="Documents indexed with a different embedding model")
def needs_reindex(user: CurrentUser, db: DB):
    return {"documents": document_service.needs_reindex(db, user)}


@router.get("/{document_id}", summary="Document metadata, including per-page detail")
def get_document(document_id: str, user: CurrentUser, db: DB):
    return document_service.document_detail(db, user, document_id)


@router.delete("/{document_id}", status_code=status.HTTP_200_OK, summary="Delete a document")
def delete_document(document_id: str, user: CurrentUser, db: DB):
    document_service.delete_document(db, user, document_id)
    return {"deleted": True, "document_id": document_id}


@router.post("/{document_id}/reindex", summary="Re-extract, re-chunk and re-embed")
def reindex_document(document_id: str, user: CurrentUser, db: DB):
    document = document_service.reindex_document(db, user, document_id)
    return document_service.serialise(document)
