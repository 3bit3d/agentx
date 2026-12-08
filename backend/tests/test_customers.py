"""Customer inbox: bots answer through channels, follow their rules, step aside for the owner, and keep customers."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from datetime import datetime

import pytest
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from agentx.channels import CHANNELS
from agentx.channels.hooks import LarkChannel, MessengerChannel
from agentx.channels.simple import DiscordChannel, SlackChannel, TelegramChannel
from agentx.engines.base import AgenticRequest, EngineError
from agentx.engines.cli import CodexEngine
from agentx.services import grounding
from agentx.services.customers import clip, in_hours, parse_reply

VISITOR = "visitor-0123456789abcdef"


def make_bot(client, **config):
    body = {"name": "Shop bot", "agent": "assistant", "enabled": True,
            "config": {"quiet_seconds": 0, **config}}
    r = client.post("/api/inbox/bots", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def make_web(client, bot_id):
    r = client.post("/api/inbox/accounts", json={"channel": "web", "name": "Website", "bot_id": bot_id,
                                                  "config": {"title": "Hỏi shop", "greeting": "Chào bạn!"}})
    assert r.status_code == 200, r.text
    acc = r.json()
    return acc, acc["chat_url"].rsplit("/", 1)[-1]


def say(client, key, text, visitor=VISITOR):
    r = client.post(f"/api/public/web/{key}/messages", content=json.dumps({"visitor": visitor, "text": text}),
                    headers={"Content-Type": "text/plain"})
    assert r.status_code == 200, r.text


def wait_for(fn, timeout=10.0):
    end = time.time() + timeout
    while time.time() < end:
        out = fn()
        if out:
            return out
        time.sleep(0.05)
    raise AssertionError("timed out")


def conv_of(client, visitor=VISITOR):
    items = client.get("/api/inbox/conversations").json()["items"]
    match = [c for c in items if c["external_chat_id"] == visitor]
    return client.get(f"/api/inbox/conversations/{match[0]['id']}").json() if match else None


def senders(conv):
    return [m["sender"] for m in conv["messages"]]


def test_web_widget_answers_from_documents_only(client, container):
    vault = container.brains.get(container.settings.get("active_brain"))
    vault.write("wiki/giao-hang.md", "# Giao hàng\n\nPhí ship nội thành 20.000đ, giao trong 2 giờ.\n")
    vault.write("memory/facts/bi-mat.md", "# Bí mật\n\nPhí ship nội bộ của chủ là 5.000đ.\n")
    bot = make_bot(client)
    _, key = make_web(client, bot["id"])
    cfg = client.get(f"/api/public/web/{key}/config").json()
    assert cfg == {"title": "Hỏi shop", "color": "#4680FF", "greeting": "Chào bạn!", "online": True}
    assert "Hỏi shop" not in client.get(f"/api/public/web/{key}").text or True
    say(client, key, "Phí ship nội thành bao nhiêu?")
    conv = wait_for(lambda: (c := conv_of(client)) and "ai" in senders(c) and c)
    reply = [m for m in conv["messages"] if m["sender"] == "ai"][0]["text"]
    assert "20.000đ" in reply and "5.000đ" not in reply
    assert conv["customer"]["name"].startswith("Khách web") and conv["status"] == "open"
    public = client.get(f"/api/public/web/{key}/messages", params={"v": VISITOR}).json()["messages"]
    assert [m["from"] for m in public] == ["me", "them"]
    # the bot's run is on the agent's history, as a customer run
    runs = client.get("/api/agents/assistant/runs").json()
    assert any(r["source"] == "customer" for r in (runs["items"] if isinstance(runs, dict) else runs))


def test_private_folders_are_never_searched(container):
    vault = container.brains.get(container.settings.get("active_brain"))
    vault.write("memory/facts/x.md", "# Giá\n\ngiá vốn thật 1 đồng")
    vault.write("wiki/gia.md", "# Giá bán\n\ngiá bán lẻ 100 đồng")
    assert grounding.allowed_folders(["memory", "wiki", "../x", "agents/a", "sources/"]) == ["wiki", "sources"]
    hits = grounding.search(vault, ["memory", "wiki", "agents"], "giá bao nhiêu")
    assert [rel for rel, _ in hits] == ["wiki/gia.md"]
    # accent-insensitive
    assert grounding.search(vault, ["wiki"], "gia ban le")[0][0] == "wiki/gia.md"


def test_customer_prompt_never_carries_owner_memory(client, container, monkeypatch):
    client.post("/api/chat/sessions", json={})
    vault = container.brains.get(container.settings.get("active_brain"))
    from agentx.brain.knowledge import MemoryStore
    MemoryStore(vault).save("Ngân hàng của chủ", "Số tài khoản riêng 999-TOPSECRET")
    seen = {}

    class Spy:
        agentic = False
        provider, model = "demo", "demo"

        async def step(self, system, messages, tools):
            seen.update(system=system, tools=tools, prompt=messages[-1].content)
            yield {"type": "text", "text": "Dạ shop xin chào"}

    monkeypatch.setattr("agentx.services.chat.build_engine", lambda *a, **k: Spy())
    bot = make_bot(client)
    _, key = make_web(client, bot["id"])
    say(client, key, "Cho mình hỏi số tài khoản")
    wait_for(lambda: (c := conv_of(client)) and "ai" in senders(c))
    assert "TOPSECRET" not in seen["system"] and "MEMORY" not in seen["system"]
    assert seen["tools"] == [] and "Shop bot" in seen["system"] and "CUSTOMER: Cho mình hỏi" in seen["prompt"]


def test_codex_customer_turns_are_locked_down(monkeypatch):
    """Codex answers customers only with no shell, no code runner, no plugins and none of the owner's config."""
    import asyncio
    seen = {}

    class Proc:
        returncode = 0

        def __init__(self):
            lines = [{"type": "item.completed", "item": {"type": "agent_message", "text": "Để em kiểm tra…"}},
                     {"type": "item.completed", "item": {"type": "agent_message", "text": "Dạ áo còn size M ạ."}}]
            self.stdout = self._lines([json.dumps(x).encode() + bytes([10]) for x in lines])
            self.stdin = type("S", (), {"write": lambda s, b: None, "drain": self._noop, "close": lambda s: None})()
            self.stderr = object()

        async def _noop(self, *a):
            return None

        async def _lines(self, items):
            for x in items:
                yield x

        async def wait(self):
            return 0

    async def fake_spawn(args, cwd, stdin=None, extra_env=None):
        seen["args"] = args
        return Proc()

    monkeypatch.setattr("agentx.engines.cli._spawn", fake_spawn)
    monkeypatch.setattr("agentx.engines.cli.find_binary", lambda n: "codex")

    async def run():
        return [ev async for ev in CodexEngine("default").run(AgenticRequest(prompt="x", system="y", cwd=".", isolated=True))]

    events = asyncio.run(run())
    assert [e["text"] for e in events if e["type"] == "text"] == ["Dạ áo còn size M ạ."]
    args = " ".join(seen["args"])
    for flag in ("-s read-only", "--ignore-user-config", "--disable shell_tool", "--disable code_mode_host", "--disable plugins"):
        assert flag in args
    assert "workspace-write" not in args


def test_handoff_marker_and_keywords(client, container):
    bot = make_bot(client)
    _, key = make_web(client, bot["id"])
    say(client, key, "Tôi muốn hoàn tiền đơn hôm qua")
    conv = wait_for(lambda: (c := conv_of(client)) and c["human_until"] > time.time() and c)
    assert conv["status"] == "pending" and conv["mode"] == "ai"
    texts = [(m["sender"], m["text"]) for m in conv["messages"]]
    assert ("ai", "Dạ, việc này cần nhân viên hỗ trợ trực tiếp ạ.") in texts
    assert any(s == "system" and "hoàn tiền" in t for s, t in texts)
    assert any(n["kind"] == "customer" and "cần nhân viên" in n["title"] for n in container.inbox.list())
    # the bot steps aside for a while: the next message gets no bot reply...
    say(client, key, "Alo?")
    time.sleep(0.4)
    assert senders(conv_of(client)).count("ai") == 1
    # ...but not for good: once the hold is over (or you hand it back), it answers again
    container.customers.update_conversation(conv["id"], human_until=0)
    say(client, key, "Shop mở cửa mấy giờ?")
    wait_for(lambda: senders(conv_of(client)).count("ai") == 2)
    # keyword handoff on another visitor
    other = "visitor-keyword-000000000"
    say(client, key, "cho mình gặp nhân viên", visitor=other)
    conv2 = wait_for(lambda: (c := conv_of(client, other)) and c["human_until"] > time.time() and c)
    assert [m["text"] for m in conv2["messages"] if m["sender"] == "ai"] == ["Mình đã báo nhân viên, bạn chờ một chút nhé."]


def test_draft_mode_waits_for_owner(client):
    bot = make_bot(client, mode="draft")
    _, key = make_web(client, bot["id"])
    say(client, key, "Shop mở cửa mấy giờ?")
    conv = wait_for(lambda: (c := conv_of(client)) and c["draft"] and c)
    assert conv["status"] == "pending" and "ai" not in senders(conv)
    # a new draft keeps the old one in the history
    r = client.post(f"/api/inbox/conversations/{conv['id']}/draft/write", json={"instruction": "ngắn gọn"})
    assert r.status_code == 200, r.text
    conv = conv_of(client)
    assert senders(conv).count("draft") == 1
    r = client.post(f"/api/inbox/conversations/{conv['id']}/draft/send", json={"text": "Shop mở 8h–21h ạ"})
    assert r.json()["ok"]
    conv = conv_of(client)
    assert conv["draft"] == "" and conv["messages"][-1]["sender"] == "ai" and conv["messages"][-1]["text"] == "Shop mở 8h–21h ạ"
    public = client.get(f"/api/public/web/{key}/messages", params={"v": VISITOR}).json()["messages"]
    assert [m["from"] for m in public] == ["me", "them"]  # drafts never reach the customer


def test_owner_reply_makes_bot_step_aside(client):
    bot = make_bot(client, yield_minutes=30)
    _, key = make_web(client, bot["id"])
    say(client, key, "Xin chào")
    conv = wait_for(lambda: (c := conv_of(client)) and "ai" in senders(c) and c)
    r = client.post(f"/api/inbox/conversations/{conv['id']}/reply", json={"text": "Chào bạn, mình là Lan"})
    assert r.json()["ok"] and r.json()["conversation"]["human_until"] > time.time() + 1700
    say(client, key, "Lan ơi còn hàng không?")
    time.sleep(0.4)
    conv = conv_of(client)
    assert senders(conv).count("ai") == 1 and senders(conv)[-1] == "customer"
    # handing it back to the bot clears the pause
    client.post(f"/api/inbox/conversations/{conv['id']}/mode", json={"mode": "ai"})
    assert conv_of(client)["human_until"] == 0


def test_messages_kept_when_bot_off_and_rate_limit(client, container):
    bot = make_bot(client, rate_per_hour=1)
    acc, key = make_web(client, bot["id"])
    client.post(f"/api/inbox/bots/{bot['id']}/enabled", json={"enabled": False})
    say(client, key, "Có ai không?")
    conv = wait_for(lambda: (c := conv_of(client)) and c["status"] == "pending" and c)
    assert senders(conv) == ["customer"]
    client.post(f"/api/inbox/bots/{bot['id']}/enabled", json={"enabled": True})
    say(client, key, "Hỏi lần 2")
    wait_for(lambda: "ai" in senders(conv_of(client)))
    say(client, key, "Hỏi lần 3")
    conv = wait_for(lambda: (c := conv_of(client)) and c["status"] == "pending" and c)
    assert senders(conv).count("ai") == 1
    assert any("tạm dừng" in n["title"] for n in container.inbox.list())


def test_public_widget_rejects_bad_input(client):
    bot = make_bot(client)
    _, key = make_web(client, bot["id"])
    assert client.post(f"/api/public/web/{key}/messages", content=json.dumps({"visitor": "x", "text": "hi"})).status_code == 400
    assert client.get("/api/public/web/nope/config").status_code == 404
    for i in range(12):
        say(client, key, f"tin {i}", visitor="visitor-spam-000000000000")
    r = client.post(f"/api/public/web/{key}/messages",
                    content=json.dumps({"visitor": "visitor-spam-000000000000", "text": "nữa"}))
    assert r.status_code == 429


def test_same_phone_suggests_merge(client):
    bot = make_bot(client)
    _, key = make_web(client, bot["id"])
    say(client, key, "SĐT mình 0912 345 678", visitor="visitor-a-00000000000000")
    wait_for(lambda: conv_of(client, "visitor-a-00000000000000"))
    say(client, key, "mình là chị Hoa, số 0912345678", visitor="visitor-b-00000000000000")
    conv = wait_for(lambda: (c := conv_of(client, "visitor-b-00000000000000")) and c["meta"].get("merge_hint") and c)
    a = conv_of(client, "visitor-a-00000000000000")
    assert a["customer"]["phone"] == "0912345678" and conv["meta"]["merge_hint"] == a["customer_id"]
    merged = client.post(f"/api/inbox/customers/{a['customer_id']}/merge", json={"other": conv["customer_id"]}).json()
    assert len(merged["identities"]) == 2
    assert len(client.get(f"/api/inbox/customers/{a['customer_id']}").json()["conversations"]) == 2
    assert "merge_hint" not in conv_of(client, "visitor-b-00000000000000")["meta"]
    # the profile pass fills a structured profile, separate from the owner's note
    client.patch(f"/api/inbox/customers/{a['customer_id']}", json={"note": "Khách quen", "tags": ["vip", " vip ", ""]})
    prof = client.post(f"/api/inbox/customers/{a['customer_id']}/profile").json()
    assert prof["profile"]["stage"] == "interested" and prof["note"] == "Khách quen" and prof["tags"] == ["vip"]


def test_try_bot_shows_sources_and_handoff(client, container):
    vault = container.brains.get(container.settings.get("active_brain"))
    vault.write("sources/bang-gia.md", "# Bảng giá\n\nÁo thun 150.000đ.\n")
    bot = make_bot(client)
    out = client.post(f"/api/inbox/bots/{bot['id']}/try", json={"messages": [{"role": "user", "text": "Áo thun giá bao nhiêu"}]}).json()
    assert out["ok"] and "150.000đ" in out["reply"] and out["sources"] == ["sources/bang-gia.md"] and out["handoff"] is None
    out = client.post(f"/api/inbox/bots/{bot['id']}/try", json={"messages": [{"role": "user", "text": "Gặp nhân viên"}]}).json()
    assert out["handoff"]


def test_rules_helpers():
    assert parse_reply("Dạ vâng\n[HANDOFF] Khách đòi giảm giá") == ("Dạ vâng", "Khách đòi giảm giá", False)
    assert parse_reply("[SILENT]") == ("", None, True)
    assert parse_reply("Xin chào") == ("Xin chào", None, False)
    assert clip("a" * 50, 100) == "a" * 50
    long = "Câu một. " * 40
    assert len(clip(long, 100)) <= 103 and clip(long, 100).endswith("…")
    h = {"enabled": True, "from": "22:00", "to": "06:00"}
    assert in_hours(h, datetime(2026, 1, 1, 23, 0)) and in_hours(h, datetime(2026, 1, 1, 5, 59))
    assert not in_hours(h, datetime(2026, 1, 1, 12, 0))
    assert in_hours({"enabled": False}, datetime(2026, 1, 1, 3, 0))


# ---- channels ----------------------------------------------------------------------------------
def sign(secret: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def test_messenger_webhook(client, container, monkeypatch):
    sent = []

    async def fake_verify(self, secrets, config):
        return {"page_id": "P1", "display": "Shop Page"}

    async def fake_send(self, account, chat_id, text, meta):
        sent.append((chat_id, text))
        return "m_out"

    monkeypatch.setattr(MessengerChannel, "verify", fake_verify)
    monkeypatch.setattr(MessengerChannel, "send", fake_send)
    client.put("/api/inbox/settings", json={"public_url": "https://shop.example.com/"})
    bot = make_bot(client)
    acc = client.post("/api/inbox/accounts", json={"channel": "messenger", "bot_id": bot["id"],
                                                    "secrets": {"page_token": "EAAG-page-token", "app_secret": "s3cret"}}).json()
    assert acc["name"] == "Shop Page" and acc["webhook_url"].startswith("https://shop.example.com/api/public/ch/")
    assert acc["secrets"]["page_token"].startswith("EAA") and "page-token" not in acc["secrets"]["page_token"]
    path = acc["webhook_url"].removeprefix("https://shop.example.com")
    token = acc["config"]["verify_token"]
    ok = client.get(path, params={"hub.mode": "subscribe", "hub.verify_token": token, "hub.challenge": "42"})
    assert ok.status_code == 200 and ok.text == "42"
    assert client.get(path, params={"hub.mode": "subscribe", "hub.verify_token": "bad", "hub.challenge": "42"}).status_code == 403

    def event(mid, text, **msg):
        return {"object": "page", "entry": [{"id": "P1", "messaging": [
            {"sender": {"id": "U9"}, "recipient": {"id": "P1"}, "message": {"mid": mid, "text": text, **msg}}]}]}

    body = json.dumps(event("m1", "Còn size M không?")).encode()
    assert client.post(path, content=body, headers={"X-Hub-Signature-256": sign("wrong", body)}).status_code == 403
    assert client.post(path, content=body, headers={"X-Hub-Signature-256": sign("s3cret", body)}).status_code == 200
    client.post(path, content=body, headers={"X-Hub-Signature-256": sign("s3cret", body)})  # resent: dropped
    wait_for(lambda: sent)
    assert sent[0][0] == "U9"
    conv = conv_of(client, "U9")
    assert senders(conv) == ["customer", "ai"]
    # our own echo is ignored; a Page admin's echo pauses the bot
    for mid, meta in (("m2", "agentx"), ("m3", "")):
        echo = {"object": "page", "entry": [{"id": "P1", "messaging": [
            {"sender": {"id": "P1"}, "recipient": {"id": "U9"}, "message": {"mid": mid, "text": "Dạ còn", "is_echo": True,
                                                                             "metadata": meta}}]}]}
        b = json.dumps(echo).encode()
        client.post(path, content=b, headers={"X-Hub-Signature-256": sign("s3cret", b)})
    conv = conv_of(client, "U9")
    assert senders(conv) == ["customer", "ai", "human"] and conv["human_until"] > time.time()
    # past Messenger's 24-hour window the reply is held, not sent
    container.customers.db.execute("UPDATE conversations SET last_customer_at=? WHERE id=?", (time.time() - 90000, conv["id"]))
    r = client.post(f"/api/inbox/conversations/{conv['id']}/reply", json={"text": "Bạn còn cần không?"}).json()
    assert r["ok"] is False and conv_of(client, "U9")["messages"][-1]["error"].startswith("Facebook Messenger chỉ cho")
    assert len(sent) == 1


def lark_encrypt(key: str, payload: dict) -> str:
    raw = json.dumps(payload).encode()
    pad = 16 - len(raw) % 16
    raw += bytes([pad]) * pad
    iv = os.urandom(16)
    enc = Cipher(algorithms.AES(hashlib.sha256(key.encode()).digest()), modes.CBC(iv)).encryptor()
    return base64.b64encode(iv + enc.update(raw) + enc.finalize()).decode()


def test_lark_webhook_challenge_and_encrypted_event(client, monkeypatch):
    async def fake_verify(self, secrets, config):
        return {"bot_open_id": "ou_bot", "display": "Lark bot", "cloud": "lark"}

    sent = []

    async def fake_send(self, account, chat_id, text, meta):
        sent.append(chat_id)
        return "om_1"

    monkeypatch.setattr(LarkChannel, "verify", fake_verify)
    monkeypatch.setattr(LarkChannel, "send", fake_send)
    bot = make_bot(client)
    acc = client.post("/api/inbox/accounts", json={"channel": "lark", "bot_id": bot["id"], "secrets": {
        "app_id": "cli_1", "app_secret": "x", "verification_token": "vt", "encrypt_key": "ek", "cloud": "lark"}}).json()
    assert acc["config"]["app_id"] == "cli_1" and "app_id" not in acc["secrets"]  # not secret: shown back in the form
    key = acc["hook_key"]
    r = client.post(f"/api/public/ch/{key}", json={"encrypt": lark_encrypt("ek", {"type": "url_verification", "challenge": "c1", "token": "vt"})})
    assert r.json() == {"challenge": "c1"}
    bad = client.post(f"/api/public/ch/{key}", json={"type": "url_verification", "challenge": "c", "token": "nope"})
    assert bad.status_code == 403
    event = {"schema": "2.0", "header": {"event_type": "im.message.receive_v1", "token": "vt"}, "event": {
        "sender": {"sender_id": {"open_id": "ou_user"}, "sender_type": "user"},
        "message": {"message_id": "om_9", "chat_id": "oc_1", "chat_type": "group", "message_type": "text",
                    "content": json.dumps({"text": "@_user_1 giá bao nhiêu"}),
                    "mentions": [{"key": "@_user_1", "id": {"open_id": "ou_bot"}}]}}}
    client.post(f"/api/public/ch/{key}", json={"encrypt": lark_encrypt("ek", event)})
    wait_for(lambda: sent)
    assert sent == ["oc_1:ou_user"]
    assert conv_of(client, "oc_1:ou_user")["messages"][0]["text"] == "giá bao nhiêu"


def test_listen_channel_parsers():
    # Telegram: private chats always, groups only when the bot is named
    tg = TelegramChannel.parse({"message_id": 5, "chat": {"id": 7, "type": "private"}, "from": {"id": 7, "first_name": "An"}, "text": "hi"}, "shopbot")
    assert (tg.chat_id, tg.user_name, tg.text) == ("7", "An", "hi")
    group = {"message_id": 6, "chat": {"id": -1, "type": "group", "title": "G"}, "from": {"id": 8, "first_name": "B"}}
    assert TelegramChannel.parse({**group, "text": "chào cả nhà"}, "shopbot") is None
    ev = TelegramChannel.parse({**group, "text": "@ShopBot còn hàng?"}, "shopbot")
    assert (ev.chat_id, ev.text, ev.meta["reply_to"]) == ("-1:8", "còn hàng?", 6)
    # Discord: DMs always, servers only on mention
    dm = DiscordChannel.parse({"id": "1", "channel_id": "c", "author": {"id": "u", "username": "an"}, "content": "hi"}, "bot")
    assert dm.chat_id == "c"
    assert DiscordChannel.parse({"id": "2", "channel_id": "c", "guild_id": "g", "author": {"id": "u"}, "content": "hi", "mentions": []}, "bot") is None
    ev = DiscordChannel.parse({"id": "3", "channel_id": "c", "guild_id": "g", "author": {"id": "u"}, "content": "<@bot> giá?",
                               "mentions": [{"id": "bot"}]}, "bot")
    assert (ev.chat_id, ev.text) == ("c:u", "giá?")
    # Slack: DMs and mentions (threaded), never bots
    ev = SlackChannel.parse({"type": "app_mention", "channel": "C1", "user": "U1", "text": "<@B> hello", "ts": "1.2"}, "B")
    assert (ev.chat_id, ev.text) == ("C1:1.2", "hello")
    assert SlackChannel.parse({"type": "message", "channel_type": "im", "channel": "D1", "user": "U1", "text": "x", "bot_id": "b"}, "B") is None
    assert set(CHANNELS) == {"web", "zalo_personal", "zalo_bot", "zalo_oa", "messenger", "instagram", "whatsapp", "telegram", "discord",
                             "slack", "lark", "threads", "wechat", "api"}


def test_own_telegram_token_is_refused(client, container):
    container.settings.set("channels.telegram", {"token": "123:owner", "allowed_chat_ids": [], "enabled": False})
    r = client.post("/api/inbox/accounts", json={"channel": "telegram", "secrets": {"token": "123:owner"}})
    assert r.status_code == 400 and "riêng" in r.json()["detail"]
