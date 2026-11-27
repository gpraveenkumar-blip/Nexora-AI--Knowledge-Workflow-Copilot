"""Tests for structured pipeline trace metadata, $0.00-safe cost estimation,
and context-grounded recommended next questions.
"""
from __future__ import annotations

from types import SimpleNamespace

from app.observability import tracing
from app.rag.prompts import (
    NEXT_QUESTIONS_MARKER,
    fallback_recommended_questions,
    parse_answer_and_questions,
    rag_system_prompt,
)
from app.schemas.api import AgentExecutionResponse, ChatResponse, MessageResponse


def test_parse_answer_and_questions_strips_marker_and_extracts_list():
    raw = (
        "Machine Learning learns patterns from data [1].\n\n"
        f"{NEXT_QUESTIONS_MARKER}\n"
        "- What is the difference between supervised and unsupervised learning?\n"
        "- How are training and test datasets split in ML?\n"
        "- What evaluation metrics are covered in the PDF\n"
    )
    answer, questions = parse_answer_and_questions(raw)
    assert answer == "Machine Learning learns patterns from data [1]."
    assert NEXT_QUESTIONS_MARKER not in answer
    assert len(questions) == 3
    assert all(q.endswith("?") for q in questions)


def test_parse_answer_without_marker_returns_empty_questions():
    answer, questions = parse_answer_and_questions("Employees get 24 days [1].")
    assert answer == "Employees get 24 days [1]."
    assert questions == []


def test_fallback_recommended_questions_are_grounded_in_hits():
    hits = [
        SimpleNamespace(
            chunk=SimpleNamespace(
                filename="ml_fundamentals.pdf",
                page=1,
                text="Supervised Learning trains models using labeled datasets such as Regression and Classification.",
            )
        ),
        SimpleNamespace(
            chunk=SimpleNamespace(
                filename="ml_fundamentals.pdf",
                page=2,
                text="Gradient Descent optimizes the loss function iteratively across epochs.",
            )
        ),
    ]
    questions = fallback_recommended_questions("What is Machine Learning?", hits, max_questions=3)
    assert len(questions) == 3
    assert all(q.endswith("?") for q in questions)
    joined = " ".join(questions).lower()
    assert "ml_fundamentals.pdf" in joined or "supervised" in joined or "gradient" in joined


def test_rag_system_prompt_contains_next_questions_marker():
    prompt = rag_system_prompt()
    assert NEXT_QUESTIONS_MARKER in prompt


def test_tokenize_breakdown_returns_segments_and_ids():
    data = tracing.tokenize_breakdown("What is Machine Learning?")
    assert data["word_count"] == 4
    assert data["token_count"] == 5  # 4 words + '?'
    assert len(data["tokens"]) == 5
    assert data["tokens"][0]["text"] == "What"
    assert isinstance(data["tokens"][0]["id"], int)


def test_cost_metadata_handles_free_and_local_models_cleanly():
    free = tracing.build_cost_metadata(
        {"input_tokens": 120, "output_tokens": 80, "cost_usd": 0.0},
        provider="groq",
        model="llama-3.3-70b-versatile",
        generation_mode="llm",
    )
    assert free["cost_usd"] == 0.0
    assert free["formatted"] == "$0.00"
    assert free["is_free_or_local"] is True

    paid = tracing.build_cost_metadata(
        {"input_tokens": 1000, "output_tokens": 500, "cost_usd": 0.00045},
        provider="openai",
        model="gpt-4o-mini",
        generation_mode="llm",
    )
    assert paid["cost_usd"] == 0.00045
    assert paid["formatted"] == "$0.00045"
    assert paid["is_free_or_local"] is False


def test_build_and_persist_pipeline_trace_round_trip(tmp_path, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "trace_dir", str(tmp_path / "traces"))
    meta = tracing.build_trace_metadata(
        operation="rag_chat",
        query="What is Machine Learning?",
        answer="ML uses data to learn patterns [1].",
        provider="groq",
        model="llama-3.3-70b-versatile",
        generation_mode="llm",
        prompt_version="rag_v1.1",
        usage={"input_tokens": 150, "output_tokens": 45, "total_tokens": 195, "cost_usd": 0.0},
        sources=[{
            "chunk_id": "chk-ml-001",
            "document_id": "doc-1",
            "filename": "ml_fundamentals.pdf",
            "page": 1,
            "chunk_index": 0,
            "dense_score": 0.89,
            "sparse_score": 4.2,
            "fused_score": 0.032,
            "text": "Machine Learning is a subfield of AI.",
        }],
        total_ms=420.5,
        retrieval_ms=35.2,
        generation_ms=385.3,
        recommended_questions=["What is supervised learning?"],
    )
    assert meta["trace_id"].startswith("tr-")
    assert meta["cost"]["formatted"] == "$0.00"
    assert meta["retrieval"]["vector_ids"] == ["chk-ml-001"]
    assert meta["tokenization"]["total_tokens"] == 195

    tracing.record_pipeline_trace(meta, question="What is Machine Learning?", answer_preview="ML uses data")
    loaded = tracing.read_pipeline_traces(limit=10)
    assert len(loaded) == 1
    assert loaded[0]["trace_id"] == meta["trace_id"]
    found = tracing.find_pipeline_trace(meta["trace_id"])
    assert found is not None
    assert found["retrieval"]["vector_ids"] == ["chk-ml-001"]


def test_api_response_schemas_accept_trace_metadata_and_recommendations():
    chat = ChatResponse(
        conversation_id="c1",
        answer="Test answer [1].",
        recommended_questions=["Next question?"],
        trace_metadata={"trace_id": "tr-123", "cost": {"formatted": "$0.00"}},
    )
    assert chat.recommended_questions == ["Next question?"]
    assert chat.trace_metadata["trace_id"] == "tr-123"

    msg = MessageResponse(
        id="m1",
        role="assistant",
        content="Test",
        trace_id="tr-123",
        recommended_questions=["Next?"],
        trace_metadata={"trace_id": "tr-123"},
    )
    assert msg.trace_id == "tr-123"

    agent = AgentExecutionResponse(
        id="a1",
        agent="copilot",
        task="Summarize",
        status="completed",
        recommended_questions=["Follow-up?"],
        trace_metadata={"trace_id": "tr-456"},
    )
    assert agent.trace_metadata["trace_id"] == "tr-456"
