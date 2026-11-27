"""Grounded generation: retrieval → prompt → answer → citation validation.

The model is replaced by a fake provider, so these tests are deterministic and
free.  What they assert is the behaviour that matters: evidence reaches the
prompt, citations are checked against what was actually retrieved, and an
unsupported question is refused instead of answered.
"""
from __future__ import annotations

import pytest

from app.core.ids import new_id
from app.db.models import Document, DocumentChunk
from app.llm.schemas import LLMResponse, Usage
from app.rag import generator
from app.rag.citations import check_citations, used_citations, verify_page_claims
from app.rag.prompts import REFUSAL_SENTENCE
from app.services import llm_gateway
from app.services.knowledge_index import get_index, reset_index

CHUNKS = [
    (1, "Annual leave entitlement is 24 days per calendar year. "
        "Up to 10 unused days may be carried over."),
    (2, "The reimbursement limit for home internet is 1500 rupees per month."),
    (3, "Multi-factor authentication is mandatory on every company account."),
]


class FakeProvider:
    """Stands in for a real adapter: returns whatever the test scripts."""

    def __init__(self, text: str, *, tool_calls=None, model: str = "fake-model") -> None:
        self.text = text
        self.model = model
        self.tool_calls = tool_calls or []
        self.calls: list = []

    async def chat(self, request):
        self.calls.append(request)
        return LLMResponse(
            text=self.text,
            provider="groq",
            model=self.model,
            usage=Usage(input_tokens=120, output_tokens=30, total_tokens=150, cost_usd=0.0001),
            tool_calls=self.tool_calls,
            latency_ms=12.0,
        )

    async def aclose(self) -> None:
        return None


@pytest.fixture()
def seeded(db, user):
    """One indexed document with three chunks, wired into the live index."""
    document = Document(
        id=new_id(), organization_id=user.organization_id, owner_id=user.id,
        filename="employee_handbook.pdf", content_hash=new_id(),
        page_count=3, chunk_count=len(CHUNKS), status="indexed",
        embedding_fingerprint="hashing:hashing-bow-v1:256",
    )
    db.add(document)
    db.commit()

    for index, (page, text) in enumerate(CHUNKS):
        db.add(DocumentChunk(
            id=new_id(), document_id=document.id, owner_id=user.id, page_number=page,
            chunk_index=index, text=text, filename=document.filename,
        ))
    db.commit()

    reset_index()
    get_index().rebuild(db)
    yield document
    reset_index()


@pytest.fixture()
def fake_llm(monkeypatch):
    """Patch the gateway so no network call is made."""
    holder: dict = {}

    def install(text: str, **kwargs) -> FakeProvider:
        provider = FakeProvider(text, **kwargs)
        holder["provider"] = provider
        monkeypatch.setattr(llm_gateway, "create_provider",
                            lambda *args, **kwargs: provider)
        return provider

    return install


# ------------------------------------------------------------- citations
def test_citation_checker_flags_out_of_range_markers():
    check = check_citations("The limit is 1500 [2] and also [9].", sources_available=3)
    assert check.cited == [2]
    assert check.invalid == [9]
    assert check.valid is False


def test_citation_checker_accepts_a_clean_answer():
    check = check_citations("Leave is 24 days [1].", sources_available=3)
    assert check.cited == [1] and check.invalid == []
    assert check.valid is True


def test_used_citations_keeps_only_cited_sources():
    citations = [{"source_number": 1, "page": 1}, {"source_number": 2, "page": 2}]
    kept = used_citations("See [2].", citations)
    assert [item["source_number"] for item in kept] == [2]


def test_fabricated_page_number_is_detected():
    citations = [{"page": 3}]
    assert verify_page_claims("As stated on page 7.", citations) == [7]


# ------------------------------------------------------------- retrieval
def test_retrieval_reaches_the_right_page(db, user, seeded):
    hits = generator.retrieve(db, user, "How many days of annual leave?")
    assert hits
    assert hits[0].chunk.page == 1


def test_retrieval_is_scoped_to_the_owner(db, user, seeded):
    from app.core.security import hash_password
    from app.db.models import User

    stranger = User(organization_id=user.organization_id, email=f"stranger-{new_id()[:6]}@x.com",
                    password_hash=hash_password("Password123"), role="user")
    db.add(stranger)
    db.commit()

    assert generator.retrieve(db, stranger, "annual leave") == []


# -------------------------------------------------------------- answering
async def test_answer_cites_the_evidence_it_used(db, user, seeded, fake_llm):
    fake_llm("Employees get 24 days of annual leave [1].")
    result = await generator.answer_question(db, user, "How many days of annual leave?")

    assert result["generation_mode"] == "llm"
    assert result["refused"] is False
    assert "[1]" in result["answer"]
    assert result["citations"]
    assert result["citations"][0]["page"] == 1
    assert result["citation_check"]["valid"] is True
    assert result["usage"]["input_tokens"] == 120


async def test_prompt_contains_numbered_evidence_and_the_refusal_rule(db, user, seeded, fake_llm):
    provider = fake_llm("24 days [1].")
    await generator.answer_question(db, user, "How many days of annual leave?")

    request = provider.calls[0]
    system = next(m for m in request.messages if m.role == "system").content
    user_prompt = next(m for m in request.messages if m.role == "user").content
    assert REFUSAL_SENTENCE[:30] in system
    assert "[1]" in user_prompt and "page: 1" in user_prompt
    assert "annual leave" in user_prompt.lower()


async def test_model_refusal_is_passed_through_without_citations(db, user, seeded, fake_llm):
    fake_llm(REFUSAL_SENTENCE)
    result = await generator.answer_question(db, user, "What is the annual leave policy?")
    assert result["refused"] is True
    assert result["citations"] == []
    assert result["answer"] == REFUSAL_SENTENCE


async def test_invalid_citation_is_reported_not_hidden(db, user, seeded, fake_llm):
    fake_llm("Leave is 24 days [7].")
    result = await generator.answer_question(db, user, "How many days of annual leave?")
    assert result["citation_check"]["invalid"] == [7]
    assert result["citation_check"]["valid"] is False


async def test_answer_without_any_citation_keeps_sources_for_verification(db, user, seeded, fake_llm):
    fake_llm("Employees receive twenty four days.")
    result = await generator.answer_question(db, user, "How many days of annual leave?")
    assert result["citations"], "sources must still be attached"
    assert result["citation_check"]["has_citation"] is False


async def test_unanswerable_question_is_refused_without_calling_the_model(db, user, seeded, fake_llm):
    provider = fake_llm("should never be called")
    result = await generator.answer_question(db, user, "Who won the football world cup in 1998?")

    assert result["refused"] is True
    assert result["generation_mode"] == "refusal"
    assert result["citations"] == []
    assert provider.calls == [], "no model call should happen without evidence"


async def test_no_provider_returns_a_labelled_extractive_answer(db, user, seeded, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "llm_api_key", "")
    monkeypatch.setattr(settings, "allow_extractive_fallback", True)

    result = await generator.answer_question(db, user, "How many days of annual leave?")
    assert result["generation_mode"] == "extractive_fallback"
    assert "not model-generated" in result["generation_note"]
    assert "[1]" in result["answer"]


async def test_no_provider_and_no_fallback_raises_a_configuration_error(db, user, seeded, monkeypatch):
    from app.core.config import settings
    from app.core.errors import LLMNotConfiguredError

    monkeypatch.setattr(settings, "llm_api_key", "")
    monkeypatch.setattr(settings, "allow_extractive_fallback", False)

    with pytest.raises(LLMNotConfiguredError):
        await generator.answer_question(db, user, "How many days of annual leave?")


async def test_streaming_emits_sources_tokens_and_done(db, user, seeded, monkeypatch):
    from app.llm.schemas import StreamEvent

    async def fake_stream(db_, user_, request, *, operation="chat", config=None):
        yield StreamEvent(type="token", text="24 days ")
        yield StreamEvent(type="token", text="per year [1].")
        yield StreamEvent(type="usage", usage=Usage(input_tokens=100, output_tokens=8))
        yield StreamEvent(type="done", text="24 days per year [1].")

    monkeypatch.setattr(llm_gateway, "stream", fake_stream)

    frames = [frame async for frame in generator.stream_answer(
        db, user, "How many days of annual leave?")]
    events = [frame["event"] for frame in frames]
    assert events[0] == "sources"
    assert "token" in events
    assert events[-1] == "done"
    assert frames[-1]["data"]["citation_check"]["cited"] == [1]
