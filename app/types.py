from __future__ import annotations

from typing import TypedDict


class UserRow(TypedDict):
    id: int
    username: str
    password_hash: str
    is_admin: int
    created_at: float
