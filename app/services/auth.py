"""Registration, login and bootstrap.

Two rules worth stating:

* a new account joins the default organization unless one is supplied — this is a
  single-tenant-by-default product, and multi-tenancy is a column away;
* the first admin is created from ``BOOTSTRAP_ADMIN_EMAIL`` /
  ``BOOTSTRAP_ADMIN_PASSWORD`` at startup, never from a hardcoded credential.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import AuthenticationError, ConflictError, PermissionDeniedError
from app.core.logging import get_logger
from app.core.security import hash_password, verify_password
from app.db.models import Organization, User
from app.services import activity

logger = get_logger(__name__)


def get_or_create_default_organization(db: Session) -> Organization:
    organization = db.execute(
        select(Organization).where(Organization.slug == "default")
    ).scalar_one_or_none()
    if organization is None:
        organization = Organization(name="Default Organization", slug="default")
        db.add(organization)
        db.commit()
    return organization


def count_users(db: Session) -> int:
    return int(db.execute(select(func.count(User.id))).scalar_one())


def register_user(
    db: Session,
    *,
    email: str,
    password: str,
    full_name: str = "",
    role: str = "user",
    ip_address: str = "",
) -> User:
    email = (email or "").strip().lower()
    if not email:
        from app.core.errors import ValidationError

        raise ValidationError("An email address is required")
    if not settings.allow_registration and count_users(db) > 0:
        raise PermissionDeniedError(
            "Registration is closed on this deployment (ALLOW_REGISTRATION=false). "
            "Ask an administrator to create your account."
        )

    existing = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    if existing is not None:
        raise ConflictError(
            "An account with this email already exists. Sign in instead.",
            details={"email": email},
        )

    organization = get_or_create_default_organization(db)
    # The very first account is an admin: somebody has to be able to administer.
    if count_users(db) == 0:
        role = "admin"

    user = User(
        organization_id=organization.id,
        email=email,
        full_name=(full_name or "").strip()[:160],
        password_hash=hash_password(password),
        role=role,
    )
    db.add(user)
    db.commit()

    activity.log_activity(
        db, action="user.registered", user=user, resource_type="user", resource_id=user.id,
        summary=f"Account created for {email}", details={"role": role}, ip_address=ip_address,
    )
    logger.info("Registered %s with role %s", email, role)
    return user


def authenticate(db: Session, email: str, password: str, ip_address: str = "") -> User:
    email = (email or "").strip().lower()
    user = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    # Same error for "unknown email" and "wrong password": no account enumeration.
    if user is None or not verify_password(password, user.password_hash):
        activity.log_activity(
            db, action="user.login", user=None, resource_type="user",
            summary=f"Failed sign-in for {email}", status="error", ip_address=ip_address,
            details={"reason": "invalid_credentials"},
        )
        raise AuthenticationError("Incorrect email or password")
    if not user.is_active:
        raise PermissionDeniedError("This account is disabled. Contact an administrator.")

    user.last_login_at = datetime.now(timezone.utc)
    db.commit()
    activity.log_activity(
        db, action="user.login", user=user, resource_type="user", resource_id=user.id,
        summary=f"Signed in as {user.email}", ip_address=ip_address,
    )
    return user


def bootstrap_admin(db: Session) -> None:
    """Create the configured administrator if it does not exist yet."""
    email = (settings.bootstrap_admin_email or "").strip().lower()
    password = settings.bootstrap_admin_password or ""
    if not email or not password:
        return
    existing = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    if existing is not None:
        if existing.role != "admin":
            existing.role = "admin"
            db.commit()
            logger.info("Promoted %s to admin", email)
        return
    if len(password) < 8:
        logger.warning("BOOTSTRAP_ADMIN_PASSWORD is shorter than 8 characters; not creating the admin")
        return
    organization = get_or_create_default_organization(db)
    db.add(User(
        organization_id=organization.id,
        email=email,
        full_name="Administrator",
        password_hash=hash_password(password),
        role="admin",
    ))
    db.commit()
    logger.info("Bootstrapped admin account %s", email)


def update_profile(
    db: Session,
    user: User,
    *,
    full_name: str,
    ip_address: str = "",
) -> User:
    cleaned = (full_name or "").strip()[:160]
    if not cleaned:
        from app.core.errors import ValidationError

        raise ValidationError("Display name cannot be empty")
    user.full_name = cleaned
    db.add(user)
    db.commit()
    db.refresh(user)
    activity.log_activity(
        db,
        action="user.profile_updated",
        user=user,
        resource_type="user",
        resource_id=user.id,
        summary=f"Updated display name for {user.email}",
        ip_address=ip_address,
    )
    return user


def change_password(
    db: Session,
    user: User,
    *,
    current_password: str,
    new_password: str,
    ip_address: str = "",
) -> User:
    if not verify_password(current_password, user.password_hash):
        raise AuthenticationError("Current password is incorrect")
    if current_password == new_password:
        from app.core.errors import ValidationError

        raise ValidationError("New password must be different from your current password")
    user.password_hash = hash_password(new_password)
    db.add(user)
    db.commit()
    activity.log_activity(
        db,
        action="user.password_changed",
        user=user,
        resource_type="user",
        resource_id=user.id,
        summary=f"Password updated for {user.email}",
        ip_address=ip_address,
    )
    return user
