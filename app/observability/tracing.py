"""Request tracing and structured RAG/Agent pipeline observability.

Every request gets a trace id; every meaningful stage inside it gets a span.
Low-level span events are appended to ``storage/traces/traces.jsonl`` while
structured per-turn pipeline metadata (tokenization breakdown, chunking
parameters, retrieved vector IDs & scores, latency stages, and $0.00-safe cost
estimation) is persisted to ``storage/traces/pipeline_traces.jsonl`` so both the
inline chat expander and the dedicated Observability tab render live telemetry.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.core.logging import request_id_var, trace_id_var
from app.core.text import approx_tokens, truncate

_TOKEN_PIECE = re.compile(r"[A-Za-z0-9_]+|[^\sA-Za-z0-9_]")


def trace_file() -> Path:
    path = settings.resolve(settings.trace_dir) / "traces.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def pipeline_trace_file() -> Path:
    path = settings.resolve(settings.trace_dir) / "pipeline_traces.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _write(event: dict[str, Any]) -> None:
    try:
        with trace_file().open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(event, default=str) + "\n")
    except OSError:  # tracing must never break a request
        pass


def new_trace_id() -> str:
    return f"tr-{uuid.uuid4().hex[:16]}"


@contextmanager
def start_trace(operation: str, **attributes: Any) -> Iterator[dict[str, Any]]:
    """Open a trace, bind it to the current context, and record its duration."""
    trace_id = trace_id_var.get() or new_trace_id()
    token = trace_id_var.set(trace_id)
    started = time.perf_counter()
    record: dict[str, Any] = {"trace_id": trace_id, **attributes}
    error = ""
    try:
        yield record
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        trace_id_var.reset(token)
        _write({
            "type": "trace",
            "operation": operation,
            "trace_id": trace_id,
            "request_id": request_id_var.get(),
            "started_at": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "latency_ms": round((time.perf_counter() - started) * 1000, 1),
            "status": "error" if error else "success",
            "error": error,
            **{key: value for key, value in record.items() if key != "trace_id"},
        })


@contextmanager
def start_span(name: str, **attributes: Any) -> Iterator[dict[str, Any]]:
    """A stage inside the current trace (retrieval, generation, tool call...)."""
    started = time.perf_counter()
    error = ""
    try:
        yield {}
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        _write({
            "type": "span",
            "span": name,
            "trace_id": trace_id_var.get(),
            "request_id": request_id_var.get(),
            "latency_ms": round((time.perf_counter() - started) * 1000, 1),
            "status": "error" if error else "success",
            "error": error,
            **attributes,
        })


def read_traces(limit: int = 200) -> list[dict[str, Any]]:
    """Most recent trace events, newest first."""
    path = trace_file()
    if not path.exists():
        return []
    events: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return list(reversed(events[-limit:]))


def trace_summary(limit: int = 500) -> dict[str, Any]:
    events = read_traces(limit)
    traces = [event for event in events if event.get("type") == "trace"]
    spans = [event for event in events if event.get("type") == "span"]
    by_span: dict[str, list[float]] = {}
    for span in spans:
        by_span.setdefault(span.get("span", "unknown"), []).append(float(span.get("latency_ms", 0)))
    return {
        "events": len(events),
        "traces": len(traces),
        "spans": len(spans),
        "span_latency_ms": {
            name: {"count": len(values), "mean": round(sum(values) / len(values), 1)}
            for name, values in sorted(by_span.items())
        },
        "recent": events[:40],
    }


# -------------------------------------------- structured pipeline trace metadata
def tokenize_breakdown(text: str, *, max_pieces: int = 48) -> dict[str, Any]:
    """Produce a transparent, deterministic query token breakdown for observability UI.

    Uses word/punctuation splitting with stable token IDs so users can inspect how
    a prompt is segmented without downloading external tokenizer binaries.
    """
    cleaned = (text or "").strip()
    pieces = _TOKEN_PIECE.findall(cleaned)
    tokens: list[dict[str, Any]] = []
    for index, piece in enumerate(pieces[:max_pieces]):
        stable_id = int(hashlib.blake2b(piece.lower().encode("utf-8"), digest_size=2).hexdigest(), 16) % 50000
        tokens.append({"index": index, "text": piece, "id": stable_id})
    word_count = len(re.findall(r"[A-Za-z0-9_]+", cleaned))
    return {
        "tokens": tokens,
        "truncated": len(pieces) > max_pieces,
        "token_count": len(pieces),
        "word_count": word_count,
        "char_count": len(cleaned),
        "approx_llm_tokens": approx_tokens(cleaned) if cleaned else 0,
    }


def _format_usd(amount: float) -> str:
    if amount <= 0.0:
        return "$0.00"
    if amount < 0.0001:
        return f"${amount:.6f}"
    if amount < 0.01:
        return f"${amount:.5f}"
    return f"${amount:,.4f}".rstrip("0").rstrip(".")


def build_cost_metadata(
    usage: dict[str, Any] | None,
    *,
    provider: str = "",
    model: str = "",
    generation_mode: str = "",
) -> dict[str, Any]:
    """Return a $0.00-safe cost summary for free, local, and metered providers."""
    usage = usage or {}
    raw_cost = usage.get("cost_usd", 0.0)
    try:
        cost_usd = max(0.0, float(raw_cost or 0.0))
    except (TypeError, ValueError):
        cost_usd = 0.0

    is_free_or_local = (
        cost_usd == 0.0
        or generation_mode in {"extractive_fallback", "refusal"}
        or not provider
        or ":free" in (model or "").lower()
    )

    if generation_mode == "extractive_fallback":
        note = "Extractive fallback mode — no external LLM API cost ($0.00)."
        tier = "local-extractive"
    elif generation_mode == "refusal":
        note = "Deterministic retrieval refusal — no LLM generation cost ($0.00)."
        tier = "refusal-no-call"
    elif cost_usd == 0.0:
        note = "Free tier, local model, or zero-priced provider ($0.00)."
        tier = "free-or-local"
    else:
        note = "Estimated from published per-million provider token rates."
        tier = "metered-estimate"

    return {
        "cost_usd": round(cost_usd, 8),
        "formatted": _format_usd(cost_usd),
        "is_free_or_local": is_free_or_local,
        "pricing_tier": tier,
        "provider": provider or "local",
        "model": model or "",
        "note": note,
    }


def _safe_embedding_metadata() -> dict[str, Any]:
    try:
        from app.rag.embeddings import embedding_status

        info = embedding_status()
        return {
            "provider": info.get("provider", ""),
            "model": info.get("model", ""),
            "dimension": int(info.get("dimension", 0) or 0),
            "fingerprint": info.get("fingerprint", ""),
            "local_transformer": bool(info.get("local_transformer", False)),
            "cost_usd": 0.0,
            "cost_formatted": "$0.00",
        }
    except Exception:
        return {
            "provider": settings.embedding_provider,
            "model": settings.embedding_model,
            "dimension": settings.embedding_dim or 0,
            "fingerprint": "",
            "local_transformer": False,
            "cost_usd": 0.0,
            "cost_formatted": "$0.00",
        }


def _safe_reranker_label() -> str:
    if not settings.enable_reranker:
        return "disabled"
    try:
        from app.rag.retrieval import reranker_label

        return reranker_label()
    except Exception:
        return "enabled"


def _normalise_chunks(sources: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    chunks: list[dict[str, Any]] = []
    for rank, item in enumerate(sources or [], start=1):
        chunk_id = str(item.get("chunk_id") or item.get("id") or f"chunk-{rank}")
        text = str(item.get("text") or item.get("preview") or item.get("excerpt") or "")
        chunks.append({
            "rank": rank,
            "chunk_id": chunk_id,
            "vector_id": chunk_id,
            "document_id": str(item.get("document_id") or ""),
            "filename": str(item.get("filename") or ""),
            "page": int(item.get("page") or 0),
            "chunk_index": int(item.get("chunk_index") or 0),
            "dense_score": round(float(item.get("dense_score", item.get("score", 0.0)) or 0.0), 4),
            "sparse_score": round(float(item.get("sparse_score", 0.0) or 0.0), 4),
            "fused_score": round(float(item.get("fused_score", 0.0) or 0.0), 5),
            "rerank_score": (
                round(float(item["rerank_score"]), 4)
                if item.get("rerank_score") is not None else None
            ),
            "dense_rank": item.get("dense_rank"),
            "sparse_rank": item.get("sparse_rank"),
            "preview": truncate(text.replace("\n", " ").strip(), 320),
        })
    return chunks


def build_trace_metadata(
    *,
    operation: str,
    query: str,
    answer: str = "",
    provider: str = "",
    model: str = "",
    generation_mode: str = "",
    prompt_version: str = "",
    usage: dict[str, Any] | None = None,
    sources: list[dict[str, Any]] | None = None,
    total_ms: float = 0.0,
    retrieval_ms: float = 0.0,
    generation_ms: float = 0.0,
    top_k: int | None = None,
    citation_check: dict[str, Any] | None = None,
    recommended_questions: list[str] | None = None,
    agent_steps: list[dict[str, Any]] | None = None,
    trace_id: str | None = None,
    refused: bool = False,
) -> dict[str, Any]:
    """Assemble the unified trace_metadata payload for chat and agent responses."""
    active_trace_id = trace_id or trace_id_var.get() or new_trace_id()
    usage_dict = dict(usage or {})
    input_tokens = int(usage_dict.get("input_tokens", 0) or 0)
    output_tokens = int(usage_dict.get("output_tokens", 0) or 0)
    total_tokens = int(usage_dict.get("total_tokens", 0) or (input_tokens + output_tokens))
    estimated = bool(usage_dict.get("estimated", False))

    query_breakdown = tokenize_breakdown(query)
    if total_tokens == 0 and (query or answer) and generation_mode == "extractive_fallback":
        input_tokens = query_breakdown["approx_llm_tokens"]
        output_tokens = approx_tokens(answer) if answer else 0
        total_tokens = input_tokens + output_tokens
        estimated = True

    chunks = _normalise_chunks(sources)
    cost_meta = build_cost_metadata(
        usage_dict, provider=provider, model=model, generation_mode=generation_mode
    )

    return {
        "trace_id": active_trace_id,
        "request_id": request_id_var.get(),
        "operation": operation,
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        "provider": provider or "",
        "model": model or "",
        "generation_mode": generation_mode or "",
        "prompt_version": prompt_version or "",
        "refused": bool(refused),
        "latency": {
            "total_ms": round(max(0.0, float(total_ms or 0.0)), 1),
            "retrieval_ms": round(max(0.0, float(retrieval_ms or 0.0)), 1),
            "generation_ms": round(max(0.0, float(generation_ms or 0.0)), 1),
        },
        "tokenization": {
            "query_text": truncate(query, 300),
            "query_tokens": query_breakdown["tokens"],
            "query_token_count": query_breakdown["token_count"],
            "query_word_count": query_breakdown["word_count"],
            "query_char_count": query_breakdown["char_count"],
            "truncated": query_breakdown["truncated"],
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "total_tokens": total_tokens,
            "estimated": estimated,
            "tokenizer_mode": (
                "approx-estimate" if estimated else ("provider-reported" if total_tokens > 0 else "no-llm-call")
            ),
        },
        "chunking": {
            "chunk_size": settings.chunk_size,
            "chunk_overlap": settings.chunk_overlap,
            "retrieval_top_k": settings.retrieval_top_k,
            "final_top_k": top_k or settings.final_top_k,
            "rrf_k": settings.rrf_k,
            "min_score": settings.min_score,
            "reranker_enabled": settings.enable_reranker,
            "reranker": _safe_reranker_label(),
        },
        "embeddings": _safe_embedding_metadata(),
        "retrieval": {
            "chunks_retrieved": len(chunks),
            "vector_ids": [c["vector_id"] for c in chunks],
            "chunks": chunks,
        },
        "cost": cost_meta,
        "citation_check": citation_check or {},
        "recommended_questions": list(recommended_questions or []),
        "agent_steps": list(agent_steps or []),
    }


def record_pipeline_trace(
    trace_metadata: dict[str, Any],
    *,
    question: str = "",
    answer_preview: str = "",
    conversation_id: str = "",
    message_id: str = "",
    execution_id: str = "",
) -> None:
    """Persist a structured pipeline trace snapshot for the Observability inspector."""
    if not trace_metadata:
        return
    record = {
        "trace_id": trace_metadata.get("trace_id", ""),
        "operation": trace_metadata.get("operation", ""),
        "timestamp": trace_metadata.get("timestamp", datetime.now(timezone.utc).isoformat(timespec="milliseconds")),
        "question": truncate(question, 240),
        "answer_preview": truncate(answer_preview.replace("\n", " "), 240),
        "conversation_id": conversation_id,
        "message_id": message_id,
        "execution_id": execution_id,
        "trace_metadata": trace_metadata,
    }
    try:
        with pipeline_trace_file().open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, default=str) + "\n")
    except OSError:
        pass


def read_pipeline_traces(limit: int = 50) -> list[dict[str, Any]]:
    """Newest-first list of detailed RAG & Agent pipeline trace records."""
    path = pipeline_trace_file()
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    try:
        with path.open("r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    except OSError:
        return []
    return list(reversed(rows[-limit:]))


def find_pipeline_trace(trace_id: str) -> dict[str, Any] | None:
    """Find the most recent pipeline trace matching ``trace_id``."""
    if not trace_id:
        return None
    for row in read_pipeline_traces(limit=250):
        if row.get("trace_id") == trace_id:
            return row.get("trace_metadata") or None
    return None
