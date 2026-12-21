from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field, field_validator

DEFAULT_PATH_PATTERN = "#track-artist - #title (#album)"
LEGACY_PATH_PATTERNS = {
    "#album-artist/#album/#number - #title",
    "#track-artist-#title",
    "#track-artist - #title",
}


def normalize_path_pattern(value: str) -> str:
    value = (value or "").strip()
    if not value or value in LEGACY_PATH_PATTERNS:
        return DEFAULT_PATH_PATTERN
    return value


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1, max_length=256)


class CreateUserRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=32, pattern=r"^[A-Za-z0-9_.-]+$")
    password: str = Field(..., min_length=8, max_length=256)
    is_admin: bool = False

    @field_validator("username")
    @classmethod
    def clean_username(cls, value: str) -> str:
        return value.strip()


class TokenRequest(BaseModel):
    token: str = Field(..., min_length=1)


class DownloadRequest(BaseModel):
    url: str = ""
    urls: list[str] = Field(default_factory=list)
    urls_text: str = ""
    quality: int = Field(0, ge=0, le=2)
    lyrics_format: str = Field("none")
    embed_cover: bool = True
    cover_resolution: str = "400"
    skip_existing: bool = True
    only_music: bool = False
    stick_to_artist: bool = False
    compatibility_level: int = Field(1, ge=0, le=1)
    delay: int = Field(0, ge=0, le=30)
    timeout: int = Field(20, ge=1, le=120)
    tries: int = Field(20, ge=0, le=100)
    retry_delay: int = Field(5, ge=0, le=120)
    path_pattern: str = Field(DEFAULT_PATH_PATTERN, min_length=1)
    unsafe_path: bool = False
    subdir: str = ""
    flat_folder: bool = False
    convert_mp3: bool = False
    mp3_bitrate: int = Field(320, ge=64, le=320)

    @field_validator("lyrics_format")
    @classmethod
    def validate_lyrics(cls, value: str) -> str:
        if value not in {"none", "text", "lrc"}:
            raise ValueError("lyrics_format должен быть none, text или lrc")
        return value

    @field_validator("cover_resolution")
    @classmethod
    def validate_cover(cls, value: str) -> str:
        value = value.strip().lower()
        if value == "original":
            return value
        try:
            number = int(value)
        except ValueError as exc:
            raise ValueError("cover_resolution должен быть числом или original") from exc
        if number < 100 or number > 5000:
            raise ValueError("Разрешение обложки должно быть от 100 до 5000")
        return str(number)


class SettingsPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)


class ClearJobsRequest(BaseModel):
    ids: list[str] = Field(default_factory=list)
    status: str | None = None
    all: bool = False
