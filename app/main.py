"""Application factory.

Startup order is deliberate:

1. configure logging (so every later line is structured);
2. refuse to start on a broken production configuration;
3. create/patch tables and bootstrap the first admin;
4. register the tools and persist their definitions;
5. warm the knowledge index from the database.

Nothing in here invents data: an empty database stays empty, and the UI says so.
"""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.utils import get_openapi

from app.api.middleware import RateLimitMiddleware, RequestContextMiddleware
from app.api.router import api_router
from app.core.config import settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging, get_logger

logger = get_logger(__name__)

TAGS_METADATA = [
    {"name": "health", "description": "Liveness, readiness and capability reporting."},
    {"name": "authentication", "description": "Register, sign in, refresh, profile."},
    {"name": "documents", "description": "PDF upload, indexing, metadata, deletion."},
    {"name": "chat", "description": "Grounded question answering with citations."},
    {"name": "search", "description": "Inspect semantic, keyword, hybrid and reranked retrieval."},
    {"name": "agents", "description": "Tool-using agents and their execution traces."},
    {"name": "workflows", "description": "Drafting, human approval and execution."},
    {"name": "tools", "description": "The tool registry, risk levels and permissions."},
    {"name": "evaluation", "description": "RAG and agent quality measurement."},
    {"name": "observability", "description": "Tokens, cost, latency, traces, failures."},
    {"name": "settings", "description": "Provider configuration, RAG tuning, system health."},
    {"name": "activity", "description": "Audit trail and dashboard aggregates."},
]


def _startup_tasks() -> None:
    from app.agents.tools import register_builtin_tools
    from app.db.database import SessionLocal, init_db, wait_for_database
    from app.db.models import ToolRegistryEntry
    from app.services.auth import bootstrap_admin
    from app.services.knowledge_index import get_index

    wait_for_database()
    init_db()

    db = SessionLocal()
    try:
        bootstrap_admin(db)
        register_builtin_tools()

        from app.agents.registry import registry

        for tool in registry.all():
            row = db.query(ToolRegistryEntry).filter(ToolRegistryEntry.name == tool.name).one_or_none()
            if row is None:
                db.add(ToolRegistryEntry(
                    name=tool.name, description=tool.description,
                    input_schema=tool.input_schema, output_schema=tool.output_schema,
                    risk_level=tool.risk_level, permissions=tool.permissions,
                    requires_approval=tool.requires_approval, enabled=tool.enabled,
                    version=tool.version,
                ))
            else:
                row.description = tool.description
                row.input_schema = tool.input_schema
                row.output_schema = tool.output_schema
                row.risk_level = tool.risk_level
                row.permissions = tool.permissions
                row.version = tool.version
        db.commit()

        get_index().rebuild(db)
    except Exception as exc:  # startup must not crash on an empty or new database
        logger.warning("Startup task skipped: %s", exc)
        db.rollback()
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging(settings.log_level)
    problems = settings.validate_runtime()
    if problems:
        for problem in problems:
            logger.error("Configuration problem: %s", problem)
        if settings.is_production:
            raise RuntimeError("Refusing to start with an invalid production configuration: "
                               + "; ".join(problems))

    logger.info(
        "Starting %s %s (%s)", settings.app_name, settings.app_version, settings.environment
    )
    if not settings.llm_configured:
        logger.warning(
            "No LLM provider key configured. Answers will be refused or clearly labelled as "
            "extractive until a key is added in Settings → LLM configuration."
        )
    _startup_tasks()
    yield
    logger.info("Shutting down %s", settings.app_name)


def create_app() -> FastAPI:
    app = FastAPI(
        title=f"{settings.app_name} API",
        description=(
            "Intelligent Knowledge & Workflow Copilot: document RAG with page-level "
            "citations, tool-using agents, human-approved workflows, evaluation and "
            "observability. Generation is served exclusively by external LLM APIs."
        ),
        version=settings.app_version,
        openapi_tags=TAGS_METADATA,
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-API-Key", "X-Request-ID"],
        expose_headers=["X-Request-ID", "X-Response-Time-ms", "X-RateLimit-Remaining"],
    )
    app.add_middleware(RateLimitMiddleware)
    app.add_middleware(RequestContextMiddleware)

    register_exception_handlers(app)
    app.include_router(api_router, prefix=settings.api_prefix)

    @app.get("/", include_in_schema=False)
    def root() -> dict:
        return {
            "app": settings.app_name,
            "version": settings.app_version,
            "docs": "/docs",
            "api": settings.api_prefix,
            "health": f"{settings.api_prefix}/health",
        }

    def custom_openapi():
        if app.openapi_schema:
            return app.openapi_schema
        schema = get_openapi(
            title=app.title, version=app.version, description=app.description,
            routes=app.routes, tags=TAGS_METADATA,
        )
        schema.setdefault("components", {}).setdefault("securitySchemes", {})
        schema["components"]["securitySchemes"]["BearerAuth"] = {
            "type": "http", "scheme": "bearer", "bearerFormat": "JWT",
            "description": "Token from POST /api/v1/auth/login",
        }
        schema["components"]["securitySchemes"]["ApiKeyAuth"] = {
            "type": "apiKey", "in": "header", "name": "X-API-Key",
            "description": "Optional machine credential (APP_API_KEY)",
        }
        app.openapi_schema = schema
        return schema

    app.openapi = custom_openapi
    return app


app = create_app()
