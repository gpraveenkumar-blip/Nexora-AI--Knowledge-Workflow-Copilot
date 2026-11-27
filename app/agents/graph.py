"""The agent loop, as a LangGraph state machine.

Two nodes and one conditional edge:

    agent ──(tool calls?)──▶ tools ──▶ agent ──(no tool calls)──▶ END

``agent`` asks the model what to do; ``tools`` runs exactly the tools the model
asked for, through the permission-checked registry.  Iteration and retry limits
are enforced inside the loop, so a model that keeps calling tools cannot spin
forever.

LangGraph is used when it is installed.  When it is not, the same loop runs as
plain async Python — the behaviour is identical and ``/health`` reports which
engine is live rather than pretending.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any

from app.agents.policy import ToolPolicy
from app.agents.registry import ToolContext, execute_tool, registry
from app.agents.state import AgentState, initial_state
from app.core.config import settings
from app.core.logging import get_logger
from app.llm.schemas import LLMResponse, Message
from app.services import llm_gateway

logger = get_logger(__name__)

try:
    from langgraph.graph import END, StateGraph

    HAS_LANGGRAPH = True
except Exception:  # pragma: no cover - depends on install
    END = "__end__"  # type: ignore
    StateGraph = None  # type: ignore
    HAS_LANGGRAPH = False


def engine_name() -> str:
    return "langgraph" if HAS_LANGGRAPH else "builtin-async-loop"


@dataclass
class AgentRuntime:
    """Everything a node needs, without global state."""

    db: Any
    user: Any
    provider: Any
    config: Any
    policy: ToolPolicy
    tool_context: ToolContext
    max_iterations: int = 6
    max_tool_retries: int = 2
    tools_enabled: bool = True
    stats: dict[str, Any] = field(default_factory=dict)

    async def ask_model(self, state: AgentState) -> LLMResponse:
        request = llm_gateway.build_request(
            state["messages"],
            model=self.config.model,
            temperature=settings.agent_temperature,
            max_tokens=settings.max_output_tokens,
            tools=registry.specs() if self.tools_enabled else [],
        )
        return await self.provider.chat(request)


def _last_assistant(state: AgentState) -> Message | None:
    for message in reversed(state["messages"]):
        if message.role == "assistant":
            return message
    return None


def _should_continue(state: AgentState) -> str:
    if state.get("error"):
        return "end"
    assistant = _last_assistant(state)
    if assistant is None or not assistant.tool_calls:
        return "end"
    if state["iterations"] >= state["max_iterations"]:
        return "end"
    return "tools"


def build_graph(runtime: AgentRuntime):
    """Compile the LangGraph state machine for one run."""

    async def agent_node(state: AgentState) -> AgentState:
        state["iterations"] = state.get("iterations", 0) + 1
        started = time.perf_counter()
        try:
            response = await runtime.ask_model(state)
        except Exception as exc:
            state["error"] = f"{type(exc).__name__}: {exc}"
            state["trace"] = state.get("trace", []) + [{
                "step": state["iterations"], "type": "llm_error",
                "error": str(exc)[:500],
            }]
            return state

        assistant = Message(
            role="assistant",
            content=response.text or "",
            tool_calls=response.tool_calls,
        )
        state["messages"] = state.get("messages", []) + [assistant]
        state["trace"] = state.get("trace", []) + [{
            "step": state["iterations"],
            "type": "llm_call",
            "provider": response.provider,
            "model": response.model,
            "latency_ms": round((time.perf_counter() - started) * 1000, 1),
            "input_tokens": response.usage.input_tokens,
            "output_tokens": response.usage.output_tokens,
            "tool_calls": [call.name for call in response.tool_calls],
            "text": (response.text or "")[:600],
        }]
        if not response.tool_calls:
            state["final_answer"] = response.text or ""
        return state

    async def tools_node(state: AgentState) -> AgentState:
        assistant = _last_assistant(state)
        if assistant is None:
            return state

        messages = list(state["messages"])
        trace = list(state.get("trace", []))
        tools_used = list(state.get("tools_used", []))

        for call in assistant.tool_calls:
            outcome = await execute_tool(call.name, call.arguments, runtime.tool_context, runtime.policy)
            record = outcome.get("record", {})
            record["step"] = state["iterations"]
            trace.append(record)
            if outcome["ok"]:
                tools_used.append(call.name)
                payload = {"ok": True, **outcome.get("result", {})}
            else:
                payload = {"ok": False, "error": outcome.get("error", "tool failed"),
                           "error_code": outcome.get("error_code", "")}
            messages.append(Message(
                role="tool",
                name=call.name,
                tool_call_id=call.id,
                content=json.dumps(payload, default=str)[:6000],
            ))

        state["messages"] = messages
        state["trace"] = trace
        state["tools_used"] = tools_used
        return state

    graph = StateGraph(AgentState)
    graph.add_node("agent", agent_node)
    graph.add_node("tools", tools_node)
    graph.set_entry_point("agent")
    graph.add_conditional_edges("agent", _should_continue, {"tools": "tools", "end": END})
    graph.add_edge("tools", "agent")
    return graph.compile()


async def run_builtin_loop(runtime: AgentRuntime, state: AgentState) -> AgentState:
    """The same machine without LangGraph, for environments that lack it."""
    while True:
        state["iterations"] = state.get("iterations", 0) + 1
        started = time.perf_counter()
        try:
            response = await runtime.ask_model(state)
        except Exception as exc:
            state["error"] = f"{type(exc).__name__}: {exc}"
            state["trace"] = state.get("trace", []) + [{
                "step": state["iterations"], "type": "llm_error", "error": str(exc)[:500]}]
            return state

        assistant = Message(role="assistant", content=response.text or "",
                            tool_calls=response.tool_calls)
        state["messages"] = state.get("messages", []) + [assistant]
        state["trace"] = state.get("trace", []) + [{
            "step": state["iterations"], "type": "llm_call", "provider": response.provider,
            "model": response.model,
            "latency_ms": round((time.perf_counter() - started) * 1000, 1),
            "input_tokens": response.usage.input_tokens,
            "output_tokens": response.usage.output_tokens,
            "tool_calls": [call.name for call in response.tool_calls],
            "text": (response.text or "")[:600],
        }]

        if not response.tool_calls:
            state["final_answer"] = response.text or ""
            return state
        if state["iterations"] >= state["max_iterations"]:
            state["final_answer"] = (
                response.text
                or "I reached the step limit before finishing. Please narrow the request."
            )
            return state

        messages = list(state["messages"])
        trace = list(state["trace"])
        tools_used = list(state.get("tools_used", []))
        for call in response.tool_calls:
            outcome = await execute_tool(call.name, call.arguments, runtime.tool_context, runtime.policy)
            record = outcome.get("record", {})
            record["step"] = state["iterations"]
            trace.append(record)
            if outcome["ok"]:
                tools_used.append(call.name)
                payload = {"ok": True, **outcome.get("result", {})}
            else:
                payload = {"ok": False, "error": outcome.get("error", "tool failed"),
                           "error_code": outcome.get("error_code", "")}
            messages.append(Message(role="tool", name=call.name, tool_call_id=call.id,
                                    content=json.dumps(payload, default=str)[:6000]))
        state["messages"] = messages
        state["trace"] = trace
        state["tools_used"] = tools_used


async def run_graph(runtime: AgentRuntime, state: AgentState) -> AgentState:
    if HAS_LANGGRAPH and settings.use_langgraph:
        graph = build_graph(runtime)
        result = await graph.ainvoke(state)
        return result  # type: ignore[return-value]
    return await run_builtin_loop(runtime, state)


def system_prompt(max_iterations: int) -> str:
    from app.rag.prompts import PROMPTS

    return PROMPTS["agent"].system.format(max_iterations=max_iterations)


def make_initial_state(
    task: str,
    max_iterations: int,
    history: list[dict[str, str]] | None = None,
) -> AgentState:
    return initial_state(system_prompt(max_iterations), task, max_iterations, history=history)
