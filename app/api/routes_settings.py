from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from .. import db
from ..config import settings
from ..schemas import DEFAULT_PATH_PATTERN, SettingsPayload, normalize_path_pattern
from ..types import UserRow
from .deps import current_user

router = APIRouter(prefix="/api", tags=["settings"])


@router.get("/defaults")
def defaults() -> dict[str, Any]:
    return {
        "download_dir": str(settings.download_dir),
        "default_path_pattern": DEFAULT_PATH_PATTERN,
        "qualities": [
            {"value": 0, "label": "Низкое (AAC 64 kbps)"},
            {"value": 1, "label": "Оптимальное (AAC 192 kbps)"},
            {"value": 2, "label": "Лучшее (FLAC, если доступно)"},
        ],
        "lyrics_formats": [
            {"value": "none", "label": "Не загружать"},
            {"value": "text", "label": "Текст в теги"},
            {"value": "lrc", "label": "LRC (синхронизированный)"},
        ],
    }


@router.get("/settings")
def get_settings(user: UserRow = Depends(current_user)) -> dict[str, Any]:
    values = db.load_user_settings(user["id"])
    values["path_pattern"] = normalize_path_pattern(str(values.get("path_pattern") or ""))
    return {"values": values}


@router.put("/settings")
def put_settings(payload: SettingsPayload, user: UserRow = Depends(current_user)) -> dict[str, bool]:
    values = dict(payload.values)
    if "path_pattern" in values:
        values["path_pattern"] = normalize_path_pattern(str(values.get("path_pattern") or ""))
    db.save_user_settings(user["id"], values)
    return {"ok": True}
