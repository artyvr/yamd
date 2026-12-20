from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Response, status

from .. import db, security
from ..config import settings
from ..schemas import LoginRequest, RegisterRequest, TokenRequest
from .deps import current_user

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _set_session(response: Response, user: Any) -> None:
    response.set_cookie(
        security.SESSION_COOKIE,
        security.create_session(int(user["id"]), user["username"]),
        max_age=security.SESSION_MAX_AGE,
        httponly=True,
        samesite="lax",
        secure=False,
        path="/",
    )


@router.get("/config")
def auth_config() -> dict[str, Any]:
    return {
        "registration_enabled": settings.allow_registration or db.count_users() == 0,
        "users_count": db.count_users(),
    }


@router.post("/register")
def register(payload: RegisterRequest, response: Response) -> dict[str, Any]:
    if db.count_users() > 0 and not settings.allow_registration:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Регистрация отключена")
    if db.get_user_by_username(payload.username):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Пользователь уже существует")
    is_admin = db.count_users() == 0
    user = db.create_user(payload.username, security.hash_password(payload.password), is_admin=is_admin)
    _set_session(response, user)
    return {"ok": True, "user": {"id": user["id"], "username": user["username"], "is_admin": bool(user["is_admin"])}}


@router.post("/login")
def login(payload: LoginRequest, response: Response) -> dict[str, Any]:
    user = db.get_user_by_username(payload.username)
    if not user or not security.verify_password(payload.password, user["password_hash"]):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Неверный логин или пароль")
    _set_session(response, user)
    return {"ok": True, "user": {"id": user["id"], "username": user["username"], "is_admin": bool(user["is_admin"])}}


@router.post("/logout")
def logout(response: Response) -> dict[str, bool]:
    response.delete_cookie(security.SESSION_COOKIE, path="/")
    return {"ok": True}


@router.get("/me")
def me(user: Any = Depends(current_user)) -> dict[str, Any]:
    token = security.decrypt_token(db.load_token(int(user["id"])))
    return {
        "id": user["id"],
        "username": user["username"],
        "is_admin": bool(user["is_admin"]),
        "yandex_token_set": bool(token),
    }


@router.put("/token")
def put_token(payload: TokenRequest, user: Any = Depends(current_user)) -> dict[str, bool]:
    db.save_token(int(user["id"]), security.encrypt_token(payload.token.strip()))
    return {"ok": True}


@router.delete("/token")
def remove_token(user: Any = Depends(current_user)) -> dict[str, bool]:
    db.delete_token(int(user["id"]))
    return {"ok": True}
