from __future__ import annotations

import json
import logging
import threading
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

from yandex_music import Track
from ymd import core

from .. import db
from ..config import settings
from ..schemas import DownloadRequest
from . import converter, yandex

logger = logging.getLogger("ymd-worker")


class Job:
    def __init__(self, job_id: str, user_id: int, req: DownloadRequest, token: str) -> None:
        self.id = job_id
        self.user_id = user_id
        self.req = req
        self.token = token
        self.status = "queued"
        self.total: int | None = None
        self.done = 0
        self.skipped = 0
        self.failed = 0
        self.current = ""
        self.error: str | None = None
        self.logs: list[str] = []
        self.created_at = time.time()
        self.started_at: float | None = None
        self.finished_at: float | None = None
        self.cancel_requested = threading.Event()

    def log(self, message: str) -> None:
        line = f"[{time.strftime('%H:%M:%S')}] {message}"
        self.logs.append(line)
        if len(self.logs) > settings.max_log_lines:
            self.logs = self.logs[-settings.max_log_lines:]
        self.persist()

    def persist(self) -> None:
        db.update_job(
            self.id,
            {
                "status": self.status,
                "total": self.total,
                "done": self.done,
                "skipped": self.skipped,
                "failed": self.failed,
                "current": self.current,
                "error": self.error,
                "logs_json": json.dumps(self.logs[-settings.max_log_lines:], ensure_ascii=False),
                "started_at": self.started_at,
                "finished_at": self.finished_at,
            },
        )

    def to_dict(self, logs: bool = False, log_offset: int = 0) -> dict[str, Any]:
        urls = yandex.extract_urls(self.req)
        title = f"Пакетная загрузка ({len(urls)} ссылок)" if len(urls) > 1 else (urls[0] if urls else "")
        data: dict[str, Any] = {
            "id": self.id,
            "status": self.status,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "total": self.total,
            "done": self.done,
            "skipped": self.skipped,
            "failed": self.failed,
            "current": self.current,
            "error": self.error,
            "title": title,
            "url": title,
            "urls_count": len(urls),
            "quality": self.req.quality,
        }
        if logs:
            data["logs"] = self.logs[log_offset:]
            data["log_offset"] = len(self.logs)
        return data


class JobManager:
    def __init__(self) -> None:
        self._jobs: dict[str, Job] = {}
        self._queue: list[str] = []
        self._lock = threading.Lock()
        self._event = threading.Event()
        self._stop = threading.Event()
        self._thread = self._new_thread()

    def _new_thread(self) -> threading.Thread:
        return threading.Thread(target=self._worker_loop, name="ymd-worker", daemon=True)

    def start(self) -> None:
        if self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = self._new_thread()
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._event.set()
        if self._thread.is_alive():
            self._thread.join(timeout=5)

    def submit(self, user_id: int, req: DownloadRequest, token: str) -> Job:
        job_id = uuid.uuid4().hex[:12]
        job = Job(job_id, user_id, req, token)
        urls = yandex.extract_urls(req)
        title = f"Пакетная загрузка ({len(urls)} ссылок)" if len(urls) > 1 else (urls[0] if urls else "")
        db.insert_job(
            {
                "id": job.id,
                "user_id": user_id,
                "status": "queued",
                "request_json": json.dumps(req.model_dump(), ensure_ascii=False),
                "title": title,
                "urls_count": len(urls),
                "total": None,
                "done": 0,
                "skipped": 0,
                "failed": 0,
                "current": "",
                "error": None,
                "logs_json": "[]",
                "created_at": job.created_at,
                "started_at": None,
                "finished_at": None,
            }
        )
        db.prune_jobs(user_id, settings.job_retention)
        with self._lock:
            self._jobs[job.id] = job
            self._queue.append(job.id)
            self._event.set()
        job.log("Задача поставлена в очередь")
        return job

    def get_active(self, job_id: str) -> Job | None:
        with self._lock:
            return self._jobs.get(job_id)

    def cancel(self, job_id: str) -> bool:
        job = self.get_active(job_id)
        if not job or job.status not in {"queued", "running"}:
            return False
        job.cancel_requested.set()
        job.log("Запрошена отмена")
        if job.status == "queued":
            job.status = "cancelled"
            job.finished_at = time.time()
            job.persist()
        return True

    def _worker_loop(self) -> None:
        while not self._stop.is_set():
            self._event.wait(timeout=1)
            next_id: str | None = None
            with self._lock:
                if self._queue:
                    next_id = self._queue.pop(0)
                else:
                    self._event.clear()
            if not next_id:
                continue
            job = self.get_active(next_id)
            if job:
                try:
                    self._run_job(job)
                except Exception as exc:
                    logger.exception("Unhandled job error")
                    job.status = "failed"
                    job.error = str(exc)
                    job.finished_at = time.time()
                    job.persist()

    @staticmethod
    def _safe_stop(job: Job) -> Callable[[], bool]:
        return lambda: job.cancel_requested.is_set()

    @staticmethod
    def _sanitize_name(value: str) -> str:
        cleaned = value.strip()
        for char in '/\\:*?"<>|\n\r\t':
            cleaned = cleaned.replace(char, "_")
        cleaned = " ".join(cleaned.split())
        return cleaned.strip(" .") or "unknown"

    @staticmethod
    def _trim_to_bytes(value: str, limit: int = 180) -> str:
        data = value.encode("utf-8")
        if len(data) <= limit:
            return value
        cut = data[:limit]
        while cut:
            try:
                return cut.decode("utf-8").rstrip()
            except UnicodeDecodeError:
                cut = cut[:-1]
        return "track"

    @staticmethod
    def _track_basename(track: Track) -> str:
        artists = ", ".join(a.name for a in track.artists if a.name).strip() or "Unknown Artist"
        title = core.full_title(track).strip() or str(track.id)
        album = ""
        if track.albums:
            album = core.full_title(track.albums[0]).strip()
        name = f"{artists} - {title}"
        if album:
            name = f"{name} ({album})"
        return JobManager._trim_to_bytes(JobManager._sanitize_name(name), 180)

    @staticmethod
    def _target_path(base: Path, track: Track) -> Path:
        # File name format is fixed: "Artist - Title (Album).ext"; metadata stays in tags.
        return base / JobManager._track_basename(track)

    @staticmethod
    def _preserve_cover(source: Path, base_path: Path, req: DownloadRequest) -> None:
        if req.embed_cover or not req.flat_folder:
            return
        for suffix in (".jpg", ".png"):
            cover = source.parent / f"cover{suffix}"
            if cover.is_file():
                named = base_path.parent / f"{base_path.name} - cover{suffix}"
                named.unlink(missing_ok=True)
                cover.replace(named)
                return

    @staticmethod
    def _finalize(tmp_path: Path, final_path: Path, req: DownloadRequest) -> Path:
        if not req.convert_mp3:
            tmp_path.rename(final_path)
            return final_path

        converter.ensure_ffmpeg()
        mp3_path = final_path.with_suffix(".mp3")
        converter.convert_to_mp3(tmp_path, mp3_path, req.mp3_bitrate)
        tmp_path.unlink(missing_ok=True)
        return mp3_path

    def _run_job(self, job: Job) -> None:
        job.status = "running"
        job.started_at = time.time()
        job.persist()
        job.log("Запуск задачи")
        try:
            urls = yandex.extract_urls(job.req)
            if not urls:
                raise ValueError("Не указано ни одной ссылки")
            user = db.get_user_by_id(job.user_id)
            if not user:
                raise ValueError("Пользователь не найден")
            dest = db.resolve_user_path(job.user_id, user["username"], job.req.subdir)
            job.log(f"Папка назначения: {dest}")
            if job.req.convert_mp3:
                job.log(f"Конвертация в MP3 {job.req.mp3_bitrate} kbps")
            if job.req.flat_folder:
                job.log("Режим: все треки в одну папку")

            lyrics = core.LyricsFormat(job.req.lyrics_format)
            cover_res = -1 if job.req.cover_resolution == "original" else int(job.req.cover_resolution)
            quality = core.CoreTrackQuality(job.req.quality)
            client = core.init_client(
                token=job.token,
                timeout=job.req.timeout,
                max_try_count=job.req.tries,
                retry_delay=job.req.retry_delay,
            )
            covers: dict[int, core.AlbumCover] = {}

            for idx, url in enumerate(urls, 1):
                if job.cancel_requested.is_set():
                    break
                prefix = f"[{idx}/{len(urls)}] " if len(urls) > 1 else ""
                job.log(f"{prefix}Обработка: {url}")
                try:
                    target = yandex.parse_target(url)
                    tracks, total = yandex.collect_tracks(client, target, job.req, job.log, self._safe_stop(job))
                except Exception as exc:
                    job.failed += 1
                    job.log(f"{prefix}Ошибка URL: {exc}")
                    continue
                if total and len(urls) == 1:
                    job.total = total

                for track in tracks:
                    if job.cancel_requested.is_set():
                        break
                    if not track.available:
                        job.skipped += 1
                        job.done += 1
                        job.log(f"{prefix}Пропуск (недоступен)")
                        continue

                    base_path = self._target_path(dest, track)
                    suffix = ".mp3" if job.req.convert_mp3 else None
                    existing = (
                        [base_path.with_suffix(".mp3")]
                        if suffix
                        else [base_path.with_suffix(s) for s in converter.audio_suffixes()]
                    )
                    if job.req.skip_existing and any(p.is_file() for p in existing):
                        job.skipped += 1
                        job.done += 1
                        job.log(f"{prefix}Пропуск (уже есть): {base_path.name}")
                        continue

                    base_path.parent.mkdir(parents=True, exist_ok=True)
                    try:
                        downloadable = core.to_downloadable_track(track, quality, base_path)
                        artists = ", ".join(a.name for a in track.artists if a.name)
                        job.current = f"{artists} - {track.title}"
                        job.log(f"{prefix}Загрузка: {job.current}")

                        # Download into temporary path, then optionally convert.
                        tmp_path = downloadable.path
                        core.download_track(
                            track_info=downloadable,
                            lyrics_format=lyrics,
                            embed_cover=job.req.embed_cover,
                            cover_resolution=cover_res,
                            covers_cache=covers,
                            compatibility_level=job.req.compatibility_level,
                        )
                        self._preserve_cover(tmp_path, base_path, job.req)
                        if job.req.convert_mp3:
                            mp3 = self._finalize(tmp_path, base_path.with_suffix(".mp3"), job.req)
                            job.log(f"{prefix}Сконвертировано: {mp3.name}")
                        job.done += 1
                    except Exception as exc:
                        job.failed += 1
                        job.done += 1
                        job.log(f"{prefix}Ошибка: {exc}")
                    if job.req.delay > 0:
                        time.sleep(job.req.delay)

            if job.cancel_requested.is_set():
                job.status = "cancelled"
                job.log("Задача отменена")
            else:
                job.status = "completed"
                job.log(f"Готово. Обработано: {job.done}, пропущено: {job.skipped}, ошибок: {job.failed}")
        except Exception as exc:
            job.status = "failed"
            job.error = str(exc)
            job.log(f"Фатальная ошибка: {exc}")
        finally:
            job.finished_at = time.time()
            job.current = ""
            job.persist()
            with self._lock:
                self._jobs.pop(job.id, None)


manager = JobManager()


def job_from_row(row: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": row["id"],
        "status": row["status"],
        "created_at": row["created_at"],
        "started_at": row["started_at"],
        "finished_at": row["finished_at"],
        "total": row["total"],
        "done": row["done"],
        "skipped": row["skipped"],
        "failed": row["failed"],
        "current": row["current"],
        "error": row["error"],
        "title": row["title"],
        "url": row["title"],
        "urls_count": row["urls_count"],
    }
    try:
        payload = json.loads(row["request_json"])
        data["quality"] = payload.get("quality", 0)
    except (ValueError, TypeError):
        pass
    return data
