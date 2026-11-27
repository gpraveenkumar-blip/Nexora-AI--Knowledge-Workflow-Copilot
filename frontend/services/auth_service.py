"""Authentication and profile endpoints."""
from __future__ import annotations

from frontend.services.api_client import ApiClient


def register(api: ApiClient, email: str, password: str, full_name: str = "") -> dict:
    return api.post("/auth/register", {"email": email, "password": password,
                                       "full_name": full_name})


def login(api: ApiClient, email: str, password: str) -> dict:
    return api.post("/auth/login", {"email": email, "password": password})


def user_login(api: ApiClient, email: str, password: str) -> dict:
    return api.post("/auth/user/login", {"email": email, "password": password})


def admin_login(api: ApiClient, email: str, password: str) -> dict:
    return api.post("/auth/admin/login", {"email": email, "password": password})


def update_profile(api: ApiClient, full_name: str) -> dict:
    return api.patch("/auth/profile", {"full_name": full_name})


def change_password(api: ApiClient, current_password: str, new_password: str) -> dict:
    return api.post("/auth/change-password", {
        "current_password": current_password,
        "new_password": new_password,
    })


def me(api: ApiClient) -> dict:
    return api.get("/auth/me")


def config(api: ApiClient) -> dict:
    return api.get("/auth/config")
