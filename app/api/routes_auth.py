from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response, status

from .. import db, security
from ..config import settings
from ..schemas import LoginRequest, TokenRequest
from ..types import UserRow
from .deps import current_user
from .serializers import public_user

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _set_session(response: Response, user: UserRow) -> None:
    response.set_cookie(
        security.SESSION_COOKIE,
        security.create_session(user["id"], user["username"]),
        max_age=security.SESSION_MAX_AGE,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        path="/",
    )


@router.post("/login")
def login(payload: LoginRequest, response: Response) -> dict[str, object]:
    user = db.get_user_by_username(payload.username.strip())
    if not user or not security.verify_password(payload.password, user["password_hash"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Неверный логин или пароль",
        )
    _set_session(response, user)  # type: ignore[arg-type]
    return {"ok": True, "user": public_user(user)}  # type: ignore[arg-type]


@router.post("/logout")
def logout(response: Response) -> dict[str, bool]:
    response.delete_cookie(security.SESSION_COOKIE, path="/")
    return {"ok": True}


@router.get("/me")
def me(user: UserRow = Depends(current_user)) -> dict[str, object]:
    return {
        **public_user(user),
        "yandex_token_set": bool(security.decrypt_token(db.load_token(user["id"]))),
    }


@router.put("/token")
def put_token(payload: TokenRequest, user: UserRow = Depends(current_user)) -> dict[str, bool]:
    db.save_token(user["id"], security.encrypt_token(payload.token.strip()))
    return {"ok": True}


@router.delete("/token")
def remove_token(user: UserRow = Depends(current_user)) -> dict[str, bool]:
    db.delete_token(user["id"])
    return {"ok": True}
