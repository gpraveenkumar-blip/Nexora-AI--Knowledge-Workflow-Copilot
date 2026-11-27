"""Request and response models for the API.

Pydantic validates every request before it reaches a service, and the response
models document the contract the frontend relies on.  Validation errors come back
as ``422`` with the field path, never as a stack trace.
"""
from __future__ import annotations

import re
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

_EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
                       r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$")


def _normalise_email(value: str) -> str:
    """Validate and lower-case an email address.

    ``pydantic.EmailStr`` is not used: it rejects special-use domains such as
    ``.local`` or ``.internal``, which a self-hosted deployment legitimately uses
    for its own accounts (the bootstrap admin, the X-API-Key service identity).
    This check still requires a local part, an ``@`` and a dotted domain, so
    typos are rejected, but an intranet address is accepted.
    """
    candidate = (value or "").strip().lower()
    if len(candidate) > 254 or not _EMAIL_RE.match(candidate):
        raise ValueError("Enter a valid email address, for example name@company.com")
    return candidate


EmailAddress = Annotated[str, Field(max_length=254)]


class ApiModel(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")


# ------------------------------------------------------------------- auth
class RegisterRequest(ApiModel):
    email: EmailAddress
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(default="", max_length=160)

    @field_validator("email")
    @classmethod
    def _check_email(cls, value: str) -> str:
        return _normalise_email(value)

    @field_validator("password")
    @classmethod
    def _password_strength(cls, value: str) -> str:
        if value.isdigit() or value.isalpha():
            raise ValueError("Use at least one letter and one number")
        return value


class LoginRequest(ApiModel):
    # Sign-in only has to match an account that already exists, so the address is
    # normalised rather than rejected: an operator bootstrapped as
    # ``admin@nexora.local`` must be able to sign in to their own installation.
    email: EmailAddress
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def _check_email(cls, value: str) -> str:
        return (value or "").strip().lower()


class ProfileUpdateRequest(ApiModel):
    full_name: str = Field(min_length=1, max_length=160)


class PasswordChangeRequest(ApiModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def _new_password_strength(cls, value: str) -> str:
        if value.isdigit() or value.isalpha():
            raise ValueError("Use at least one letter and one number")
        return value


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserResponse


class RefreshRequest(ApiModel):
    refresh_token: str


class UserResponse(BaseModel):
    id: str
    email: str
    full_name: str
    role: str
    organization_id: str | None = None
    is_active: bool = True
    created_at: str | None = None


TokenResponse.model_rebuild()


# -------------------------------------------------------------- documents
class DocumentResponse(BaseModel):
    id: str
    filename: str
    status: str
    page_count: int
    chunk_count: int
    size_bytes: int
    error: str = ""
    scanned_pages: list[int] = Field(default_factory=list)
    ocr_applied: bool = False
    embedding_fingerprint: str = ""
    owner_id: str = ""
    meta: dict[str, Any] = Field(default_factory=dict)
    created_at: str | None = None
    indexed_at: str | None = None


class DocumentListResponse(BaseModel):
    documents: list[DocumentResponse]
    total: int
    limit: int
    offset: int


class UploadResponse(BaseModel):
    documents: list[DocumentResponse]
    failed: list[dict[str, str]] = Field(default_factory=list)


# ------------------------------------------------------------------- chat
class ChatRequestModel(ApiModel):
    question: str = Field(min_length=1, max_length=4000)
    conversation_id: str | None = None
    document_ids: list[str] = Field(default_factory=list, max_length=20)
    top_k: int | None = Field(default=None, ge=1, le=20)
    provider: str | None = None
    model: str | None = None


class CitationModel(BaseModel):
    source_number: int
    document_id: str
    filename: str
    page: int
    chunk_id: str = ""
    excerpt: str = ""
    score: float = 0.0


class ChatResponse(BaseModel):
    conversation_id: str
    message_id: str | None = None
    answer: str
    refused: bool = False
    refusal_reason: str = ""
    citations: list[CitationModel] = Field(default_factory=list)
    sources: list[dict[str, Any]] = Field(default_factory=list)
    chunks_retrieved: int = 0
    generation_mode: str = ""
    generation_note: str = ""
    provider: str = ""
    model: str = ""
    usage: dict[str, Any] = Field(default_factory=dict)
    latency_ms: float = 0.0
    prompt_version: str = ""
    citation_check: dict[str, Any] = Field(default_factory=dict)
    recommended_questions: list[str] = Field(default_factory=list)
    trace_metadata: dict[str, Any] = Field(default_factory=dict)


class ConversationSummary(BaseModel):
    id: str
    title: str
    document_id: str | None = None
    provider: str = ""
    model: str = ""
    message_count: int = 0
    created_at: str | None = None
    updated_at: str | None = None


class MessageResponse(BaseModel):
    id: str
    role: str
    content: str
    citations: list[dict[str, Any]] = Field(default_factory=list)
    provider: str = ""
    model: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: float = 0.0
    chunk_count: int = 0
    refused: bool = False
    generation_mode: str = ""
    trace_id: str = ""
    recommended_questions: list[str] = Field(default_factory=list)
    trace_metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: str | None = None


class ConversationDetail(BaseModel):
    conversation: ConversationSummary
    messages: list[MessageResponse]


class RenameConversationRequest(ApiModel):
    title: str = Field(min_length=1, max_length=200)


# ----------------------------------------------------------------- agents
class AgentRunRequest(ApiModel):
    task: str = Field(min_length=3, max_length=4000)
    agent: str = Field(default="copilot", max_length=48)
    conversation_id: str | None = None
    document_ids: list[str] = Field(default_factory=list, max_length=20)
    max_iterations: int | None = Field(default=None, ge=1, le=12)


class AgentExecutionResponse(BaseModel):
    id: str
    conversation_id: str | None = None
    agent: str
    agent_label: str = ""
    task: str
    status: str
    answer: str = ""
    iterations: int = 0
    tools_used: list[str] = Field(default_factory=list)
    trace: list[dict[str, Any]] = Field(default_factory=list)
    error: str = ""
    provider: str = ""
    model: str = ""
    latency_ms: float = 0.0
    engine: str = ""
    started_at: str | None = None
    finished_at: str | None = None
    tool_executions: list[dict[str, Any]] = Field(default_factory=list)
    recommended_questions: list[str] = Field(default_factory=list)
    trace_metadata: dict[str, Any] = Field(default_factory=dict)


# -------------------------------------------------------------- workflows
class WorkflowCreateRequest(ApiModel):
    request: str = Field(min_length=5, max_length=4000)
    title: str = Field(default="", max_length=200)
    workflow_type: str = Field(default="document_summary", max_length=48)
    document_ids: list[str] = Field(default_factory=list, max_length=10)


class WorkflowApproveRequest(ApiModel):
    note: str = Field(default="", max_length=1000)


class WorkflowRejectRequest(ApiModel):
    reason: str = Field(min_length=3, max_length=2000)


class WorkflowReviseRequest(ApiModel):
    feedback: str = Field(min_length=3, max_length=2000)


# ---------------------------------------------------------------- settings
class ProviderSaveRequest(ApiModel):
    provider: str = Field(min_length=2, max_length=32)
    api_key: str | None = Field(default=None, max_length=400)
    model: str | None = Field(default=None, max_length=120)
    base_url: str | None = Field(default=None, max_length=300)
    make_active: bool = True


class ProviderTestRequest(ApiModel):
    provider: str = Field(min_length=2, max_length=32)
    api_key: str | None = Field(default=None, max_length=400)
    model: str | None = Field(default=None, max_length=120)
    base_url: str | None = Field(default=None, max_length=300)


class RagSettingsRequest(ApiModel):
    chunk_size: int | None = Field(default=None, ge=50, le=1200)
    chunk_overlap: int | None = Field(default=None, ge=0, le=400)
    retrieval_top_k: int | None = Field(default=None, ge=1, le=50)
    final_top_k: int | None = Field(default=None, ge=1, le=20)
    enable_reranker: bool | None = None
    min_score: float | None = Field(default=None, ge=-1.0, le=1.0)


class AppearanceRequest(ApiModel):
    theme: Literal["light", "dark"]

class ClearDataRequest(ApiModel):
    confirm: str = Field(min_length=1, max_length=32)
    clear_documents: bool = True
    clear_chats: bool = True
    clear_workflows: bool = True
    clear_agents: bool = True
    clear_evaluations: bool = True
    clear_observability: bool = True
    clear_activity: bool = True



# ------------------------------------------------------------- evaluation
class EvaluationRunRequest(ApiModel):
    dataset_path: str | None = Field(default=None, max_length=300)
    use_llm_judge: bool = False
    limit: int | None = Field(default=None, ge=1, le=200)


# ----------------------------------------------------------------- common
class MessageOnly(BaseModel):
    message: str
    detail: str = ""


class Pagination(BaseModel):
    limit: int = 50
    offset: int = 0
