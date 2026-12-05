"""Zalo Bot, Zalo OA, WhatsApp, WeChat and the internal API channel."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import time

from agentx.channels.more import WeChatChannel, WhatsAppChannel, wechat_encrypt, wechat_signature
from agentx.channels.zalo import ZaloBotChannel, ZaloOAChannel, oa_signature_ok, site_code, zalo_bot_events
from tests.test_customers import conv_of, make_bot, senders, sign, wait_for


def test_zalo_bot_parses_private_group_and_media():
    ch = ZaloBotChannel()
    names = ["bot.abc", "Bot Shop"]
    dm = {"message_id": "1", "text": "Còn hàng không?", "from": {"id": "U1", "display_name": "Lan"},
          "chat": {"id": "U1", "chat_type": "PRIVATE"}}
    ev = ch.parse("message.text.received", dm, names)
    assert (ev.chat_id, ev.user_id, ev.user_name, ev.text) == ("U1", "U1", "Lan", "Còn hàng không?")
    group = {"message_id": "2", "text": "chào cả nhà", "from": {"id": "U2"}, "chat": {"id": "G1", "chat_type": "GROUP"}}
    assert ch.parse("message.text.received", group, names) is None  # not called by name
    group["text"] = "@Bot Shop giá bao nhiêu?"
    ev = ch.parse("message.text.received", group, names)
    assert ev.chat_id == "G1:U2" and ev.text == "giá bao nhiêu?"
    group["text"] = "Bot ShopVN ơi"  # a longer name is another bot
    assert ch.parse("message.text.received", group, names) is None
    photo = {"message_id": "3", "from": {"id": "U1"}, "chat": {"id": "U1", "chat_type": "PRIVATE"}}
    assert ch.parse("message.image.received", photo, names).text == "[Khách gửi một ảnh]"
    assert ch.parse("message.sticker.received", photo, names) is None
    # getUpdates and webhook shapes
    one = {"ok": True, "result": {"event_name": "message.text.received", "message": dm}}
    many = {"ok": True, "result": [{"event_name": "message.text.received", "message": dm}]}
    assert zalo_bot_events(one) == zalo_bot_events(many) == [("message.text.received", dm)]


def test_zalo_bot_token_shape_is_checked(client):
    bot = make_bot(client)
    r = client.post("/api/inbox/accounts", json={"channel": "zalo_bot", "bot_id": bot["id"], "secrets": {"token": "abc"}})
    assert r.status_code == 400 and "dạng" in r.json()["detail"]


def oa_mac(app_id: str, body: bytes, oa_secret: str) -> str:
    ts = str(json.loads(body)["timestamp"])
    return "mac=" + hashlib.sha256((app_id + body.decode() + ts + oa_secret).encode()).hexdigest()


def test_zalo_oa_rotates_tokens_verifies_signature_and_answers(client, container, monkeypatch):
    sent, refreshed = [], []

    async def fake_refresh(app_id, app_secret, refresh_token):
        refreshed.append(refresh_token)
        n = len(refreshed)
        return {"access_token": f"AT{n}", "refresh_token": f"RT{n}", "expires_at": str(time.time() + 90000)}

    async def fake_http(self, account, method, path, retry=True, **kw):
        await self._access(account)
        if path == "/v2.0/oa/getoa":
            return {"data": {"oa_id": "OA1", "name": "Shop OA"}}
        if path == "/v3.0/oa/user/detail":
            return {"data": {"display_name": "Minh"}}
        sent.append((kw["json"]["recipient"]["user_id"], kw["json"]["message"]["text"]))
        return {"data": {"message_id": f"out{len(sent)}"}}

    monkeypatch.setattr(ZaloOAChannel, "_refresh", staticmethod(fake_refresh))
    monkeypatch.setattr(ZaloOAChannel, "_call", fake_http)
    client.put("/api/inbox/settings", json={"public_url": "https://shop.example.com"})
    bot = make_bot(client)
    r = client.post("/api/inbox/accounts", json={
        "channel": "zalo_oa", "bot_id": bot["id"],
        "secrets": {"app_id": "111", "app_secret": "as", "oa_secret": "os", "refresh_token": "RT0",
                    "site_code": "zalo_verifierAbC123xyz.html"}})
    assert r.status_code == 200, r.text
    acc = r.json()
    assert acc["name"] == "Shop OA" and acc["config"]["site_code"] == "AbC123xyz"
    stored = container.customers.account(acc["id"], secrets=True)
    assert refreshed == ["RT0"] and stored["secrets"]["refresh_token"] == "RT1"  # the spent token is replaced at once
    page = client.get("/zalo_verifierAbC123xyz.html")
    assert page.status_code == 200 and 'content="AbC123xyz"' in page.text
    assert client.get("/zalo_verifierOther999.html").status_code == 404

    path = acc["webhook_url"].removeprefix("https://shop.example.com")
    body = json.dumps({"app_id": "111", "event_name": "user_send_text", "timestamp": "1700000000000",
                       "sender": {"id": "U7"}, "recipient": {"id": "OA1"},
                       "message": {"msg_id": "m1", "text": "Ship về Đà Nẵng bao lâu?"}}).encode()
    assert client.post(path, content=body, headers={"X-ZEvent-Signature": oa_mac("111", body, "wrong")}).status_code == 403
    assert client.post(path, content=body, headers={"X-ZEvent-Signature": oa_mac("111", body, "os")}).status_code == 200
    wait_for(lambda: sent)
    conv = conv_of(client, "U7")
    assert sent[0][0] == "U7" and senders(conv) == ["customer", "ai"] and conv["customer_name"] == "Minh"

    def oa_send(mid, text):
        b = json.dumps({"app_id": "111", "event_name": "oa_send_text", "timestamp": "1700000000001",
                        "sender": {"id": "OA1"}, "recipient": {"id": "U7"}, "message": {"msg_id": mid, "text": text}}).encode()
        client.post(path, content=b, headers={"X-ZEvent-Signature": oa_mac("111", b, "os")})

    oa_send("out1", sent[0][1])  # the bot's own reply coming back: ignored
    oa_send("m9", "Dạ 2 ngày ạ")  # a staff member in the OA app: the bot steps aside
    conv = conv_of(client, "U7")
    assert senders(conv) == ["customer", "ai", "human"] and conv["human_until"] > time.time()


def test_zalo_helpers():
    assert site_code('<meta name="zalo-platform-site-verification" content="Xy_12345" />') == "Xy_12345"
    assert site_code("bad code!") == ""
    body = json.dumps({"app_id": "1", "timestamp": "5"}).encode()
    assert oa_signature_ok(body, oa_mac("1", body, "k"), "1", "k")
    assert not oa_signature_ok(body, oa_mac("1", body, "k"), "1", "")


def test_whatsapp_webhook(client, monkeypatch):
    sent = []

    async def fake_verify(self, secrets, config):
        return {"display": "Shop +84 90"}

    async def fake_send(self, account, chat_id, text, meta):
        sent.append(chat_id)
        return "wamid.out"

    monkeypatch.setattr(WhatsAppChannel, "verify", fake_verify)
    monkeypatch.setattr(WhatsAppChannel, "send", fake_send)
    client.put("/api/inbox/settings", json={"public_url": "https://shop.example.com"})
    bot = make_bot(client)
    acc = client.post("/api/inbox/accounts", json={"channel": "whatsapp", "bot_id": bot["id"],
                                                    "secrets": {"phone_id": "123", "token": "EAAx", "app_secret": "wsec"}}).json()
    path = acc["webhook_url"].removeprefix("https://shop.example.com")
    ok = client.get(path, params={"hub.mode": "subscribe", "hub.verify_token": acc["config"]["verify_token"], "hub.challenge": "7"})
    assert ok.text == "7"
    body = json.dumps({"entry": [{"changes": [{"value": {
        "contacts": [{"wa_id": "8490", "profile": {"name": "Hoa"}}],
        "messages": [{"from": "8490", "id": "wamid.1", "type": "text", "text": {"body": "Giá bao nhiêu?"}}]}}]}]}).encode()
    assert client.post(path, content=body, headers={"X-Hub-Signature-256": sign("bad", body)}).status_code == 403
    assert client.post(path, content=body, headers={"X-Hub-Signature-256": sign("wsec", body)}).status_code == 200
    wait_for(lambda: sent)
    assert conv_of(client, "8490")["customer_name"] == "Hoa"


def test_wechat_plain_and_safe_mode(client, monkeypatch):
    sent = []

    async def fake_verify(self, secrets, config):
        return {"display": "wx123"}

    async def fake_send(self, account, chat_id, text, meta):
        sent.append(chat_id)
        return ""

    monkeypatch.setattr(WeChatChannel, "verify", fake_verify)
    monkeypatch.setattr(WeChatChannel, "send", fake_send)
    client.put("/api/inbox/settings", json={"public_url": "https://shop.example.com"})
    bot = make_bot(client)
    aes = base64.b64encode(os.urandom(32)).decode().rstrip("=")
    acc = client.post("/api/inbox/accounts", json={"channel": "wechat", "bot_id": bot["id"],
                                                    "secrets": {"app_id": "wx123", "app_secret": "s", "aes_key": aes}}).json()
    token = acc["config"]["verify_token"]
    assert token.isalnum() and len(token) <= 32  # WeChat accepts letters and digits only
    path = acc["webhook_url"].removeprefix("https://shop.example.com")
    ts, nonce = str(int(time.time())), "n1"
    q = {"timestamp": ts, "nonce": nonce, "signature": wechat_signature(token, ts, nonce), "echostr": "hello"}
    assert client.get(path, params=q).text == "hello"
    assert client.get(path, params={**q, "signature": "bad"}).status_code == 403
    assert client.get(path, params={**q, "timestamp": "1"}).status_code == 403  # replayed

    inner = ("<xml><ToUserName>gh_1</ToUserName><FromUserName>oUser1</FromUserName><CreateTime>1</CreateTime>"
             "<MsgType>text</MsgType><Content>你好, còn hàng không</Content><MsgId>99</MsgId></xml>")
    plain_q = {"timestamp": ts, "nonce": nonce, "signature": wechat_signature(token, ts, nonce)}
    assert client.post(path, params=plain_q, content=inner).status_code == 403  # an account with a key wants Safe mode
    enc = wechat_encrypt(aes, "wx123", inner)
    outer = f"<xml><ToUserName>gh_1</ToUserName><Encrypt>{enc}</Encrypt></xml>"
    safe_q = {"timestamp": ts, "nonce": nonce, "msg_signature": wechat_signature(token, ts, nonce, enc)}
    r = client.post(path, params=safe_q, content=outer)
    assert r.status_code == 200 and r.text == "success"
    wait_for(lambda: sent)
    assert sent == ["oUser1"]
    assert client.post(path, params=safe_q, content="<!DOCTYPE x><xml></xml>").status_code == 403


def test_api_channel_answers_in_the_same_call(client):
    bot = make_bot(client)
    acc = client.post("/api/inbox/accounts", json={"channel": "api", "bot_id": bot["id"]}).json()
    assert acc["webhook_url"].startswith("http://127.0.0.1:")
    path = "/api/public/ch/" + acc["webhook_url"].rsplit("/", 1)[-1]
    r = client.post(path, json={"user_id": "nv-01", "text": "Quy trình nghỉ phép thế nào?", "user_name": "An"})
    assert r.status_code == 200 and r.json()["reply"]
    assert client.post(path, json={"text": "thiếu user"}).status_code == 400
    assert client.get(path).status_code == 405
    conv = conv_of(client, "nv-01")
    assert senders(conv) == ["customer", "ai"]


# ---- personal Zalo (a fake bridge stands in for Node and zca-js) -----------------------------------
import asyncio  # noqa: E402
import sys  # noqa: E402

from agentx.channels import zalo_personal  # noqa: E402
from agentx.channels.zalo_personal import GROUPS, PRIVATE_ONLY, ZaloPersonalChannel  # noqa: E402

FAKE_LOGIN = r'''
import json, sys
print(json.dumps({"event": "qr", "image": "iVBORw0KGgo="}), flush=True)
print(json.dumps({"event": "scanned", "name": "Shop Hoa"}), flush=True)
print(json.dumps({"event": "ok", "uid": "999", "name": "Shop Hoa",
                  "session": {"cookie": [{"key": "zpw"}], "imei": "im-1", "userAgent": "UA"}}), flush=True)
'''
FAKE_LISTEN = r'''
import json, sys
session = json.loads(sys.stdin.readline())
assert session["imei"] == "im-1"
out = lambda o: print(json.dumps(o, ensure_ascii=False), flush=True)
out({"event": "ready", "uid": "999", "name": "Shop Hoa"})
out({"event": "connected"})
out({"event": "message", "group": False, "thread": "U5", "self": False, "from": "U5", "name": "Khách A",
     "msgId": "100", "text": "Còn áo đỏ không?", "attachment": False, "mentions": []})
for line in sys.stdin:
    cmd = json.loads(line)
    out({"event": "sent", "id": cmd["id"], "msgId": "200"})
    out({"event": "message", "group": False, "thread": cmd["thread"], "self": True, "from": "999", "name": "",
         "msgId": "200", "text": cmd["text"], "attachment": False, "mentions": []})
    out({"event": "message", "group": False, "thread": cmd["thread"], "self": True, "from": "999", "name": "",
         "msgId": "201", "text": "Mình là chủ shop đây", "attachment": False, "mentions": []})
'''


def fake_spawn(script):
    async def spawn(mode):
        return await asyncio.create_subprocess_exec(sys.executable, "-c", script, stdin=asyncio.subprocess.PIPE,
                                                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
                                                    env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    return spawn


def test_zalo_personal_parse_rules():
    ch = ZaloPersonalChannel()
    acc = {"id": 1, "config": {"reply_scope": PRIVATE_ONLY}}
    base = {"group": False, "thread": "U1", "self": False, "from": "U1", "name": "Lan", "msgId": "1",
            "text": "hi", "attachment": False, "mentions": []}
    assert ch.parse(base, acc, "999").chat_id == "U1"
    assert ch.parse({**base, "text": "", "attachment": True, "msgType": "chat.sticker"}, acc, "999") is None
    assert ch.parse({**base, "text": "", "attachment": True, "msgType": "share.file"}, acc, "999").text.startswith("[Khách")
    owner = ch.parse({**base, "self": True, "msgId": "2", "text": "để mình xem"}, acc, "999")
    assert owner.staff and owner.chat_id == "U1"
    group = {**base, "group": True, "thread": "G1", "mentions": ["999"]}
    assert ch.parse(group, acc, "999") is None  # groups are off by default
    acc["config"]["reply_scope"] = GROUPS
    assert ch.parse(group, acc, "999").chat_id == "gG1:U1"
    assert ch.parse({**group, "mentions": []}, acc, "999") is None  # not tagged


def test_zalo_personal_qr_login_creates_the_channel(client, container, monkeypatch):
    monkeypatch.setattr(zalo_personal, "spawn", fake_spawn(FAKE_LOGIN))
    monkeypatch.setattr(zalo_personal, "installed", lambda: True)
    bot = make_bot(client)
    sid = client.post("/api/inbox/zalo-personal/login", json={"bot_id": bot["id"]}).json()["sid"]
    st = wait_for(lambda: (s := client.get(f"/api/inbox/zalo-personal/login/{sid}").json())["state"] == "ok" and s)
    acc = container.customers.account(st["account"], secrets=True)
    assert acc["channel"] == "zalo_personal" and acc["name"] == "Shop Hoa" and acc["config"]["uid"] == "999"
    assert json.loads(acc["secrets"]["session"])["imei"] == "im-1"
    listed = client.get("/api/inbox/accounts").json()
    assert "im-1" not in json.dumps(listed)  # the session never leaves the server
    # logging the same Zalo account in again refreshes it instead of adding a second channel
    sid = client.post("/api/inbox/zalo-personal/login", json={}).json()["sid"]
    wait_for(lambda: client.get(f"/api/inbox/zalo-personal/login/{sid}").json()["state"] == "ok")
    assert sum(a["channel"] == "zalo_personal" for a in client.get("/api/inbox/accounts").json()) == 1


def test_zalo_personal_listen_send_and_owner_echo(monkeypatch):
    monkeypatch.setattr(zalo_personal, "spawn", fake_spawn(FAKE_LISTEN))
    ch = ZaloPersonalChannel()
    acc = {"id": 7, "config": {"uid": "999", "reply_scope": PRIVATE_ONLY},
           "secrets": {"session": json.dumps({"cookie": [1], "imei": "im-1", "userAgent": "UA"})}}
    got, status = [], []

    async def run():
        async def emit(ev):
            got.append(ev)
        task = asyncio.create_task(ch.listen(acc, emit, status.append))
        for _ in range(100):
            if got:
                break
            await asyncio.sleep(0.05)
        mid = await ch.send(acc, "U5", "Dạ còn ạ", {})
        for _ in range(100):
            if len(got) >= 2:
                break
            await asyncio.sleep(0.05)
        task.cancel()
        return mid

    mid = asyncio.run(run())
    assert status[0] == "connected" and mid == "200"
    assert [(e.text, e.staff) for e in got] == [("Còn áo đỏ không?", False), ("Mình là chủ shop đây", True)]
