"""Workflows: create, list, inspect, approve, reject, revise, resume.

Every route here is scoped to the caller's own workflows.  The approval routes
are the security boundary: nothing executes without a matching approved version.
"""
from __future__ import annotations

from fastapi import APIRouter, Query, status

from app.api.deps import DB, CurrentUser
from app.schemas.api import (
    WorkflowApproveRequest,
    WorkflowCreateRequest,
    WorkflowRejectRequest,
    WorkflowReviseRequest,
)
from app.workflows import orchestrator

router = APIRouter(prefix="/workflows", tags=["workflows"])


@router.post("", status_code=status.HTTP_201_CREATED, summary="Draft a workflow for approval")
async def create_workflow(payload: WorkflowCreateRequest, user: CurrentUser, db: DB):
    workflow = await orchestrator.create_workflow(
        db, user, request=payload.request, title=payload.title,
        workflow_type=payload.workflow_type, document_ids=payload.document_ids or None,
    )
    return orchestrator.workflow_detail(db, workflow)


@router.get("", summary="List workflows")
def list_workflows(user: CurrentUser, db: DB, status_filter: str = Query(default="", alias="status"),
                   limit: int = Query(default=50, ge=1, le=200)):
    rows = orchestrator.list_workflows(db, user, status=status_filter, limit=limit)
    return {
        "workflows": [
            {
                "id": row.id,
                "title": row.title,
                "status": row.status,
                "workflow_type": row.workflow_type,
                "current_version": row.current_version,
                "approved_version": row.approved_version,
                "created_at": row.created_at.isoformat() if row.created_at else None,
                "updated_at": row.updated_at.isoformat() if row.updated_at else None,
            }
            for row in rows
        ]
    }


@router.get("/pending", summary="Workflows waiting for human approval")
def pending(user: CurrentUser, db: DB):
    rows = orchestrator.list_workflows(db, user, status="awaiting_approval")
    return {
        "workflows": [
            {
                "id": row.id,
                "title": row.title,
                "status": row.status,
                "current_version": row.current_version,
                "created_at": row.created_at.isoformat() if row.created_at else None,
            }
            for row in rows
        ]
    }


@router.get("/{workflow_id}", summary="Workflow detail: draft, approvals, checkpoints, runs")
def get_workflow(workflow_id: str, user: CurrentUser, db: DB):
    workflow = orchestrator.get_workflow(db, user, workflow_id)
    return orchestrator.workflow_detail(db, workflow)


@router.post("/{workflow_id}/approve", summary="Approve the current draft and execute it")
async def approve(workflow_id: str, payload: WorkflowApproveRequest, user: CurrentUser, db: DB):
    workflow = await orchestrator.approve_workflow(db, user, workflow_id, note=payload.note)
    return orchestrator.workflow_detail(db, workflow)


@router.post("/{workflow_id}/reject", summary="Reject the draft with a reason")
async def reject(workflow_id: str, payload: WorkflowRejectRequest, user: CurrentUser, db: DB):
    workflow = await orchestrator.reject_workflow(db, user, workflow_id, reason=payload.reason)
    return orchestrator.workflow_detail(db, workflow)


@router.post("/{workflow_id}/revise", summary="Request changes; a new draft version is created")
async def revise(workflow_id: str, payload: WorkflowReviseRequest, user: CurrentUser, db: DB):
    workflow = await orchestrator.revise_workflow(db, user, workflow_id, feedback=payload.feedback)
    return orchestrator.workflow_detail(db, workflow)


@router.post("/{workflow_id}/resume", summary="Resume an approved workflow that stopped")
async def resume(workflow_id: str, user: CurrentUser, db: DB):
    workflow = await orchestrator.resume_workflow(db, user, workflow_id)
    return orchestrator.workflow_detail(db, workflow)
