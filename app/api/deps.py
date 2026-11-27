"""Shared FastAPI dependencies: authentication, roles, pagination."""
from __future__ import annotations

import secrets
from typing import Annotated

from fastapi import Depends, Header, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import AuthenticationError, PermissionDeniedError
from app.core.logging import get_logger
from app.core.security import decode_token
from app.db.database import get_db
from app.db.models import Organization, User

logger = get_logger(__name__)

bearer = HTTPBearer(auto_error=False, description="JWT access token from /auth/login")

DB = Annotated[Session, Depends(get_db)]


def _service_user(db: Session) -> User:
    """The account that ``X-API-Key`` automation acts as.

    It is created on first use, is an admin inside its own organization, and
    cannot be logged into (its password hash is unusable). Documented in
    docs/security.md as a machine identity, not a human one.
    """
    email = "service@nexora.local"
    user = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    if user is not None:
        return user

    organization = db.execute(
        select(Organization).where(Organization.slug == "default")
    ).scalar_one_or_none()
    if organization is None:
        organization = Organization(name="Default Organization", slug="default")
        db.add(organization)
        db.flush()

    user = User(
        organization_id=organization.id,
        email=email,
        full_name="Service account (X-API-Key)",
        password_hash="!unusable",
        role="admin",
    )
    db.add(user)
    db.commit()
    logger.info("Created the X-API-Key service account")
    return user


async def get_current_user(
    request: Request,
    db: DB,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> User:
    """Resolve the caller from a JWT, or from the optional machine API key."""
    if credentials is not None and credentials.credentials:
        payload = decode_token(credentials.credentials)
        user = db.get(User, payload.get("sub"))
        if user is None:
            raise AuthenticationError("This account no longer exists")
        if not user.is_active:
            raise PermissionDeniedError("This account is disabled")
        request.state.user_id = user.id
        return user

    if x_api_key and settings.app_api_key and secrets.compare_digest(x_api_key, settings.app_api_key):
        user = _service_user(db)
        request.state.user_id = user.id
        return user

    if not settings.auth_enabled:
        # Explicit development mode: one shared local identity, clearly labelled.
        user = db.execute(select(User).where(User.email == "local@nexora.local")).scalar_one_or_none()
        if user is None:
            organization = db.execute(
                select(Organization).where(Organization.slug == "default")
            ).scalar_one_or_none()
            if organization is None:
                organization = Organization(name="Default Organization", slug="default")
                db.add(organization)
                db.flush()
            user = User(
                organization_id=organization.id,
                email="local@nexora.local",
                full_name="Local developer",
                password_hash="!unusable",
                role="admin",
            )
            db.add(user)
            db.commit()
        return user

    raise AuthenticationError(
        "Sign in first. Send 'Authorization: Bearer <token>' from POST /api/v1/auth/login.",
        details={"hint": "AUTH_ENABLED is on, so every data endpoint needs a token."},
    )


CurrentUser = Annotated[User, Depends(get_current_user)]


async def require_admin(user: CurrentUser) -> User:
    if not user.is_admin:
        raise PermissionDeniedError("This action requires the admin role")
    return user


AdminUser = Annotated[User, Depends(require_admin)]


def pagination(limit: int = 50, offset: int = 0) -> tuple[int, int]:
    return min(max(limit, 1), 200), max(offset, 0)


PaginationParams = Annotated[tuple[int, int], Depends(pagination)]
