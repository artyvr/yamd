from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int, minimum: int, maximum: int) -> int:
    try:
        value = int(os.environ.get(name, default))
    except ValueError:
        return default
    return min(max(value, minimum), maximum)


@dataclass(frozen=True, slots=True)
class Settings:
    download_dir: Path
    data_dir: Path
    db_path: Path
    secret_key: str
    admin_username: str
    admin_password: str
    cookie_secure: bool = False
    max_log_lines: int = 2000
    job_retention: int = 200

    @classmethod
    def from_env(cls) -> Settings:
        download_dir = Path(os.environ.get("DOWNLOAD_DIR", "/downloads")).resolve()
        data_dir = Path(os.environ.get("DATA_DIR", "/data")).resolve()
        download_dir.mkdir(parents=True, exist_ok=True)
        data_dir.mkdir(parents=True, exist_ok=True)
        return cls(
            download_dir=download_dir,
            data_dir=data_dir,
            db_path=data_dir / "ymd.sqlite3",
            secret_key=os.environ.get("SECRET_KEY", "dev-only-change-me"),
            admin_username=os.environ.get("ADMIN_USERNAME", "admin"),
            admin_password=os.environ.get("ADMIN_PASSWORD", "admin"),
            cookie_secure=_env_bool("COOKIE_SECURE", False),
            max_log_lines=_env_int("MAX_LOG_LINES", 2000, 100, 100_000),
            job_retention=_env_int("JOB_RETENTION", 200, 1, 10_000),
        )


settings = Settings.from_env()
