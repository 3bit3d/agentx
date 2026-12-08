"""Personal Zalo extras: find someone by phone, message a new number, accept friend requests, hear voice messages."""
import asyncio

import httpx

from agentx.channels import CHANNELS
from agentx.channels.base import Inbound
from agentx.channels.zalo_personal import FRIEND_AUTO, PRIVATE_ONLY, ZaloPersonalChannel
from agentx.voice import ears as E
from tests.test_channel_tools import _call


class FakeZalo:
    def __init__(self):
        self.cmds = []

    async def call(self, account, cmd, what):
        self.cmds.append(cmd)
        if cmd["cmd"] == "find":
            return {"user": {"uid": "U77", "name": "Chị Hoa"}} if cmd["phone"] == "0912345678" else {"user": {}}
        return {"msgId": "m1"}


def test_find_and_message_by_phone(container, monkeypatch):
    zalo = FakeZalo()
    monkeypatch.setattr(CHANNELS["zalo_personal"], "_call", zalo.call)
    assert not _call(container, "zalo_find_phone", {"phone": "0912345678"})[0]  # no Zalo account yet
    acc = container.customers.create_account("zalo_personal", "Zalo shop", None, {}, {})

    ok, out = _call(container, "zalo_find_phone", {"phone": "+84 912 345 678"})
    assert ok and "Chị Hoa" in out and "chưa từng nhắn" in out and zalo.cmds[-1] == {"cmd": "find", "phone": "0912345678"}
    ok, out = _call(container, "zalo_find_phone", {"phone": "0900000000"})
    assert not ok and "Không tìm thấy" in out
    assert not _call(container, "zalo_find_phone", {"phone": "12"})[0]

    ok, out = _call(container, "zalo_message_phone", {"phone": "0912345678", "text": "Chào chị, đơn đã giao"})
    assert ok and "Đã nhắn Zalo cho Chị Hoa" in out
    assert zalo.cmds[-1] == {"cmd": "send", "thread": "U77", "group": False, "text": "Chào chị, đơn đã giao"}
    conv = container.customers.conversation_for(acc["id"], "U77")
    assert conv and container.customers.messages(conv["id"])[-1]["text"] == "Chào chị, đơn đã giao"
    ok, out = _call(container, "zalo_find_phone", {"phone": "0912345678"})
    assert f"đã có cuộc trò chuyện [{conv['id']}]" in out


def test_voice_messages_and_friend_requests(container, monkeypatch):
    ch = ZaloPersonalChannel()
    acc = {"id": 1, "config": {"reply_scope": PRIVATE_ONLY}}
    base = {"group": False, "thread": "U1", "self": False, "from": "U1", "name": "Lan", "msgId": "1",
            "text": "", "attachment": True, "mentions": [], "msgType": "chat.voice", "voice": "https://voice.zdn.vn/a.m4a"}
    ev = ch.parse(base, acc, "999")
    assert ev.audio_url == "https://voice.zdn.vn/a.m4a" and ev.text == "[Tin nhắn thoại]"
    assert ch.parse({**base, "voice": "file:///etc/passwd"}, acc, "999").audio_url == ""

    async def fake_get(self, url, **kw):
        return httpx.Response(200, content=b"AUDIO", request=httpx.Request("GET", url))

    heard = []

    async def fake_transcribe(audio, filename="audio.webm", draft=""):
        heard.append((audio, filename))
        return E.Heard("cho chị hỏi giá áo", "test", "vi")

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)
    monkeypatch.setattr(container.voice, "transcribe", fake_transcribe)
    account = container.customers.create_account("zalo_personal", "Zalo shop", None, {}, {})
    asyncio.run(container.customer_bots.receive(account, Inbound("U1", "U1", "[Tin nhắn thoại]", "Lan", "v1",
                                                                 audio_url="https://voice.zdn.vn/a.m4a")))
    conv = container.customers.conversation_for(account["id"], "U1")
    assert container.customers.messages(conv["id"])[-1]["text"] == "🎤 cho chị hỏi giá áo"
    assert heard == [(b"AUDIO", "a.m4a")]

    # friend requests: accepted on their own only when the owner chose that
    accepted = []

    async def fake_accept(account, uid):
        accepted.append(uid)

    monkeypatch.setattr(ch, "accept_friend", fake_accept)
    monkeypatch.setattr("agentx.channels.zalo_personal.asyncio.sleep", _no_sleep)
    asyncio.run(ch._accept_quietly({"id": 1, "config": {"auto_friend": FRIEND_AUTO}}, "U9"))
    assert accepted == ["U9"]


async def _no_sleep(_):
    return None
