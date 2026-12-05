"""System features: two-step login, login throttling."""
from __future__ import annotations

import pytest

from agentx.api.routes import auth as auth_routes
from agentx.core import totp
from tests.conftest import TEST_USER


@pytest.fixture(autouse=True)
def fresh_throttle():
    auth_routes._fails.clear()
    auth_routes._tickets.clear()
    auth_routes._pending.clear()
    yield


def test_totp_matches_rfc_6238():
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # "12345678901234567890"
    assert totp.code_at(secret, 59) == "287082"
    assert totp.code_at(secret, 1111111109) == "081804"
    assert totp.verify(secret, "287082", at=59) == 1
    assert totp.verify(secret, "287 082", at=59) == 1
    assert totp.verify(secret, "287082", last_counter=1, at=59) is None  # already used
    assert totp.verify(secret, "000000", at=59) is None


def _login(client, password=TEST_USER["password"]):
    return client.post("/api/auth/login", json={"username": TEST_USER["username"], "password": password})


def test_two_step_login_flow(client):
    s = client.post("/api/auth/2fa/setup").json()
    assert s["uri"].startswith("otpauth://totp/") and s["secret"] in s["uri"]
    assert client.post("/api/auth/2fa/enable", json={"code": "000000"}).status_code == 400
    r = client.post("/api/auth/2fa/enable", json={"code": totp.code_at(s["secret"])}).json()
    codes = r["backup_codes"]
    assert len(codes) == 10 and r["user"]["two_factor"] and r["user"]["backup_left"] == 10
    assert client.get("/api/auth/status").json()["user"]["two_factor"] is True

    client.post("/api/auth/logout")
    step = _login(client).json()
    assert step["need_2fa"] and "user" not in step
    assert client.get("/api/auth/status").json()["user"] is None  # password alone gives no session
    assert client.post("/api/auth/login/2fa", json={"ticket": step["ticket"], "code": "123456"}).status_code == 401
    # a backup code works once
    ok = client.post("/api/auth/login/2fa", json={"ticket": step["ticket"], "code": codes[0].upper()})
    assert ok.status_code == 200 and ok.json()["user"]["backup_left"] == 9
    client.post("/api/auth/logout")
    again = _login(client).json()
    assert client.post("/api/auth/login/2fa", json={"ticket": again["ticket"], "code": codes[0]}).status_code == 401
    # a ticket is single-use
    assert client.post("/api/auth/login/2fa", json={"ticket": step["ticket"], "code": codes[1]}).status_code == 401

    # turning it off needs the password and a code
    ok = client.post("/api/auth/login/2fa", json={"ticket": again["ticket"], "code": codes[2]})
    assert ok.status_code == 200
    assert client.post("/api/auth/2fa/disable", json={"password": TEST_USER["password"], "code": "000000"}).status_code == 400
    r = client.post("/api/auth/2fa/disable", json={"password": TEST_USER["password"], "code": codes[3]})
    assert r.status_code == 200 and r.json()["user"]["two_factor"] is False
    client.post("/api/auth/logout")
    assert "user" in _login(client).json()


def test_secret_is_encrypted_at_rest(client, container):
    s = client.post("/api/auth/2fa/setup").json()
    client.post("/api/auth/2fa/enable", json={"code": totp.code_at(s["secret"])})
    row = container.db.one("SELECT totp_secret, backup_codes FROM users")
    assert s["secret"] not in row["totp_secret"] and row["totp_secret"].startswith("enc:")


def test_password_guessing_is_throttled(client):
    client.post("/api/auth/logout")
    for _ in range(5):
        assert _login(client, "wrong-password").status_code == 401
    r = _login(client)  # even the right password waits now
    assert r.status_code == 429 and "phút" in r.json()["detail"]


# ---- reminders ---------------------------------------------------------------------------------
def test_one_off_reminder_fires_once_without_a_model(client, container):
    import asyncio
    from datetime import datetime, timedelta
    at = (datetime.now() + timedelta(hours=1)).replace(microsecond=0).isoformat()
    r = client.post("/api/schedules", json={"name": "Gọi khách", "prompt": "Gọi lại anh Nam", "kind": "notify", "at": at})
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["once"] is True and s["kind"] == "notify" and s["cron"] == "@once"
    past = (datetime.now() - timedelta(hours=1)).isoformat()
    assert client.post("/api/schedules", json={"name": "x", "prompt": "x", "at": past}).status_code == 400
    container.schedules.update(s["id"], next_run_at=1)  # due now
    asyncio.run(container.scheduler.tick())
    asyncio.run(asyncio.sleep(0))
    after = container.schedules.get(s["id"])
    assert not after["enabled"] and after["next_run_at"] is None
    items = client.get("/api/inbox").json()
    items = items.get("items", items) if isinstance(items, dict) else items
    assert any("Gọi khách" in i["title"] for i in items)


# ---- page watch --------------------------------------------------------------------------------
def test_watch_modes(client, container, monkeypatch):
    from agentx.services import watch
    pages = {"text": "<html><body><h1>Giá</h1><p>Giá: 1.500.000đ</p><p>Cập nhật 5 phút trước</p></body></html>"}

    async def fake_get(url, timeout=30):
        return 200, "text/html", pages["text"]
    monkeypatch.setattr(watch, "safe_get", fake_get)

    w = client.post("/api/watches", json={"url": "https://shop.example/item", "mode": "change"}).json()
    assert w["last_status"] == "Đã ghi lại lần đầu" and w["name"] == "shop.example"
    pages["text"] = pages["text"].replace("5 phút", "9 phút")  # relative time is noise, not a change
    assert client.post(f"/api/watches/{w['id']}/check").json()["status"] == "Không đổi"
    pages["text"] = pages["text"].replace("1.500.000", "1.200.000")
    r = client.post(f"/api/watches/{w['id']}/check").json()
    assert r["notify"] and "1.200.000" in r["body"]

    b = client.post("/api/watches", json={"url": "https://shop.example/item", "mode": "below", "target": "1.300.000"}).json()
    assert b["last_value"] == 1_200_000 and b["matched"] == 1
    c2 = client.post("/api/watches", json={"url": "https://shop.example/item", "mode": "contains", "target": "còn hàng"}).json()
    assert c2["matched"] == 0
    assert client.post("/api/watches", json={"url": "ftp://x", "mode": "change"}).status_code in (400, 422)
    assert client.post("/api/watches", json={"url": "https://a.example", "mode": "below", "target": "abc"}).status_code == 400


def test_watch_pauses_after_repeated_failures(client, container, monkeypatch):
    import asyncio
    from agentx.services import watch

    async def broken(url, timeout=30):
        raise watch.FetchError("không kết nối được")
    monkeypatch.setattr(watch, "safe_get", broken)
    w = client.post("/api/watches", json={"url": "https://down.example", "mode": "change"}).json()
    for _ in range(watch.MAX_FAILS - 1):
        asyncio.run(container.watches.check(w["id"]))
    got = container.watches.get(w["id"])
    assert got["fails"] == watch.MAX_FAILS and got["enabled"] == 0


def test_fetch_refuses_private_addresses():
    import asyncio
    from agentx.services import watch
    for url in ("http://127.0.0.1/", "http://localhost/", "http://192.168.1.1/", "http://example.com:8787/"):
        try:
            asyncio.run(watch.safe_get(url))
        except watch.FetchError:
            continue
        raise AssertionError(url)


def test_price_parsing():
    from agentx.services.watch import parse_price
    assert parse_price("Giá 1.299.000đ") == 1_299_000
    assert parse_price("1,299,000 VND") == 1_299_000
    assert parse_price("$12.99") == 12.99
    assert parse_price("12 triệu") == 12_000_000


# ---- share links -------------------------------------------------------------------------------
def test_share_chat_snapshot_and_revoke(client, container):
    import time
    s = client.post("/api/chat/sessions", json={}).json()
    sid = s["id"]
    container.chat.add_message(sid, "user", "Xin chào")
    container.chat.add_message(sid, "assistant", "Chào bạn")
    container.chat.add_message(sid, "tool", "secret tool output")
    link = client.post("/api/shares", json={"kind": "chat", "id": sid, "days": 7}).json()
    assert len(link["token"]) >= 24
    assert client.post("/api/shares", json={"kind": "chat", "id": sid, "days": 3}).status_code == 400

    container.chat.add_message(sid, "user", "Tin nhắn sau khi chia sẻ")
    client.post("/api/auth/logout")
    page = client.get(f"/api/public/share/{link['token']}").json()  # no login needed
    texts = [m["text"] for m in page["messages"]]
    assert texts == ["Xin chào", "Chào bạn"]
    assert client.get("/api/public/share/nope").status_code == 404

    client.post("/api/auth/login", json={"username": TEST_USER["username"], "password": TEST_USER["password"]})
    assert client.get("/api/shares").json()[0]["views"] == 1
    container.db.execute("UPDATE shares SET expires_at=? WHERE token=?", (time.time() - 1, link["token"]))
    assert client.get(f"/api/public/share/{link['token']}").status_code == 404
    client.delete(f"/api/shares/{link['token']}")
    assert client.get("/api/shares").json() == []


def test_share_note(client, container):
    brain = container.settings.get("active_brain")
    container.brains.get(brain).write("notes/ke-hoach.md", "# Kế hoạch\nNội dung")
    link = client.post("/api/shares", json={"kind": "note", "id": "notes/ke-hoach.md", "days": 0}).json()
    assert link["expires_at"] is None and link["title"] == "ke-hoach"
    page = client.get(f"/api/public/share/{link['token']}").json()
    assert "Nội dung" in page["text"]
    assert client.post("/api/shares", json={"kind": "note", "id": "../secret.md"}).status_code in (400, 403, 404)


# ---- plan meters -------------------------------------------------------------------------------
def test_codex_plan_snapshot(tmp_path):
    import json
    from agentx.services.plan import parse_claude, read_codex
    day = tmp_path / "sessions" / "2026" / "12" / "03"
    day.mkdir(parents=True)
    ev = {"type": "event_msg", "payload": {"type": "token_count", "rate_limits": {
        "primary": {"used_percent": 42.0, "window_minutes": 300, "resets_at": 1_900_000_000},
        "secondary": {"used_percent": 7.5, "window_minutes": 10080, "resets_at": 1_900_500_000}}}}
    (day / "rollout.jsonl").write_text("{}\n" + json.dumps(ev) + "\n", encoding="utf-8")
    snap = read_codex(tmp_path)
    assert [w["used"] for w in snap["windows"]] == [42.0, 7.5]
    got = parse_claude({"rate_limit_info": {"utilization": 0.3, "resetsAt": 1_900_000_000}})
    assert got["windows"][0]["used"] == 30.0
    assert parse_claude({"nothing": 1}) is None


# ---- brain backup ------------------------------------------------------------------------------
def test_brain_backup_round_trip(client, container, tmp_path, monkeypatch):
    import asyncio
    import subprocess
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "--bare", "--quiet", str(remote)], check=True)
    monkeypatch.setattr(container.backup, "_remote", lambda: str(remote))
    brain = container.settings.get("active_brain")
    vault = container.brains.get(brain)
    vault.write("notes/a.md", "phiên bản 1")

    r = client.post("/api/backup/run").json()["results"][0]
    assert r["pushed"] and r["sha"]
    assert client.post("/api/backup/run").json()["results"][0]["pushed"] is False  # nothing new
    vault.write("notes/a.md", "phiên bản 2")
    client.post("/api/backup/run")
    versions = client.get(f"/api/backup/{brain}/versions").json()
    assert len(versions) == 2

    # another machine (a fresh store) restores the older version, then backs up again without losing history
    from agentx.services.code import remove_tree
    remove_tree(container.config.data_dir / "backups")
    vault.write("notes/a.md", "sửa trên máy mới")
    client.post(f"/api/backup/{brain}/restore", json={"sha": versions[1]["sha"]})
    assert vault.read("notes/a.md") == "phiên bản 1"
    client.post("/api/backup/run")
    after = client.get(f"/api/backup/{brain}/versions").json()
    assert {v["sha"] for v in versions} <= {v["sha"] for v in after}


def test_backup_refuses_public_repo(client, container, monkeypatch):
    from agentx.code import github
    container.settings.set("github", {"token": "t", "login": "me"})

    async def info(self, owner, repo):
        return {"full_name": f"{owner}/{repo}", "private": repo == "secret", "url": "", "can_push": True}
    monkeypatch.setattr(github.GitHub, "repo_info", info)
    r = client.put("/api/backup", json={"repo": "me/open", "auto": True})
    assert r.status_code == 400 and "riêng tư" in r.json()["detail"]
    s = client.put("/api/backup", json={"repo": "me/secret", "auto": True}).json()
    assert s["repo"] == "me/secret" and s["auto"] is True
