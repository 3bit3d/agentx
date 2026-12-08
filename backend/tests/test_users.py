"""On a server: the first account needs the setup token, and the owner adds or removes other people."""
from fastapi.testclient import TestClient

from agentx.core.config import Settings
from agentx.main import create_app
from tests.conftest import TEST_USER


def test_setup_token(tmp_path):
    cfg = Settings(data_dir=tmp_path / "data", brains_dir=tmp_path / "brains", enable_background=False,
                   frontend_dist=tmp_path / "nodist", setup_token="s3t-up")
    with TestClient(create_app(cfg)) as cl:
        st = cl.get("/api/auth/status").json()
        assert st["needs_setup"] is True and st["setup_token"] is True
        assert cl.post("/api/auth/setup", json=TEST_USER).status_code == 403
        assert cl.post("/api/auth/setup", json={**TEST_USER, "setup_token": "wrong"}).status_code == 403
        assert cl.post("/api/auth/setup", json={**TEST_USER, "setup_token": "s3t-up"}).status_code == 200
        assert cl.get("/api/auth/status").json()["setup_token"] is False


def test_owner_manages_users(client):
    lan = client.post("/api/auth/users", json={"username": "lan", "password": "lan-password-1", "display_name": "Lan"}).json()
    assert lan["username"] == "lan"
    assert client.post("/api/auth/users", json={"username": "lan", "password": "lan-password-1"}).status_code == 400
    users = client.get("/api/auth/users").json()
    assert [(u["username"], u["owner"], u["me"]) for u in users] == [("owner", True, True), ("lan", False, False)]
    assert client.delete(f"/api/auth/users/{users[0]['id']}").status_code == 400  # not yourself

    # Lan logs in, sees the same AgentX, but cannot manage people
    client.post("/api/auth/logout")
    assert client.post("/api/auth/login", json={"username": "lan", "password": "lan-password-1"}).status_code == 200
    assert client.get("/api/chat/sessions").status_code == 200
    assert client.post("/api/auth/users", json={"username": "x1", "password": "x-password-1"}).status_code == 403
    assert client.delete(f"/api/auth/users/{users[0]['id']}").status_code == 403

    client.post("/api/auth/logout")
    client.post("/api/auth/login", json=TEST_USER)
    assert client.delete(f"/api/auth/users/{lan['id']}").status_code == 200
    assert client.post("/api/auth/login", json={"username": "lan", "password": "lan-password-1"}).status_code == 401
