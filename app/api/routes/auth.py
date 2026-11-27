"""Registration, login, role-specific portals, token refresh and the current profile."""
from __future__ import annotations

from fastapi import APIRouter, Request, status

from app.api.deps import DB, CurrentUser
from app.core.config import settings
from app.core.errors import PermissionDeniedError
from app.core.security import (
    REFRESH_TOKEN,
    create_access_token,
    create_refresh_token,
    decode_token,
    token_expiry_seconds,
)
from app.schemas.api import (
    LoginRequest,
    MessageOnly,
    PasswordChangeRequest,
    ProfileUpdateRequest,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
    UserResponse,
)
from app.services import auth as auth_service

router = APIRouter(prefix="/auth", tags=["authentication"])


def _user_payload(user) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "role": user.role,
        "organization_id": user.organization_id,
        "is_active": user.is_active,
        "created_at": user.created_at.isoformat() if user.created_at else None,
    }


def _token_response(user) -> dict:
    return {
        "access_token": create_access_token(user.id, user.role, user.organization_id),
        "refresh_token": create_refresh_token(user.id),
        "token_type": "bearer",
        "expires_in": token_expiry_seconds(),
        "user": _user_payload(user),
    }


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    return (forwarded.split(",")[0].strip() if forwarded else (request.client.host if request.client else ""))


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED,
             summary="Create an account and receive tokens")
def register(payload: RegisterRequest, request: Request, db: DB):
    user = auth_service.register_user(
        db, email=payload.email, password=payload.password,
        full_name=payload.full_name, ip_address=_client_ip(request),
    )
    return _token_response(user)


@router.post("/login", response_model=TokenResponse, summary="Exchange credentials for tokens")
def login(payload: LoginRequest, request: Request, db: DB):
    user = auth_service.authenticate(db, payload.email, payload.password,
                                     ip_address=_client_ip(request))
    return _token_response(user)


@router.post("/user/login", response_model=TokenResponse,
             summary="Standard workspace user sign-in")
def user_login(payload: LoginRequest, request: Request, db: DB):
    user = auth_service.authenticate(db, payload.email, payload.password,
                                     ip_address=_client_ip(request))
    if user.role == "admin":
        raise PermissionDeniedError(
            "This is an Administrator account. Please sign in using the Admin Login tab."
        )
    return _token_response(user)


@router.post("/admin/login", response_model=TokenResponse,
             summary="Administrator console sign-in")
def admin_login(payload: LoginRequest, request: Request, db: DB):
    user = auth_service.authenticate(db, payload.email, payload.password,
                                     ip_address=_client_ip(request))
    if user.role != "admin":
        raise PermissionDeniedError(
            "Administrator privileges are required for Admin Login. Please sign in using the User Login tab."
        )
    return _token_response(user)


@router.post("/refresh", response_model=TokenResponse, summary="Exchange a refresh token")
def refresh(payload: RefreshRequest, db: DB):
    claims = decode_token(payload.refresh_token, expected_type=REFRESH_TOKEN)
    from app.core.errors import AuthenticationError
    from app.db.models import User

    user = db.get(User, claims.get("sub"))
    if user is None or not user.is_active:
        raise AuthenticationError("This account is no longer available")
    return _token_response(user)


@router.get("/me", response_model=UserResponse, summary="The signed-in user")
def me(user: CurrentUser):
    return _user_payload(user)


@router.patch("/profile", response_model=UserResponse, summary="Update display name")
def update_profile(payload: ProfileUpdateRequest, request: Request, user: CurrentUser, db: DB):
    updated = auth_service.update_profile(
        db, user, full_name=payload.full_name, ip_address=_client_ip(request)
    )
    return _user_payload(updated)


@router.post("/change-password", response_model=MessageOnly, summary="Change account password")
def change_password(payload: PasswordChangeRequest, request: Request, user: CurrentUser, db: DB):
    auth_service.change_password(
        db,
        user,
        current_password=payload.current_password,
        new_password=payload.new_password,
        ip_address=_client_ip(request),
    )
    return {"message": "Password updated successfully."}


@router.get("/config", summary="Public authentication configuration for the login screen")
def auth_config() -> dict:
    return {
        "auth_enabled": settings.auth_enabled,
        "allow_registration": settings.allow_registration,
        "app_name": settings.app_name,
        "environment": settings.environment,
    }
