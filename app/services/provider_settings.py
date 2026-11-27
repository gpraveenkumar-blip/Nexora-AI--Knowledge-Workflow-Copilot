"""Provider configuration that users can change at runtime.

Resolution order for a model call:

1. the user's active row in ``llm_providers`` (key decrypted in memory only);
2. the environment (``LLM_PROVIDER`` / ``LLM_API_KEY`` / ``LLM_MODEL``);
3. nothing — which is a configuration error the UI explains, never a fake answer.

Stored keys are never returned by any endpoint: the API exposes
``masked_key`` and a fingerprint, nothing else.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.crypto import decrypt_secret, encrypt_secret, fingerprint
from app.core.errors import ValidationError
from app.core.logging import get_logger
from app.core.security import mask_secret
from app.db.models import LLMProviderConfig, User
from app.llm.factory import LLMConfig, create_provider, resolve_base_url, resolve_provider_name
from app.llm.registry import PROVIDERS, get_spec

logger = get_logger(__name__)


# --------------------------------------------------------------- reading
def active_config(db: Session, user: User | None) -> LLMConfig:
    """The configuration a generation call should use, and where it came from.

    Resolution order:
    1. The caller's own active row in ``llm_providers``;
    2. An active workspace admin's configured provider in the same organization;
    3. Environment variables (``LLM_PROVIDER`` / ``LLM_API_KEY`` / ``LLM_MODEL``).
    """
    row = None
    if user is not None:
        row = db.execute(
            select(LLMProviderConfig).where(
                LLMProviderConfig.user_id == user.id,
                LLMProviderConfig.is_active.is_(True),
            )
        ).scalar_one_or_none()
        if row is None:
            admin_query = (
                select(LLMProviderConfig)
                .join(User, LLMProviderConfig.user_id == User.id)
                .where(
                    User.role == "admin",
                    LLMProviderConfig.is_active.is_(True),
                )
            )
            if user.organization_id:
                admin_query = admin_query.where(User.organization_id == user.organization_id)
            row = db.execute(
                admin_query.order_by(LLMProviderConfig.updated_at.desc())
            ).scalars().first()
    else:
        row = db.execute(
            select(LLMProviderConfig)
            .join(User, LLMProviderConfig.user_id == User.id)
            .where(
                User.role == "admin",
                LLMProviderConfig.is_active.is_(True),
            )
            .order_by(LLMProviderConfig.updated_at.desc())
        ).scalars().first()

    if row is not None:
        key = decrypt_secret(row.encrypted_api_key)
        spec = get_spec(row.provider)
        if key:
            return LLMConfig(
                provider=row.provider,
                model=row.model or spec.default_model,
                base_url=resolve_base_url(spec, row.base_url),
                api_key=key,
                source="database",
            )

    provider = resolve_provider_name(settings.llm_provider)
    spec = get_spec(provider)
    return LLMConfig(
        provider=provider,
        model=settings.llm_model or spec.default_model,
        base_url=resolve_base_url(spec, None),
        api_key=settings.llm_api_key,
        source="environment" if settings.llm_api_key else "none",
    )


def list_configs(db: Session, user: User) -> list[dict]:
    rows = db.execute(
        select(LLMProviderConfig)
        .where(LLMProviderConfig.user_id == user.id)
        .order_by(LLMProviderConfig.provider)
    ).scalars().all()
    stored = {row.provider: row for row in rows}

    output: list[dict] = []
    active = active_config(db, user)
    for name, spec in PROVIDERS.items():
        row = stored.get(name)
        has_env_key = bool(settings.llm_api_key) and resolve_provider_name(settings.llm_provider) == name
        output.append({
            "provider": name,
            "label": spec.label,
            "default_model": spec.default_model,
            "models": list(spec.models),
            "base_url": (row.base_url if row and row.base_url else spec.base_url),
            "model": (row.model if row and row.model else (settings.llm_model if has_env_key else "") or spec.default_model),
            "requires_base_url": spec.requires_base_url,
            "supports_streaming": spec.supports_streaming,
            "supports_tools": spec.supports_tools,
            "supports_json_mode": spec.supports_json_mode,
            "env_var": spec.env_var,
            "docs_url": spec.docs_url,
            "notes": spec.notes,
            "configured": bool(row and row.encrypted_api_key) or has_env_key,
            "key_source": "database" if (row and row.encrypted_api_key) else ("environment" if has_env_key else "none"),
            "masked_key": mask_secret(decrypt_secret(row.encrypted_api_key)) if (row and row.encrypted_api_key) else ("••••••••" if has_env_key else ""),
            "is_active": bool(row and row.is_active),
            "last_tested_at": row.last_tested_at.isoformat() if row and row.last_tested_at else None,
            "last_test_ok": row.last_test_ok if row else None,
            "last_test_message": row.last_test_message if row else "",
        })
    for entry in output:
        entry["is_effective"] = entry["provider"] == active.provider and (
            entry["configured"] or active.configured
        )
    return output


def public_provider_status(db: Session, user: User | None) -> dict:
    """What /health and the sidebar show. Never contains a key."""
    config = active_config(db, user)
    spec = get_spec(config.provider)
    return {
        "provider": config.provider,
        "label": spec.label,
        "model": config.model,
        "base_url": config.base_url,
        "configured": config.configured,
        "key_source": config.source,
        "masked_key": mask_secret(config.api_key) if config.api_key else "",
        "supports_streaming": spec.supports_streaming,
        "supports_tools": spec.supports_tools,
        "message": (
            "Ready" if config.configured
            else f"No API key for {spec.label}. Add one in Settings → LLM configuration."
        ),
    }


# --------------------------------------------------------------- writing
def save_config(
    db: Session,
    user: User,
    *,
    provider: str,
    api_key: str | None = None,
    model: str | None = None,
    base_url: str | None = None,
    make_active: bool = True,
) -> dict:
    name = (provider or "").strip().lower()
    if name not in PROVIDERS:
        raise ValidationError(
            f"Unknown provider '{provider}'. Supported: {', '.join(sorted(PROVIDERS))}"
        )
    spec = get_spec(name)
    if spec.requires_base_url and not (base_url or "").strip():
        raise ValidationError(f"{spec.label} needs a base URL.")

    row = db.execute(
        select(LLMProviderConfig).where(
            LLMProviderConfig.user_id == user.id, LLMProviderConfig.provider == name
        )
    ).scalar_one_or_none()
    if row is None:
        row = LLMProviderConfig(user_id=user.id, provider=name)
        db.add(row)

    # An empty api_key means "leave the stored key alone" — that is what the UI
    # sends when the user only changes the model.
    if api_key is not None and api_key.strip():
        row.encrypted_api_key = encrypt_secret(api_key.strip())
        row.key_fingerprint = fingerprint(api_key.strip())
    if model is not None:
        row.model = model.strip()
    if base_url is not None:
        row.base_url = base_url.strip()

    if make_active:
        db.execute(
            LLMProviderConfig.__table__.update()
            .where(LLMProviderConfig.user_id == user.id)
            .values(is_active=False)
        )
        row.is_active = True
    db.commit()

    logger.info("Provider configuration saved",
                extra={"extra_fields": {"provider": name, "user": user.id,
                                        "key_changed": bool(api_key)}})
    return {
        "provider": name,
        "model": row.model or spec.default_model,
        "base_url": row.base_url or spec.base_url,
        "configured": bool(row.encrypted_api_key),
        "masked_key": mask_secret(decrypt_secret(row.encrypted_api_key)),
        "is_active": row.is_active,
    }


def record_test_result(db: Session, user: User, provider: str, ok: bool, message: str) -> None:
    row = db.execute(
        select(LLMProviderConfig).where(
            LLMProviderConfig.user_id == user.id, LLMProviderConfig.provider == provider
        )
    ).scalar_one_or_none()
    if row is None:
        return
    row.last_tested_at = datetime.now(timezone.utc)
    row.last_test_ok = ok
    row.last_test_message = message[:500]
    db.commit()


def build_provider_for_test(
    provider: str,
    *,
    api_key: str | None = None,
    model: str | None = None,
    base_url: str | None = None,
    client=None,
):
    """Construct an adapter for a connection test without touching the database."""
    name = (provider or "").strip().lower()
    spec = get_spec(name)
    key = api_key if api_key else (settings.llm_api_key if resolve_provider_name(settings.llm_provider) == name else "")
    return create_provider(
        name,
        key,
        model=model or settings.llm_model or spec.default_model,
        base_url=base_url or settings.llm_base_url or spec.base_url,
        client=client,
    )
