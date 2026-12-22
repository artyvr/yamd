from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse

from .. import db
from ..types import UserRow
from .deps import current_user

router = APIRouter(prefix="/api", tags=["files"])


@router.get("/files")
def list_files(path: str = Query(""), user: UserRow = Depends(current_user)) -> dict[str, Any]:
    try:
        base = db.resolve_user_path(user["id"], user["username"], path)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    root = db.get_user_dir(user["id"], user["username"])
    if not base.exists():
        return {"path": "", "items": [], "missing": base != root}
    if not base.is_dir():
        raise HTTPException(status_code=400, detail="Путь указывает на файл")

    items: list[dict[str, Any]] = []
    for item in sorted(base.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower())):
        try:
            stat = item.stat()
        except OSError:
            # File can disappear between iterdir() and stat(); skip dead entries.
            continue
        is_dir = item.is_dir()
        is_file = item.is_file()
        if not is_dir and not is_file:
            continue
        items.append(
            {
                "name": item.name,
                "path": str(item.relative_to(root)).replace("\\", "/"),
                "is_dir": is_dir,
                "size": stat.st_size if is_file else None,
                "mtime": int(stat.st_mtime),
            }
        )
    current_path = "" if base == root else str(base.relative_to(root)).replace("\\", "/")
    return {"path": current_path, "items": items, "missing": False}


@router.get("/files/download")
def download_file(path: str = Query(...), user: UserRow = Depends(current_user)) -> FileResponse:
    try:
        target = db.resolve_user_path(user["id"], user["username"], path)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not target.is_file():
        raise HTTPException(status_code=404, detail="Файл не найден или был удалён")
    return FileResponse(target, filename=target.name)
