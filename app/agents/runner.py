"""Agent execution: one entry point, full trace, durable record.

``run_agent`` is what the API calls.  It resolves the provider, builds the
permission policy, runs the graph, records every tool call, builds structured
``trace_metadata`` + grounded follow-up suggestions, and writes an
``AgentExecution`` row that the AI Agents page and Observability inspector read.
"""
from __future__ import annotations

import time
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.agents.graph import AgentRuntime, engine_name, make_initial_state, run_graph
from app.agents.policy import ApprovalGate, ToolPolicy
from app.agents.registry import ToolContext, registry
from app.core.config import settings
from app.core.errors import LLMNotConfiguredError, NexoraError
from app.core.logging import get_logger, trace_id_var
from app.db.models import AgentExecution, ToolExecution, User
from app.llm.registry import get_spec
from app.observability.tracing import build_trace_metadata, new_trace_id, record_pipeline_trace
from app.rag.prompts import fallback_recommended_questions
from app.services import activity, conversations, llm_gateway

logger = get_logger(__name__)

AGENTS = {
    "copilot": {
        "label": "Knowledge Copilot",
        "description": "Answers questions and summarises documents using search and the model.",
    },
    "researcher": {
        "label": "Research Agent",
        "description": "Searches the whole knowledge base, compares sources and cites pages.",
    },
    "analyst": {
        "label": "Calculation Analyst",
        "description": "Combines document evidence with exact arithmetic and the current date.",
    },
    "planner": {
        "label": "Workflow Planner",
        "description": "Turns a request into a reviewable workflow draft for human approval.",
    },
}


def list_agents() -> list[dict]:
    return [{"name": name, **meta} for name, meta in AGENTS.items()]


def _agent_hint(agent: str) -> str:
    if agent == "researcher":
        return ("Search the knowledge base before answering. Cite file names and page numbers. "
                "If sources disagree, say so.")
    if agent == "analyst":
        return ("Use the calculator for every arithmetic step and current_date_time for any date "
                "question. Show the numbers you used.")
    if agent == "planner":
        return ("Produce a plan. Use create_workflow to propose it for human approval, or "
                "create_task for single action items. Nothing is executed without approval.")
    return "Search the documents before answering, and cite what you used."


def _extract_agent_sources(trace: list[dict]) -> list[dict]:
    """Pull retrieved document chunks from any search tool calls in the agent trace."""
    sources: list[dict] = []
    seen_ids: set[str] = set()
    for step in trace or []:
        if step.get("type") != "tool_call" or not step.get("ok"):
            continue
        result = step.get("result") or {}
        if not isinstance(result, dict):
            continue
        for key in ("hits", "results", "sources", "chunks"):
            items = result.get(key)
            if not isinstance(items, list):
                continue
            for item in items:
                if not isinstance(item, dict):
                    continue
                cid = str(item.get("chunk_id") or item.get("id") or f"{item.get('filename')}:{item.get('page')}:{len(sources)}")
                if cid in seen_ids:
                    continue
                seen_ids.add(cid)
                sources.append(item)
    return sources


def _build_agent_trace_metadata(execution: AgentExecution) -> tuple[dict, list[str]]:
    trace = execution.trace or []
    input_tokens = sum(int(s.get("input_tokens", 0) or 0) for s in trace if s.get("type") == "llm_call")
    output_tokens = sum(int(s.get("output_tokens", 0) or 0) for s in trace if s.get("type") == "llm_call")
    total_tokens = input_tokens + output_tokens
    gen_ms = sum(float(s.get("latency_ms", 0.0) or 0.0) for s in trace if s.get("type") == "llm_call")
    tool_ms = sum(float(s.get("latency_ms", 0.0) or 0.0) for s in trace if s.get("type") == "tool_call")

    # Estimate cost safely ($0.00 for free/local/unpriced providers)
    cost_usd = 0.0
    try:
        spec = get_spec(execution.provider or "")
        cost_usd = (
            (input_tokens / 1_000_000.0) * spec.input_price_per_million
            + (output_tokens / 1_000_000.0) * spec.output_price_per_million
        )
    except Exception:
        cost_usd = 0.0

    sources = _extract_agent_sources(trace)
    recommended = fallback_recommended_questions(execution.task or "", sources, max_questions=3)
    if not recommended and execution.status == "completed":
        recommended = [
            f"Can you break down the key takeaways from this {AGENTS.get(execution.agent, {}).get('label', 'agent')} run?",
            "What supporting evidence in my uploaded documents backs up these findings?",
            "Turn these findings into a reviewable step-by-step action plan.",
        ]

    meta = build_trace_metadata(
        operation="agent_run",
        query=execution.task or "",
        answer=execution.answer or "",
        provider=execution.provider or "",
        model=execution.model or "",
        generation_mode="agent",
        prompt_version="agent_v1.0",
        usage={
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "total_tokens": total_tokens,
            "cost_usd": round(cost_usd, 8),
            "estimated": total_tokens == 0,
        },
        sources=sources,
        total_ms=float(execution.latency_ms or 0.0),
        retrieval_ms=tool_ms,
        generation_ms=gen_ms,
        recommended_questions=recommended,
        agent_steps=trace,
        trace_id=execution.trace_id or new_trace_id(),
        refused=(execution.status == "failed"),
    )
    return meta, recommended


async def run_agent(
    db: Session,
    user: User,
    *,
    task: str,
    agent: str = "copilot",
    conversation_id: str | None = None,
    document_ids: list[str] | None = None,
    max_iterations: int | None = None,
) -> AgentExecution:
    task = (task or "").strip()
    if not task:
        from app.core.errors import ValidationError

        raise ValidationError("The task is empty.")
    if agent not in AGENTS:
        from app.core.errors import ValidationError

        raise ValidationError(
            f"Unknown agent '{agent}'. Available: {', '.join(AGENTS)}",
            details={"agents": list(AGENTS)},
        )

    config = llm_gateway.resolve_config(db, user)
    if not config.configured:
        raise LLMNotConfiguredError(
            f"The {AGENTS[agent]['label']} needs an LLM provider. Add a key in "
            "Settings → LLM configuration, or set LLM_API_KEY in .env.",
            details={"provider": config.provider, "agent": agent},
        )

    iterations = max_iterations or settings.agent_max_iterations
    execution = AgentExecution(
        user_id=user.id,
        organization_id=user.organization_id,
        agent=agent,
        task=task,
        status="running",
        provider=config.provider,
        model=config.model,
        trace_id=trace_id_var.get() or new_trace_id(),
    )
    db.add(execution)
    db.commit()

    provider = llm_gateway.create_provider(
        config.provider, config.api_key, model=config.model, base_url=config.base_url
    )
    policy = ToolPolicy.for_user(user.role)
    tool_context = ToolContext(
        db=db, user=user, document_ids=document_ids or [], approval_gate=ApprovalGate()
    )
    runtime = AgentRuntime(
        db=db, user=user, provider=provider, config=config, policy=policy,
        tool_context=tool_context, max_iterations=iterations,
    )

    history: list[dict[str, str]] = []
    active_conv = None
    if conversation_id:
        try:
            active_conv = conversations.get_conversation(db, user, conversation_id)
            history = conversations.history_messages(db, active_conv)
        except Exception:
            active_conv = None
            history = []

    started = time.perf_counter()
    state = make_initial_state(f"{task}\n\n{_agent_hint(agent)}", iterations, history=history)

    try:
        state = await run_graph(runtime, state)
    except NexoraError as exc:
        execution.status = "failed"
        execution.error = exc.message
        execution.finished_at = datetime.now(timezone.utc)
        execution.latency_ms = (time.perf_counter() - started) * 1000
        db.commit()
        activity.log_activity(
            db, action="agent.executed", user=user, resource_type="agent",
            resource_id=execution.id, summary=f"{AGENTS[agent]['label']} failed: {exc.message[:150]}",
            status="error",
        )
        raise
    except Exception as exc:
        execution.status = "failed"
        execution.error = f"{type(exc).__name__}: {exc}"
        execution.finished_at = datetime.now(timezone.utc)
        db.commit()
        logger.exception("Agent %s crashed", agent)
        raise
    finally:
        await provider.aclose()

    latency = (time.perf_counter() - started) * 1000
    trace = state.get("trace", [])
    tools_used = state.get("tools_used", [])
    error = state.get("error", "")

    for step in trace:
        if step.get("type") == "tool_call":
            db.add(ToolExecution(
                execution_id=execution.id,
                tool_name=step.get("tool", ""),
                arguments=step.get("arguments", {}),
                result=step.get("result", {}) or {"error": step.get("error", "")},
                status="success" if step.get("ok") else "error",
                error=step.get("error", ""),
                risk_level=step.get("risk_level", "low"),
                latency_ms=step.get("latency_ms", 0.0),
            ))

    execution.status = "failed" if error else "completed"
    execution.answer = state.get("final_answer", "")
    execution.iterations = state.get("iterations", 0)
    execution.tools_used = tools_used
    execution.trace = trace
    execution.error = error[:2000]
    execution.latency_ms = latency
    execution.finished_at = datetime.now(timezone.utc)
    db.commit()

    trace_meta, _ = _build_agent_trace_metadata(execution)
    record_pipeline_trace(
        trace_meta,
        question=task,
        answer_preview=execution.answer or "",
        execution_id=execution.id,
    )

    # Persist multi-turn conversation history for continuous agent chat
    try:
        conv = active_conv or conversations.ensure_conversation(
            db,
            user,
            conversation_id,
            question=task,
            document_id=document_ids[0] if document_ids else None,
            provider=config.provider,
            model=config.model,
        )
        conversations.add_message(db, conv, role="user", content=task)
        conversations.add_message(
            db,
            conv,
            role="assistant",
            content=execution.answer or execution.error or "",
            provider=config.provider,
            model=config.model,
            latency_ms=latency,
            generation_mode="agent",
            trace_id=execution.trace_id or "",
        )
        execution._conversation_id = conv.id  # transient attribute for response
    except Exception as exc:
        logger.warning("Could not persist agent conversation turn: %s", exc)
        execution._conversation_id = conversation_id

    activity.log_activity(
        db, action="agent.executed", user=user, resource_type="agent", resource_id=execution.id,
        summary=f"{AGENTS[agent]['label']}: {execution.iterations} step(s), "
                f"{len(tools_used)} tool call(s)",
        details={"tools": tools_used, "latency_ms": round(latency, 1)},
        status="error" if error else "success",
    )
    return execution


def serialise_execution(
    db: Session,
    execution: AgentExecution,
    *,
    include_internal: bool = True,
) -> dict:
    trace_meta, recommended = _build_agent_trace_metadata(execution)
    conv_id = getattr(execution, "_conversation_id", None)
    base = {
        "id": execution.id,
        "conversation_id": conv_id,
        "agent": execution.agent,
        "agent_label": AGENTS.get(execution.agent, {}).get("label", execution.agent),
        "task": execution.task,
        "status": execution.status,
        "answer": execution.answer,
        "iterations": execution.iterations if include_internal else 0,
        "tools_used": (execution.tools_used or []) if include_internal else [],
        "trace": (execution.trace or []) if include_internal else [],
        "error": execution.error,
        "provider": execution.provider if include_internal else "",
        "model": execution.model if include_internal else "",
        "latency_ms": round(execution.latency_ms, 1) if include_internal else 0.0,
        "engine": engine_name() if include_internal else "",
        "started_at": execution.started_at.isoformat() if execution.started_at else None,
        "finished_at": execution.finished_at.isoformat() if execution.finished_at else None,
        "tool_executions": [],
        "recommended_questions": recommended,
        "trace_metadata": trace_meta if include_internal else {},
    }
    if include_internal:
        tool_rows = (
            db.query(ToolExecution)
            .filter(ToolExecution.execution_id == execution.id)
            .order_by(ToolExecution.created_at)
            .all()
        )
        base["tool_executions"] = [
            {
                "tool": row.tool_name,
                "arguments": row.arguments,
                "result": row.result,
                "status": row.status,
                "error": row.error,
                "risk_level": row.risk_level,
                "latency_ms": round(row.latency_ms, 1),
                "created_at": row.created_at.isoformat() if row.created_at else None,
            }
            for row in tool_rows
        ]
    return base


def tool_catalogue() -> list[dict]:
    from app.db.database import SessionLocal
    from app.db.models import ToolRegistryEntry

    definitions = {tool["name"]: tool for tool in registry.as_dicts()}
    try:
        db = SessionLocal()
        try:
            rows = db.query(ToolRegistryEntry).all()
            for row in rows:
                entry = definitions.get(row.name)
                if entry:
                    entry["enabled"] = row.enabled
                    entry["risk_level"] = row.risk_level
                    entry["version"] = row.version
        finally:
            db.close()
    except Exception as exc:  # the registry still answers without the DB
        logger.warning("Could not read persisted tool settings: %s", exc)
    return list(definitions.values())
