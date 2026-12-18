"""Unit tests: run with  python -m pytest -v

TestClient calls the app in memory (no server, no network), so these are
fast and need nothing running.
"""

import json
import logging

import pytest
from fastapi.testclient import TestClient

from app import __version__
from app.config import Settings
from app.logging_config import JsonFormatter
from app.main import create_app


@pytest.fixture
def client():
    settings = Settings(app_env="test", greeting="Hi from tests", git_commit="abc1234")
    return TestClient(create_app(settings))


# --- Endpoints ----------------------------------------------------------------


def test_home_returns_greeting_and_environment(client):
    response = client.get("/")
    assert response.status_code == 200
    assert response.json() == {"message": "Hi from tests", "environment": "test"}


def test_health_is_ok(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_version_shows_version_and_commit(client):
    response = client.get("/version")
    assert response.status_code == 200
    assert response.json() == {"version": __version__, "commit": "abc1234"}


def test_unknown_path_is_404(client):
    assert client.get("/nope").status_code == 404


def test_only_get_is_allowed_on_health(client):
    assert client.post("/health").status_code == 405


# --- Settings from environment variables -------------------------------------------


def test_defaults_when_no_variables_are_set():
    s = Settings.from_env({})
    assert (s.app_env, s.log_level, s.port, s.git_commit) == ("local", "INFO", 8000, "unknown")


def test_variables_override_defaults():
    s = Settings.from_env(
        {
            "APP_ENV": "dev",
            "APP_GREETING": "Hola",
            "LOG_LEVEL": "debug",
            "PORT": "9000",
            "GIT_COMMIT": "deadbee",
        }
    )
    got = (s.app_env, s.greeting, s.log_level, s.port, s.git_commit)
    assert got == ("dev", "Hola", "DEBUG", 9000, "deadbee")


@pytest.mark.parametrize(
    "bad", [{"LOG_LEVEL": "LOUD"}, {"PORT": "abc"}, {"PORT": "0"}, {"PORT": "70000"}]
)
def test_bad_variables_are_rejected(bad):
    with pytest.raises(ValueError):
        Settings.from_env(bad)


# --- Logging ------------------------------------------------------------------


def test_log_lines_are_json_with_extra_fields():
    record = logging.LogRecord("app.requests", logging.INFO, __file__, 1, "GET / 200", None, None)
    record.status = 200
    record.path = "/"
    entry = json.loads(JsonFormatter().format(record))
    assert entry["level"] == "INFO"
    assert entry["message"] == "GET / 200"
    assert entry["status"] == 200
    assert entry["path"] == "/"
    assert entry["time"].endswith("Z")


def test_each_request_is_logged(client, caplog):
    with caplog.at_level(logging.INFO, logger="app.requests"):
        client.get("/")
    lines = [r for r in caplog.records if r.name == "app.requests"]
    assert lines, "the request was not logged"
    assert lines[-1].status == 200
    assert lines[-1].path == "/"


def test_health_checks_are_not_logged_at_info(client, caplog):
    with caplog.at_level(logging.INFO, logger="app.requests"):
        client.get("/health")
    assert not [r for r in caplog.records if r.name == "app.requests"]
