from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from mutagen import File as MutagenFile
from mutagen import MutagenError
from mutagen.id3 import ID3, USLT, ID3NoHeaderError
from mutagen.mp4 import MP4
from ymd import core


class ConversionError(RuntimeError):
    pass


def ensure_ffmpeg() -> None:
    if shutil.which("ffmpeg") is None:
        raise ConversionError("ffmpeg не найден в контейнере")


def _join_text(values: list[object]) -> str | None:
    parts: list[str] = []
    for value in values:
        if isinstance(value, str):
            if value:
                parts.append(value)
        elif isinstance(value, (list, tuple)):
            parts.extend(str(item) for item in value if item)
        elif value is not None:
            parts.append(str(value))
    return "\n".join(parts) or None


def _uslt_text(tags: ID3) -> str | None:
    for key, frame in tags.items():
        if key.startswith("USLT"):
            return _join_text([getattr(frame, "text", None)])
    return None


def read_lyrics(source: Path) -> str | None:
    """Read lyrics from the source file with mutagen, independent of ffmpeg mapping."""
    suffix = source.suffix.lower()
    try:
        if suffix == ".mp3":
            try:
                tags = ID3(source)
            except ID3NoHeaderError:
                return None
            values = [
                getattr(frame, "text", None)
                for key, frame in tags.items()
                if key.startswith("USLT") or key.startswith("TXXX:USLT")
            ]
            return _join_text(values)
        if suffix in {".m4a", ".mp4", ".aac"}:
            tags = MP4(source).tags
            if not tags:
                return None
            return _join_text([tags.get("\xa9lyr") or tags.get("©lyr")])
        audio = MutagenFile(source)
        if audio is None or audio.tags is None:
            return None
        for key in ("lyrics", "LYRICS", "unsyncedlyrics"):
            if key in audio.tags:
                return _join_text([audio.tags[key]])
    except (MutagenError, OSError, ValueError):
        return None
    return None


def normalize_lyrics(target: Path, fallback: str | None = None) -> None:
    """Ensure the result has a standard ID3 USLT frame players can read."""
    try:
        tags = ID3(target)
    except ID3NoHeaderError:
        if not fallback:
            return
        tags = ID3()
    legacy = [key for key in tags.keys() if key.startswith("TXXX:USLT")]
    legacy_text = _join_text(
        [getattr(tags[key], "text", None) for key in legacy]
    )
    changed = False
    if legacy:
        for key in legacy:
            tags.delall(key)
        changed = True
    if _uslt_text(tags) is None:
        text = legacy_text or fallback
        if text:
            tags.setall("USLT::und", [USLT(encoding=3, lang="und", desc="", text=text)])
            changed = True
    if changed:
        tags.save(target, v2_version=3)


def convert_to_mp3(source: Path, target: Path, bitrate: int = 320) -> None:
    ensure_ffmpeg()
    target.parent.mkdir(parents=True, exist_ok=True)
    fallback_lyrics = read_lyrics(source)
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
    normalize_lyrics(target, fallback_lyrics)


def audio_suffixes() -> set[str]:
    return set(core.AUDIO_FILE_SUFFIXES)
