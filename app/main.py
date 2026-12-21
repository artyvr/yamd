from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import __version__, db, security
from .api import routes_admin, routes_auth, routes_files, routes_jobs, routes_settings
from .config import settings
from .services.downloader import manager

logger = logging.getLogger("ymd-web")
STATIC_DIR = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    if db.count_users() == 0:
        db.create_user(
            settings.admin_username,
            security.hash_password(settings.admin_password),
            is_admin=True,
        )
        logger.warning("Создан пользователь по умолчанию: %s / %s", settings.admin_username, settings.admin_password)
    recovered = db.recover_orphaned_jobs()
    if recovered:
        logger.warning("Помечено прерванных задач после перезапуска: %d", recovered)
    manager.start()
    try:
        yield
    finally:
        manager.stop()
        db.close_conn()


app = FastAPI(
    title="Yandex Music Downloader Web UI",
    version=__version__,
    lifespan=lifespan,
)

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

app.include_router(routes_auth.router)
app.include_router(routes_admin.router)
app.include_router(routes_jobs.router)
app.include_router(routes_files.router)
app.include_router(routes_settings.router)


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> FileResponse:
    return FileResponse(STATIC_DIR / "favicon.svg", media_type="image/svg+xml")


@app.get("/api/health", tags=["system"])
def health() -> dict[str, str]:
    return {"status": "ok", "version": __version__}
