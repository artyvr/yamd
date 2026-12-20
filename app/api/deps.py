from __future__ import annotations

from typing import Any

from fastapi import Cookie, HTTPException, Request, status

from .. import db, security


def current_user(request: Request, ymd_session: str | None = Cookie(default=None)) -> Any:
    if not ymd_session:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Требуется вход")
    session = security.read_session(ymd_session)
    if not session:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Сессия истекла")
    user = db.get_user_by_id(int(session.get("uid", 0)))
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Пользователь не найден")
    return user
