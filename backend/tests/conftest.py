from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agentx.core.config import Settings  # noqa: E402
from agentx.main import create_app  # noqa: E402

TEST_USER = {"username": "owner", "password": "test-password-123", "display_name": "Owner"}


@pytest.fixture
def app(tmp_path):
    cfg = Settings(data_dir=tmp_path / "data", brains_dir=tmp_path / "brains", enable_background=False,
                   frontend_dist=tmp_path / "nodist")
    application = create_app(cfg)
    c = application.state.container
    c.settings.set("model.main", {"provider": "demo", "model": "demo"})
    c.settings.set("model.background", {"provider": "demo", "model": "demo"})
    return application


@pytest.fixture
def client(app):
    with TestClient(app) as cl:
        r = cl.post("/api/auth/setup", json=TEST_USER)
        assert r.status_code == 200, r.text
        yield cl


@pytest.fixture
def container(app):
    return app.state.container


def read_sse(client: TestClient, url: str) -> list[dict]:
    events = []
    with client.stream("GET", url) as r:
        for line in r.iter_lines():
            if line.startswith("data:"):
                events.append(json.loads(line[5:]))
    return events
