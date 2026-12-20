from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from mutagen.id3 import ID3, USLT, ID3NoHeaderError
from ymd import core


class ConversionError(RuntimeError):
    pass


def ensure_ffmpeg() -> None:
    if shutil.which("ffmpeg") is None:
        raise ConversionError("ffmpeg не найден в контейнере")


def normalize_lyrics(target: Path) -> None:
    """Convert ffmpeg's TXXX:USLT fallback into a standard ID3 USLT frame."""
    try:
        tags = ID3(target)
    except ID3NoHeaderError:
        return
    legacy = [key for key in tags.keys() if key.startswith("TXXX:USLT")]
    if not legacy:
        return
    text = "\n".join(
        "\n".join(str(part) for part in tags[key].text)
        for key in legacy
        if getattr(tags[key], "text", None)
    )
    for key in legacy:
        tags.delall(key)
    if text:
        tags.setall("USLT::und", [USLT(encoding=3, lang="und", desc="", text=text)])
    tags.save(target, v2_version=3)


def convert_to_mp3(source: Path, target: Path, bitrate: int = 320) -> None:
    ensure_ffmpeg()
    target.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-i", str(source),
        "-map", "0:a:0",
        "-map", "0:v:0?",
        "-map_metadata", "0",
        "-c:a", "libmp3lame",
        "-b:a", f"{bitrate}k",
        "-c:v", "copy",
        "-disposition:v:0", "attached_pic",
        "-id3v2_version", "3",
        str(target),
    ]
    result = subprocess.run(cmd, check=False, capture_output=True, text=True)
    if result.returncode != 0:
        message = (result.stderr or result.stdout or "неизвестная ошибка ffmpeg").strip()
        raise ConversionError(message)
    normalize_lyrics(target)


def audio_suffixes() -> set[str]:
    return set(core.AUDIO_FILE_SUFFIXES)
