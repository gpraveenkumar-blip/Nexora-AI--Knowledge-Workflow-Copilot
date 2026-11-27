"""Agent state.

A plain ``TypedDict`` so it can be used directly as a LangGraph state schema and
still be readable without LangGraph installed.
"""
from __future__ import annotations

from typing import Any, TypedDict

from app.llm.schemas import Message


class AgentState(TypedDict, total=False):
    messages: list[Message]
    iterations: int
    max_iterations: int
    trace: list[dict[str, Any]]
    tools_used: list[str]
    final_answer: str
    error: str
    finished: bool


def initial_state(
    system_prompt: str,
    task: str,
    max_iterations: int,
    history: list[dict[str, str]] | None = None,
) -> AgentState:
    messages: list[Message] = [Message(role="system", content=system_prompt)]
    for turn in history or []:
        role = turn.get("role", "")
        content = turn.get("content", "")
        if role in ("user", "assistant") and content:
            messages.append(Message(role=role, content=content))
    messages.append(Message(role="user", content=task))
    return {
        "messages": messages,
        "iterations": 0,
        "max_iterations": max_iterations,
        "trace": [],
        "tools_used": [],
        "final_answer": "",
        "error": "",
        "finished": False,
    }
