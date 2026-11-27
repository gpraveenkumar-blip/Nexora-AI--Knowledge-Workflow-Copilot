"""Evaluation endpoints."""
from __future__ import annotations

from fastapi import APIRouter, status

from app.api.deps import DB, AdminUser
from app.evaluation import runner
from app.evaluation.dataset import dataset_stats, load_dataset
from app.schemas.api import EvaluationRunRequest

router = APIRouter(prefix="/evaluation", tags=["evaluation"])


@router.get("/report", summary="The latest evaluation run and its gate verdict")
def report(user: AdminUser, db: DB):
    return runner.report(db, user)


@router.post("/run", status_code=status.HTTP_201_CREATED, summary="Run the evaluation dataset")
async def run(payload: EvaluationRunRequest, user: AdminUser, db: DB):
    summary = await runner.run_evaluation(
        db, user, dataset_path=payload.dataset_path,
        use_llm_judge=payload.use_llm_judge, limit=payload.limit,
    )
    return summary


@router.get("/dataset", summary="The dataset that will be used")
def dataset(user: AdminUser):
    try:
        cases = load_dataset()
        return {"dataset": dataset_stats(cases), "cases": [case.as_dict() for case in cases]}
    except Exception as exc:
        from app.core.errors import ValidationError

        raise ValidationError(str(exc)) from exc


@router.get("/gates", summary="The quality gates a release must clear")
def gates(user: AdminUser):
    return {"gates": runner.DEFAULT_GATES,
            "description": "Metrics below these values fail the gate; CI uses the same table."}
