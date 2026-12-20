from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from .. import db
from ..config import settings
from ..schemas import SettingsPayload
from .deps import current_user

router = APIRouter(prefix="/api", tags=["settings"])


@router.get("/defaults")
def defaults() -> dict[str, Any]:
    return {
        "download_dir": str(settings.download_dir),
        "default_path_pattern": "#album-artist/#album/#number - #title",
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
def get_settings(user: Any = Depends(current_user)) -> dict[str, Any]:
    return {"values": db.load_user_settings(int(user["id"]))}


@router.put("/settings")
def put_settings(payload: SettingsPayload, user: Any = Depends(current_user)) -> dict[str, bool]:
    db.save_user_settings(int(user["id"]), payload.values)
    return {"ok": True}
