from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from ymd import core


class ConversionError(RuntimeError):
    pass


def ensure_ffmpeg() -> None:
    if shutil.which("ffmpeg") is None:
        raise ConversionError("ffmpeg не найден в контейнере")


def convert_to_mp3(source: Path, target: Path, bitrate: int = 320) -> None:
    ensure_ffmpeg()
    target.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-i", str(source),
        "-vn",
        "-map_metadata", "0",
        "-c:a", "libmp3lame",
        "-b:a", f"{bitrate}k",
        str(target),
    ]
    result = subprocess.run(cmd, check=False, capture_output=True, text=True)
    if result.returncode != 0:
        message = (result.stderr or result.stdout or "неизвестная ошибка ffmpeg").strip()
        raise ConversionError(message)


def audio_suffixes() -> set[str]:
    return set(core.AUDIO_FILE_SUFFIXES)
