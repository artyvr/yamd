from __future__ import annotations

from ..types import UserRow


def public_user(user: UserRow) -> dict[str, object]:
    return {
        "id": user["id"],
        "username": user["username"],
        "is_admin": bool(user["is_admin"]),
    }
