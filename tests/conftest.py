from __future__ import annotations

import os
from collections.abc import Iterator

import pytest


@pytest.fixture(scope="session")
def app_client(tmp_path_factory: pytest.TempPathFactory) -> Iterator[object]:
    root = tmp_path_factory.mktemp("ymd-web")
    os.environ["DOWNLOAD_DIR"] = str(root / "downloads")
    os.environ["DATA_DIR"] = str(root / "data")
    os.environ["SECRET_KEY"] = "test-secret-key"
    os.environ["ADMIN_USERNAME"] = "admin"
    os.environ["ADMIN_PASSWORD"] = "admin"
    os.environ["ALLOW_REGISTRATION"] = "true"

    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as client:
        yield client
