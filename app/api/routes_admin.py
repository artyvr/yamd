from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, HTTPException, status

from .. import db, security
from ..schemas import CreateUserRequest
from ..types import UserRow
from .deps import current_admin
from .serializers import public_user

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/users")
def list_users(_admin: UserRow = Depends(current_admin)) -> dict[str, object]:
    return {"items": [public_user(user) for user in db.list_users()]}


@router.post("/users", status_code=status.HTTP_201_CREATED)
def create_user(payload: CreateUserRequest, _admin: UserRow = Depends(current_admin)) -> dict[str, object]:
    try:
        user = db.create_user(
            payload.username,
            security.hash_password(payload.password),
            is_admin=payload.is_admin,
        )
    except sqlite3.IntegrityError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Пользователь уже существует") from exc
    return {"ok": True, "user": public_user(user)}
