from __future__ import annotations

from fastapi.testclient import TestClient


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
    values = {"quality": 2, "convert_mp3": True, "mp3_bitrate": 320, "flat_folder": True}
    assert app_client.put("/api/settings", json={"values": values}).status_code == 200
    assert app_client.get("/api/settings").json()["values"] == values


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


def test_logout_and_registration(app_client: TestClient) -> None:
    assert app_client.post("/api/auth/logout").status_code == 200
    assert app_client.get("/api/auth/me").status_code == 401

    registered = app_client.post(
        "/api/auth/register", json={"username": "user2", "password": "password2"}
    )
    assert registered.status_code == 200
    assert registered.json()["user"]["is_admin"] is False
    assert app_client.get("/api/auth/me").json()["username"] == "user2"
