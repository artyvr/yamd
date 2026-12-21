from __future__ import annotations

from fastapi import Cookie, Depends, HTTPException, status

from .. import db, security
from ..types import UserRow


def current_user(ymd_session: str | None = Cookie(default=None)) -> UserRow:
    if not ymd_session:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Требуется вход")
    session = security.read_session(ymd_session)
    if not session:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Сессия истекла")
    user = db.get_user_by_id(int(session.get("uid", 0)))
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Пользователь не найден")
    return user  # type: ignore[return-value]


def current_admin(user: UserRow = Depends(current_user)) -> UserRow:
    if not user["is_admin"]:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Только администратор")
    return user
