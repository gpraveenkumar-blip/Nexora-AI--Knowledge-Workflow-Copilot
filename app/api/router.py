"""API router assembly.

One place lists every route module, so the OpenAPI document and the frontend's
service layer stay in step with the code.
"""
from __future__ import annotations

from fastapi import APIRouter

from app.api.routes import (
                            activity,
                            agents,
                            auth,
                            chat,
                            documents,
                            evaluation,
                            health,
                            observability,
                            search,
                            settings_routes,
                            tools,
                            voice,
                            workflows,
)

api_router = APIRouter()

api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(documents.router)
api_router.include_router(chat.router)
api_router.include_router(search.router)
api_router.include_router(agents.router)
api_router.include_router(workflows.router)
api_router.include_router(voice.router)
api_router.include_router(tools.router)
api_router.include_router(evaluation.router)
api_router.include_router(observability.router)
api_router.include_router(settings_routes.router)
api_router.include_router(activity.router)
