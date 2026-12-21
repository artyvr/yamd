from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from .. import db, security
from ..schemas import ClearJobsRequest, DownloadRequest
from ..services import downloader, yandex
from ..types import UserRow
from .deps import current_user

router = APIRouter(prefix="/api/jobs", tags=["jobs"])


def _validate(req: DownloadRequest) -> list[str]:
    urls = yandex.extract_urls(req)
    if not urls:
        raise HTTPException(status_code=400, detail="Укажите хотя бы одну ссылку")
    for url in urls:
        try:
            yandex.parse_target(url)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    return urls


@router.delete("/clear")
def clear_jobs(payload: ClearJobsRequest, user: UserRow = Depends(current_user)) -> dict[str, Any]:
    removed = db.delete_jobs(
        user["id"],
        job_ids=payload.ids,
        status=payload.status,
        all_jobs=payload.all,
    )
    return {"ok": True, "removed": removed}


@router.post("")
def create_job(req: DownloadRequest, user: UserRow = Depends(current_user)) -> dict[str, Any]:
    _validate(req)
    token = security.decrypt_token(db.load_token(user["id"]))
    if not token:
        raise HTTPException(status_code=400, detail="Сначала сохраните токен Яндекс.Музыки")
    try:
        db.resolve_user_path(user["id"], user["username"], req.subdir)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    job = downloader.manager.submit(user["id"], req, token)
    return job.to_dict()


@router.get("")
def list_jobs(user: UserRow = Depends(current_user)) -> dict[str, Any]:
    rows = db.list_job_rows(user["id"])
    return {"items": [downloader.job_from_row(row) for row in rows]}


@router.get("/{job_id}")
def get_job(
    job_id: str,
    log_offset: int = Query(0, ge=0),
    user: UserRow = Depends(current_user),
) -> dict[str, Any]:
    active = downloader.manager.get_active(job_id)
    if active and active.user_id == user["id"]:
        return active.to_dict(logs=True, log_offset=log_offset)
    row = db.get_job_row(job_id, user["id"])
    if not row:
        raise HTTPException(status_code=404, detail="Задача не найдена")
    data = downloader.job_from_row(row)
    try:
        logs = json.loads(row["logs_json"])
    except (ValueError, TypeError):
        logs = []
    if not isinstance(logs, list):
        logs = []
    data["logs"] = logs[log_offset:]
    data["log_offset"] = len(logs)
    return data


@router.post("/{job_id}/cancel")
def cancel_job(job_id: str, user: UserRow = Depends(current_user)) -> dict[str, Any]:
    row = db.get_job_row(job_id, user["id"])
    if not row:
        raise HTTPException(status_code=404, detail="Задача не найдена")
    downloader.manager.cancel(job_id)
    return {"ok": True}
