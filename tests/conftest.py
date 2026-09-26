import pytest
from fastapi.testclient import TestClient

from app import db
from app.config import settings
from app.main import app


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "db_path", str(tmp_path / "test.db"))
    monkeypatch.setattr(settings, "admin_token", "secret")
    monkeypatch.setattr(settings, "llm_enabled", False)
    db._initialised.clear()
    yield


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


ADMIN = {"X-Admin-Token": "secret"}
