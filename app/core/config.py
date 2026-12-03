"""Single source of truth for configuration.

Every value that a later decision depends on lives here and is read from the
environment (or a local ``.env``).  Nothing is hardcoded and no secret has a
default: an empty string means "not configured", and the application says so
loudly instead of pretending.

Two different keys exist and they are not interchangeable:

``LLM_API_KEY``   the *provider* key (Groq, Gemini, Sarvam, ...). Required for
                  real generation.
``JWT_SECRET_KEY`` signs this application's own access tokens. Required when
                  authentication is enabled.
``APP_API_KEY``   an optional machine-to-machine header, kept for automation.
"""
from __future__ import annotations

import secrets
from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[2]

SUPPORTED_LLM_PROVIDERS = (
    "groq",
    "gemini",
    "openai",
    "sarvam",
    "openrouter",
    "together",
    "cerebras",
    "mistral",
    "custom",
)

SUPPORTED_EMBEDDING_PROVIDERS = (
    "auto",
    "sentence_transformers",
    "openai",
    "hashing",
)


class Settings(BaseSettings):
    """Runtime configuration. Instantiate once through :func:`get_settings`."""

    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ------------------------------------------------------------------ app
    app_name: str = "NEXORA AI"
    app_version: str = "1.3.4"
    app_description: str = "Intelligent Knowledge & Workflow Copilot"
    environment: str = "development"
    debug: bool = False
    api_prefix: str = "/api/v1"

    # ------------------------------------------------------------- storage
    storage_dir: str = "storage"
    upload_dir: str = "storage/uploads"
    index_dir: str = "storage/index"
    trace_dir: str = "storage/traces"
    embedding_cache_dir: str = "storage/cache/embeddings"
    max_upload_mb: int = 20
    max_documents_per_upload: int = 10

    # ------------------------------------------------------------ database
    database_url: str = "sqlite:///./nexora.db"
    db_pool_size: int = 10
    db_max_overflow: int = 20
    db_pool_recycle: int = 1800
    # Containers start in parallel; the API usually comes up before PostgreSQL
    # accepts connections. Wait this long before treating the database as down.
    db_wait_seconds: float = 60.0
    db_echo: bool = False

    # ---------------------------------------------------------------- auth
    auth_enabled: bool = True
    jwt_secret_key: str = ""
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 720
    refresh_token_expire_days: int = 7
    allow_registration: bool = True
    bootstrap_admin_email: str = ""
    bootstrap_admin_password: str = ""
    app_api_key: str = ""

    # --------------------------------------------------------- http policy
    cors_origins: str = "http://localhost:8501,http://127.0.0.1:8501"
    rate_limit_per_minute: int = 120
    rate_limit_burst: int = 40

    # ----------------------------------------------------------------- llm
    llm_provider: str = "groq"
    llm_api_key: str = ""
    llm_model: str = ""
    llm_base_url: str = ""
    llm_temperature: float = 0.2
    max_output_tokens: int = 1500
    request_timeout: int = 60
    llm_max_retries: int = 3
    llm_retry_backoff: float = 1.5
    allow_extractive_fallback: bool = True
    llm_input_price_per_million: float = 0.0
    llm_output_price_per_million: float = 0.0

    # ----------------------------------------------------------- embedding
    embedding_provider: str = "auto"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_api_key: str = ""
    embedding_base_url: str = ""
    embedding_batch_size: int = 32
    embedding_dim: int = 0  # 0 = discover from the provider

    # ------------------------------------------------------------ retrieval
    chunk_size: int = 220
    chunk_overlap: int = 40
    retrieval_top_k: int = 20
    final_top_k: int = 4
    rrf_k: int = 60
    enable_reranker: bool = False
    rerank_top_n: int = 20
    min_score: float = 0.25
    min_score_fallback: float = 0.05

    # --------------------------------------------------------- agentic AI
    agent_max_iterations: int = 6
    agent_max_tool_retries: int = 2
    agent_temperature: float = 0.0
    use_langgraph: bool = True

    # ------------------------------------------------------- observability
    prompt_version: str = "rag_v1.0"
    enable_opentelemetry: bool = False
    otel_service_name: str = "nexora-ai"
    otel_exporter_endpoint: str = ""
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    log_level: str = "INFO"

    # ---------------------------------------------------------- evaluation
    evaluation_dataset: str = "datasets/eval_cases.jsonl"
    evaluation_judge_provider: str = ""  # empty = heuristic judge, labelled

    # ---------------------------------------------------------- validators
    @field_validator("environment")
    @classmethod
    def _known_environment(cls, value: str) -> str:
        normalised = value.strip().lower()
        if normalised not in {"development", "staging", "production", "test"}:
            raise ValueError(
                "ENVIRONMENT must be one of development, staging, production, test"
            )
        return normalised

    @field_validator("llm_provider", "embedding_provider")
    @classmethod
    def _known_provider(cls, value: str) -> str:
        return (value or "").strip().lower()

    @field_validator("chunk_overlap")
    @classmethod
    def _overlap_below_size(cls, value: int, info) -> int:
        size = info.data.get("chunk_size", 220)
        if value >= size:
            raise ValueError("CHUNK_OVERLAP must be smaller than CHUNK_SIZE")
        return value

    # ------------------------------------------------------------ derived
    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def llm_configured(self) -> bool:
        """A provider key is present *and* a provider was named."""
        return bool(self.llm_api_key.strip()) and bool(self.llm_provider.strip())

    @property
    def jwt_secret(self) -> str:
        """The signing key, or a per-process ephemeral one.

        In development we generate a random key so tokens are never signed with
        an empty string; that invalidates tokens on restart, which is the safe
        failure mode. Production refuses to start without a real key (see
        :meth:`validate_runtime`).
        """
        if self.jwt_secret_key.strip():
            return self.jwt_secret_key.strip()
        return self._ephemeral_secret

    _ephemeral_secret: str = ""

    def model_post_init(self, __context) -> None:  # noqa: D401 - pydantic hook
        object.__setattr__(self, "_ephemeral_secret", secrets.token_urlsafe(48))
        self.ensure_directories()

    # ---------------------------------------------------------- behaviour
    def ensure_directories(self) -> None:
        for raw in (
            self.storage_dir,
            self.upload_dir,
            self.index_dir,
            self.trace_dir,
            self.embedding_cache_dir,
        ):
            Path(self.resolve(raw)).mkdir(parents=True, exist_ok=True)

    def resolve(self, raw: str | Path) -> Path:
        """Resolve a configured path against the project root."""
        path = Path(raw)
        return path if path.is_absolute() else BASE_DIR / path

    def validate_runtime(self) -> list[str]:
        """Return a list of configuration problems that must block startup.

        Called from the application lifespan so a misconfigured production
        deployment fails immediately instead of running insecurely.
        """
        problems: list[str] = []
        if self.is_production:
            if not self.jwt_secret_key.strip():
                problems.append(
                    "JWT_SECRET_KEY must be set in production "
                    "(generate one with: python -c \"import secrets;print(secrets.token_urlsafe(48))\")"
                )
            elif len(self.jwt_secret_key.strip()) < 32:
                problems.append("JWT_SECRET_KEY must be at least 32 characters in production")
            if not self.auth_enabled:
                problems.append("AUTH_ENABLED must stay true in production")
            if "*" in self.cors_origin_list:
                problems.append("CORS_ORIGINS must not be '*' in production")
        if self.llm_provider not in SUPPORTED_LLM_PROVIDERS:
            problems.append(
                f"LLM_PROVIDER '{self.llm_provider}' is not supported; "
                f"choose one of {', '.join(SUPPORTED_LLM_PROVIDERS)}"
            )
        if self.embedding_provider not in SUPPORTED_EMBEDDING_PROVIDERS:
            problems.append(
                f"EMBEDDING_PROVIDER '{self.embedding_provider}' is not supported; "
                f"choose one of {', '.join(SUPPORTED_EMBEDDING_PROVIDERS)}"
            )
        return problems


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
