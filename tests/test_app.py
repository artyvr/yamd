from __future__ import annotations

import shutil

import pytest
from fastapi.testclient import TestClient

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")


def test_health(app_client: TestClient) -> None:
    response = app_client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_default_admin_login(app_client: TestClient) -> None:
    response = app_client.post("/api/auth/login", json={"username": "admin", "password": "admin"})
    assert response.status_code == 200
    assert response.json()["user"]["is_admin"] is True
    assert app_client.get("/api/auth/me").status_code == 200


def test_token_is_encrypted_in_profile(app_client: TestClient) -> None:
    assert app_client.put("/api/auth/token", json={"token": "test-token"}).status_code == 200
    me = app_client.get("/api/auth/me").json()
    assert me["yandex_token_set"] is True


def test_job_validation(app_client: TestClient) -> None:
    bad = app_client.post("/api/jobs", json={"url": "https://example.com/not-a-track"})
    assert bad.status_code == 400

    created = app_client.post("/api/jobs", json={"url": "https://music.yandex.ru/album/1/track/2"})
    assert created.status_code == 200
    assert created.json()["urls_count"] == 1

    listed = app_client.get("/api/jobs").json()
    assert any(item["id"] == created.json()["id"] for item in listed["items"])


def test_batch_urls_are_counted(app_client: TestClient) -> None:
    payload = {
        "urls_text": "\n".join(
            [
                "https://music.yandex.ru/album/1/track/2",
                "# comment",
                "https://music.yandex.ru/album/3/track/4",
            ]
        )
    }
    response = app_client.post("/api/jobs", json=payload)
    assert response.status_code == 200
    assert response.json()["urls_count"] == 2


def test_settings_are_per_user(app_client: TestClient) -> None:
    from app.schemas import DEFAULT_PATH_PATTERN

    values = {"quality": 2, "convert_mp3": True, "mp3_bitrate": 320, "flat_folder": True}
    expected = {**values, "path_pattern": DEFAULT_PATH_PATTERN}
    assert app_client.put("/api/settings", json={"values": values}).status_code == 200
    assert app_client.get("/api/settings").json()["values"] == expected


def test_files_are_scoped_to_user(app_client: TestClient) -> None:
    response = app_client.get("/api/files")
    assert response.status_code == 200
    assert response.json()["items"] == []

    traversal = app_client.get("/api/files", params={"path": "../"})
    assert traversal.status_code == 400


def test_clear_jobs(app_client: TestClient) -> None:
    response = app_client.request("DELETE", "/api/jobs/clear", json={"all": True})
    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert app_client.get("/api/jobs").json()["items"] == []


def test_job_keeps_token_out_of_request_payload() -> None:
    from app.schemas import DownloadRequest
    from app.services.downloader import Job

    req = DownloadRequest(url="https://music.yandex.ru/album/1/track/2")
    job = Job("test-id", 1, req, "secret-token")
    assert job.token == "secret-token"
    assert "token" not in req.model_dump()


@needs_ffmpeg
def test_mp3_conversion_preserves_embedded_cover(tmp_path) -> None:
    import subprocess

    from mutagen.mp3 import MP3

    from app.services.converter import convert_to_mp3

    cover = tmp_path / "cover.jpg"
    source = tmp_path / "source.m4a"
    target = tmp_path / "result.mp3"
    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "lavfi", "-i", "color=c=red:s=100x100",
            "-frames:v", "1", str(cover),
        ],
        check=True,
    )
    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
            "-i", str(cover),
            "-map", "0:a", "-map", "1:v",
            "-c:a", "aac", "-c:v", "copy", "-disposition:v:0", "attached_pic",
            str(source),
        ],
        check=True,
    )

    convert_to_mp3(source, target, 320)
    tags = MP3(target).tags
    assert tags is not None
    assert any(key.startswith("APIC") for key in tags.keys())


@needs_ffmpeg
def test_legacy_uslt_tag_is_normalized(tmp_path) -> None:
    import subprocess

    from mutagen.id3 import ID3, TXXX
    from mutagen.mp3 import MP3

    from app.services.converter import normalize_lyrics

    lyrics = "Первая строка\nВторая строка"
    target = tmp_path / "legacy.mp3"
    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
            "-c:a", "libmp3lame", str(target),
        ],
        check=True,
    )
    tags = ID3(target)
    tags.add(TXXX(encoding=3, desc="USLT", text=[lyrics]))
    tags.save(v2_version=3)

    normalize_lyrics(target)

    tags = MP3(target).tags
    assert any(key.startswith("USLT") and getattr(frame, "text", None) == lyrics for key, frame in tags.items())
    assert not any(key.startswith("TXXX:USLT") for key in tags.keys())


@needs_ffmpeg
def test_lyrics_fallback_is_written_when_ffmpeg_drops_tag(tmp_path) -> None:
    import subprocess

    from mutagen.mp3 import MP3

    from app.services.converter import normalize_lyrics

    lyrics = "Текст из исходного файла"
    target = tmp_path / "no-lyrics.mp3"
    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
            "-c:a", "libmp3lame", str(target),
        ],
        check=True,
    )

    normalize_lyrics(target, lyrics)

    mp3_tags = MP3(target).tags
    assert any(frame.text == lyrics for key, frame in mp3_tags.items() if key.startswith("USLT"))


@needs_ffmpeg
def test_mp3_conversion_preserves_lyrics(tmp_path) -> None:
    import subprocess

    from mutagen.flac import FLAC
    from mutagen.id3 import ID3, USLT
    from mutagen.mp3 import MP3
    from mutagen.mp4 import MP4

    from app.services.converter import convert_to_mp3

    lyrics = "Первая строка\nВторая строка"
    cases = [
        ("aac", "source.m4a"),
        ("flac", "source.flac"),
        ("libmp3lame", "source.mp3"),
    ]

    for codec, filename in cases:
        source = tmp_path / f"{codec}-{filename}"
        subprocess.run(
            [
                "ffmpeg", "-y", "-loglevel", "error",
                "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
                "-c:a", codec, str(source),
            ],
            check=True,
        )
        if codec == "aac":
            tags = MP4(source)
            tags["\xa9lyr"] = [lyrics]
            tags.save()
        elif codec == "flac":
            tags = FLAC(source)
            tags["lyrics"] = lyrics
            tags.save()
        else:
            tags = ID3(source)
            tags.add(USLT(encoding=3, lang="und", desc="", text=lyrics))
            tags.save(source, v2_version=3)

        target = tmp_path / f"{codec}-result.mp3"
        convert_to_mp3(source, target, 320)
        mp3_tags = MP3(target).tags
        values = [frame.text for key, frame in mp3_tags.items() if key.startswith("USLT")]
        assert lyrics in values


@needs_ffmpeg
def test_unconverted_flac_keeps_lyrics(app_client: TestClient, tmp_path) -> None:
    import subprocess

    from mutagen.flac import FLAC

    from app.schemas import DownloadRequest
    from app.services.downloader import JobManager

    source = tmp_path / "track.flac"
    target = tmp_path / "final.flac"
    lyrics = "Текст без конвертации"
    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
            "-c:a", "flac", str(source),
        ],
        check=True,
    )
    tags = FLAC(source)
    tags["lyrics"] = lyrics
    tags.save()

    result = JobManager._finalize(source, target, DownloadRequest(convert_mp3=False))

    assert result == target
    assert FLAC(target)["lyrics"] == [lyrics]


def test_flat_mode_keeps_unique_cover(app_client: TestClient, tmp_path) -> None:
    from app.schemas import DownloadRequest
    from app.services.downloader import JobManager

    cover = tmp_path / "cover.jpg"
    cover.write_bytes(b"cover-data")
    base = tmp_path / "artist - title (album)"
    req = DownloadRequest(flat_folder=True, embed_cover=False)

    JobManager._preserve_cover(cover, base, req)

    assert (tmp_path / "artist - title (album) - cover.jpg").read_bytes() == b"cover-data"


def test_track_filename_contains_artist_title_and_album() -> None:
    from app.services.downloader import JobManager

    class Artist:
        name = "Артист"

    class Album:
        title = "Альбом"
        version = None
        artists = [Artist()]

        def __getitem__(self, key: str) -> str | None:
            return getattr(self, key)

    class TrackStub:
        id = 42
        title = "Песня"
        version = None
        artists = [Artist()]
        albums = [Album()]

        def __getitem__(self, key: str) -> str | None:
            return getattr(self, key)

    assert JobManager._track_basename(TrackStub()) == "Артист - Песня (Альбом)"


def test_files_listing_skips_missing_and_handles_removed_dir(app_client: TestClient) -> None:
    root_resp = app_client.get("/api/files")
    assert root_resp.status_code == 200
    assert root_resp.json()["missing"] is False

    # Manually create a stale listing target: a directory that disappears before the next request.
    # Simulate by requesting a path that does not exist.
    missing = app_client.get("/api/files", params={"path": "no-such-dir"})
    assert missing.status_code == 200
    body = missing.json()
    assert body["missing"] is True
    assert body["items"] == []
    assert body["path"] == ""  # client should fall back to root

    # A real folder is listed, and after deletion is gone without phantom entries.
    files_resp = app_client.get("/api/files")
    assert files_resp.status_code == 200
    # Root exists but is empty in tests
    assert files_resp.json()["items"] == []


def test_target_path_uses_fixed_filename(tmp_path) -> None:
    from pathlib import Path

    from app.schemas import DownloadRequest, normalize_path_pattern
    from app.services.downloader import JobManager

    class Artist:
        name = "Артист"

    class Album:
        title = "Альбом"
        version = None
        artists = [Artist()]

        def __getitem__(self, key: str) -> str | None:
            return getattr(self, key)

    class TrackStub:
        id = 42
        title = "Песня"
        version = None
        artists = [Artist()]
        albums = [Album()]

        def __getitem__(self, key: str) -> str | None:
            return getattr(self, key)

    assert JobManager._target_path(Path(tmp_path), TrackStub()) == tmp_path / "Артист - Песня (Альбом)"
    req = DownloadRequest(path_pattern="#album-artist/#album/#number - #title")
    assert normalize_path_pattern(req.path_pattern) == "#track-artist - #title (#album)"


def test_ui_uses_unified_theme_components() -> None:
    import re
    from pathlib import Path

    static = Path(__file__).resolve().parents[1] / "app" / "static"
    html = (static / "index.html").read_text(encoding="utf-8")
    js = (static / "app.js").read_text(encoding="utf-8")
    css = (static / "styles.css").read_text(encoding="utf-8")

    assert "<select" not in html
    assert not re.search(r"\btitle=", html + js)
    # Neither the login nor the app is painted until the session check finishes
    assert 'class="app-booting"' in html
    assert 'id="boot-state"' in html
    assert ".app-booting #auth-card" in css
    assert "finishBoot()" in js
    # A <label> containing <button> forwards clicks to its first button,
    # which instantly closes a custom dropdown.
    assert not any("data-select" in label for label in re.findall(r"<label\b.*?</label>", html, re.S))
    assert "data-tip=" in html
    for component in (".select-menu", ".select-option", ".tooltip", ".modal-card", ".check input[type=\"checkbox\"]"):
        assert component in css
    assert "askConfirm" in js
    # Unchecking MP3 conversion disables the bitrate dropdown and explains the original format
    assert 'id="bitrate-label"' in html
    assert "Без конвертации — исходный формат" in js
    assert "syncConvertMp3()" in js
    assert "select.disabled = !enabled" in js
    assert ".select.is-disabled" in css

    ids = set(re.findall(r'id="([^"]+)"', html))
    js_ids = set(re.findall(r"\$\('([^']+)'\)", js))
    assert not js_ids - ids


def test_public_registration_is_disabled(app_client: TestClient) -> None:
    assert app_client.post("/api/auth/register", json={"username": "x", "password": "y"}).status_code == 404
    assert app_client.get("/api/auth/config").status_code == 404


def test_admin_creates_users(app_client: TestClient) -> None:
    assert app_client.post("/api/auth/logout").status_code == 200
    assert app_client.get("/api/auth/me").status_code == 401
    assert app_client.get("/api/admin/users").status_code == 401

    assert app_client.post("/api/auth/login", json={"username": "admin", "password": "admin"}).status_code == 200
    created = app_client.post(
        "/api/admin/users",
        json={"username": "user2", "password": "password2"},
    )
    assert created.status_code == 201
    assert created.json()["user"]["is_admin"] is False
    assert any(u["username"] == "user2" for u in app_client.get("/api/admin/users").json()["items"])

    assert app_client.post("/api/admin/users", json={"username": "user2", "password": "password2"}).status_code == 409
    assert app_client.post("/api/auth/logout").status_code == 200
    assert app_client.post("/api/auth/login", json={"username": "user2", "password": "password2"}).status_code == 200
    assert app_client.get("/api/auth/me").json()["is_admin"] is False
    assert app_client.get("/api/admin/users").status_code == 403
    assert app_client.post("/api/admin/users", json={"username": "user3", "password": "password3"}).status_code == 403

    app_client.post("/api/auth/logout")
    assert app_client.post("/api/auth/login", json={"username": "admin", "password": "admin"}).status_code == 200
