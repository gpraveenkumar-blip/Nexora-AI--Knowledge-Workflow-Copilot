"""Tool registration. Importing this package is what makes the tools callable."""
from __future__ import annotations

from app.agents.registry import Tool, registry
from app.agents.tools.calculator import CALCULATOR
from app.agents.tools.clock import CURRENT_TIME
from app.agents.tools.search import KNOWLEDGE_SEARCH, SEARCH_DOCUMENTS
from app.agents.tools.summarizer import DOCUMENT_SUMMARY
from app.agents.tools.task_tools import CREATE_TASK
from app.agents.tools.workflow_tool import CREATE_WORKFLOW

BUILTIN_TOOLS: tuple[Tool, ...] = (
    CALCULATOR,
    CURRENT_TIME,
    SEARCH_DOCUMENTS,
    KNOWLEDGE_SEARCH,
    DOCUMENT_SUMMARY,
    CREATE_TASK,
    CREATE_WORKFLOW,
)


def register_builtin_tools() -> None:
    """Idempotent: safe to call from the app lifespan and from tests."""
    for tool in BUILTIN_TOOLS:
        if tool.name not in registry.names():
            registry.register(tool)


__all__ = ["BUILTIN_TOOLS", "register_builtin_tools"]
