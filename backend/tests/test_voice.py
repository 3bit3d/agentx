"""Voice: speakable text, the choice and fallback of ears and voices, the speech cache, voice turns, Telegram voice."""
from __future__ import annotations

import asyncio

import pytest

from agentx.services import voice as V
from agentx.voice import ears as E
from agentx.voice import speakers as S
from agentx.voice.text import drop_phantoms, is_vietnamese, speakable, split_for_speech
from tests.conftest import read_sse

MP3 = b"ID3fake-mp3"


@pytest.fixture
def no_local(monkeypatch):
    monkeypatch.setattr(E, "local_installed", lambda: False)


class FakeEar:
    def __init__(self, id, text="", fail=False):
        self.id, self.name, self.text, self.fail, self.calls = id, id.title(), text, fail, []

    async def transcribe(self, audio, filename, language, hint):
        self.calls.append((filename, language, hint))
        if self.fail:
            raise E.EarError("down")
        return E.Heard(self.text, self.id, language or "")


def test_speakable_strips_markup_and_keeps_words():
    text = ("# Kết quả\n\nĐây là **bảng giá** 👕:\n\n| Mẫu | Giá |\n|---|---|\n| Cotton | 150k |\n\n"
            "- Xem [trang shop](https://shop.vn)\n\n```python\nprint(1)\n```\nCòn gì nữa không ạ?")
    out = speakable(text)
    assert out == "Kết quả. Đây là bảng giá: Mẫu, Giá. Cotton, 150k. Xem trang shop. Còn gì nữa không ạ?"
    assert speakable('```json\n{"a": 1}\n```') == ""


def test_speech_is_split_so_the_first_words_come_fast():
    parts = split_for_speech("Vâng. Mình đã tạo nhiệm vụ nghiên cứu đối thủ. Nó sẽ chạy nền trong vài phút. Xong mình báo bạn.")
    assert parts[0] == "Vâng. Mình đã tạo nhiệm vụ nghiên cứu đối thủ."
    assert parts[1:] == ["Nó sẽ chạy nền trong vài phút.", "Xong mình báo bạn."] or len(parts) == 2
    long = split_for_speech("Một, " * 200 + "hết.")
    assert all(len(p) <= 400 for p in long) and "".join(long).replace(" ", "") == ("Một," * 200 + "hết.")


def test_whisper_phantom_lines_are_dropped():
    assert drop_phantoms("Bật đèn phòng khách. Hãy đăng ký kênh để ủng hộ nhé!") == "Bật đèn phòng khách."
    assert drop_phantoms("Cảm ơn các bạn đã theo dõi.") == ""
    assert is_vietnamese("Chào bạn, hôm nay thế nào?") and not is_vietnamese("Hello there, how are you?")


def test_settings_are_validated(client):
    r = client.put("/api/voice/settings", json={"values": {"ear": "browser", "rate": 9, "lang": "en", "junk": 1}})
    assert r.status_code == 200
    s = r.json()["settings"]
    assert s["ear"] == "browser" and s["rate"] == 1.6 and s["lang"] == "en" and "junk" not in s
    assert client.put("/api/voice/settings", json={"values": {"ear": "siri"}}).status_code == 400


def test_no_ear_says_how_to_get_one(client, no_local):
    r = client.post("/api/voice/stt", files={"file": ("a.webm", b"x" * 100, "audio/webm")})
    assert r.status_code == 409 and "Whisper" in r.json()["detail"]
    # what the browser heard is used when the server has no ear
    r = client.post("/api/voice/stt", files={"file": ("a.webm", b"x" * 100, "audio/webm")}, data={"draft": "xin chào"})
    assert r.json() == {"text": "xin chào", "ear": "browser", "language": "vi"}


def test_ears_fall_back_in_order_and_drop_phantoms(client, container, monkeypatch):
    broken, good = FakeEar("groq", fail=True), FakeEar("local", "Mở lịch hôm nay. Thanks for watching!")
    monkeypatch.setattr(container.voice, "available_ears", lambda: {"groq": broken, "local": good})
    r = client.post("/api/voice/stt", files={"file": ("a.webm", b"x" * 100, "audio/webm")})
    assert r.json()["text"] == "Mở lịch hôm nay." and r.json()["ear"] == "local"
    assert broken.calls and good.calls[0][1] == "vi" and good.calls[0][2] == "AgentX"
    # your pick goes first
    client.put("/api/voice/settings", json={"values": {"ear": "local", "lang": "auto"}})
    assert [e.id for e in container.voice.ear_order()] == ["local", "groq"]
    client.post("/api/voice/stt", files={"file": ("a.webm", b"x" * 100, "audio/webm")})
    assert good.calls[-1][1] is None  # auto: Whisper guesses the language
    # "browser" means the server never transcribes
    client.put("/api/voice/settings", json={"values": {"ear": "browser"}})
    assert container.voice.ear_order() == []


def test_cloud_ears_appear_with_their_keys(container, no_local):
    assert container.voice.available_ears() == {}
    container.settings.set("providers", {"groq": {"api_key": "gsk_x"}, "gemini": {"api_key": "g"}})
    assert list(container.voice.available_ears()) == ["groq", "gemini"]
    assert container.voice.options()["active_ear"] == "groq"


def test_voice_follows_the_answers_language(container):
    assert container.voice.pick_voice("Chào bạn nhé") == ("edge", "vi-VN-HoaiMyNeural")
    assert container.voice.pick_voice("Hello there") == ("edge", "en-US-EmmaMultilingualNeural")
    container.voice.update({"gender": "male"})
    assert container.voice.pick_voice("Chào bạn nhé") == ("edge", "vi-VN-NamMinhNeural")
    container.voice.update({"voice": "en-US-BrianMultilingualNeural"})
    assert container.voice.pick_voice("Chào bạn nhé") == ("edge", "en-US-BrianMultilingualNeural")
    container.voice.update({"tts": "openai", "voice": "nova"})
    assert container.voice.pick_voice("Hi") == ("edge", "en-US-AndrewMultilingualNeural")  # no OpenAI key: Edge, same gender
    container.settings.set("providers", {"openai": {"api_key": "sk-x"}})
    assert container.voice.pick_voice("Hi") == ("openai", "nova")


def test_speech_is_cached_and_a_paid_voice_falls_back(client, container, monkeypatch):
    calls = []

    async def fake_edge(text, voice, rate, timeout=25):
        calls.append((text, voice, rate))
        return MP3

    async def broken_openai(*a):
        raise S.SpeakError("quota")

    monkeypatch.setattr(S, "edge_speak", fake_edge)
    monkeypatch.setattr(S, "openai_speak", broken_openai)
    r = client.post("/api/voice/tts", json={"text": "**Xin chào** bạn 👋"})
    assert r.status_code == 200 and r.content == MP3 and r.headers["content-type"] == "audio/mpeg"
    assert calls == [("Xin chào bạn.", "vi-VN-HoaiMyNeural", 1.1)]
    client.post("/api/voice/tts", json={"text": "**Xin chào** bạn 👋"})
    assert len(calls) == 1  # cached
    container.settings.set("providers", {"openai": {"api_key": "sk-x"}})
    container.voice.update({"tts": "openai"})
    r = client.post("/api/voice/tts", json={"text": "Hello again"})
    assert r.status_code == 200 and calls[-1][1] == "en-US-EmmaMultilingualNeural"
    assert client.post("/api/voice/tts", json={"text": "```\ncode\n```"}).status_code == 400


def test_edge_failure_is_a_clear_error(client, monkeypatch):
    async def down(*a, **k):
        raise S.SpeakError("Giọng Edge lỗi: closed")
    monkeypatch.setattr(S, "edge_speak", down)
    r = client.post("/api/voice/tts", json={"text": "Xin chào"})
    assert r.status_code == 502 and "Edge" in r.json()["detail"]


def test_voice_turn_asks_for_a_short_spoken_answer(client, monkeypatch):
    seen = {}

    class Spy:
        agentic = False
        provider, model = "demo", "demo"

        async def step(self, system, messages, tools):
            seen["prompt"] = messages[-1].content
            yield {"type": "text", "text": "Dạ, mình đã ghi lại."}

    monkeypatch.setattr("agentx.services.chat.build_engine", lambda *a, **k: Spy())
    sid = client.post("/api/chat/sessions", json={}).json()["id"]
    run = client.post(f"/api/chat/sessions/{sid}/messages", json={"text": "Nhắc tôi mua sữa", "voice": True}).json()
    read_sse(client, f"/api/chat/runs/{run['run_id']}/events")
    assert "read aloud" in seen["prompt"]
    msgs = client.get(f"/api/chat/sessions/{sid}").json()["messages"]
    assert msgs[0]["content"] == "Nhắc tôi mua sữa" and msgs[0]["meta"]["voice"] is True
    # a typed turn carries no voice instruction
    run = client.post(f"/api/chat/sessions/{sid}/messages", json={"text": "Còn gì nữa?"}).json()
    read_sse(client, f"/api/chat/runs/{run['run_id']}/events")
    assert "read aloud" not in seen["prompt"]


def test_telegram_voice_note_is_heard_and_answered_by_voice(container, monkeypatch):
    container.settings.set("channels.telegram", {"token": "123:abc", "allowed_chat_ids": [42], "enabled": True})
    sent, voiced = [], []

    async def fake_send(chat_id, text):
        sent.append(text)

    async def fake_hear(chat_id, media):
        return "Hôm nay có lịch gì"

    async def fake_voice(chat_id, text):
        voiced.append(text)

    async def fake_turn(sid, text, channel="web", voice=False, **k):
        assert voice and channel == "telegram"
        yield {"type": "final", "text": "Chiều nay bạn có họp lúc 3 giờ."}

    tg = container.telegram
    monkeypatch.setattr(tg, "send", fake_send)
    monkeypatch.setattr(tg, "hear", fake_hear)
    monkeypatch.setattr(tg, "send_voice", fake_voice)
    monkeypatch.setattr(container.chat_service, "stream_turn", fake_turn)
    asyncio.run(tg.handle({"chat": {"id": 42}, "voice": {"file_id": "f1", "duration": 2}}))
    assert sent == ["🎤 Hôm nay có lịch gì", "Chiều nay bạn có họp lúc 3 giờ."]
    assert voiced == ["Chiều nay bạn có họp lúc 3 giờ."]
    container.voice.update({"telegram_reply": False})
    asyncio.run(tg.handle({"chat": {"id": 42}, "voice": {"file_id": "f2", "duration": 2}}))
    assert len(voiced) == 1


@pytest.mark.skipif(not E.local_installed(), reason="faster-whisper not installed")
def test_decode_audio_handles_any_container(tmp_path):
    import av
    import numpy as np
    path = tmp_path / "tone.ogg"
    with av.open(str(path), "w") as out:
        stream = out.add_stream("libopus", rate=48000)
        stream.layout = "mono"
        samples = (np.sin(np.arange(48000) / 48000 * 2 * np.pi * 440) * 8000).astype(np.int16).reshape(1, -1)
        frame = av.AudioFrame.from_ndarray(samples, format="s16", layout="mono")
        frame.sample_rate = 48000
        for packet in stream.encode(frame):
            out.mux(packet)
        for packet in stream.encode(None):
            out.mux(packet)
    audio = E.decode_audio(path.read_bytes())
    assert audio.dtype == np.float32 and 15000 < len(audio) < 17000 and abs(audio).max() > 0.1


def test_local_status_reports_missing_model(container, monkeypatch):
    monkeypatch.setattr(E, "local_installed", lambda: True)
    st = container.voice.local_status()
    assert st["installed"] and not st["model_ready"] and st["state"] == "installed" and st["model"] == "small"
    assert V.DEFAULTS["ear"] == "auto"


def test_whisper_prompt_is_a_sentence_in_the_spoken_language():
    assert E.whisper_prompt("AgentX", "vi") == "Câu nói gửi trợ lý AgentX, viết đúng chính tả tiếng Việt có dấu."
    assert E.whisper_prompt("AgentX", "en").startswith("A message to the assistant AgentX")
    assert E.whisper_prompt("", "vi") == ""


def test_elevenlabs_key_voices_and_fallback(client, container, monkeypatch):
    spoken = []

    async def voices(key):
        if key != "good":
            raise S.SpeakError("Khoá ElevenLabs không đúng")
        return [{"id": "v-mine", "name": "Giọng của tôi", "lang": "multi", "gender": "female", "category": "cloned"}]

    async def eleven(text, voice, rate, key, model, vietnamese):
        spoken.append((voice, key, S.eleven_model(model, vietnamese)))
        if text.startswith("fail"):
            raise S.SpeakError("quota")
        return MP3

    async def edge(text, voice, rate, timeout=25):
        spoken.append((voice, "edge", ""))
        return MP3

    monkeypatch.setattr(S, "eleven_voices", voices)
    monkeypatch.setattr(S, "eleven_speak", eleven)
    monkeypatch.setattr(S, "edge_speak", edge)
    assert client.put("/api/voice/elevenlabs", json={"api_key": "bad"}).status_code == 400
    o = client.put("/api/voice/elevenlabs", json={"api_key": "good"}).json()
    assert o["keys"]["elevenlabs"] and o["voices"]["elevenlabs"][0]["id"] == "v-mine" and "good" not in str(o)
    client.put("/api/voice/settings", json={"values": {"tts": "elevenlabs", "voice": "auto"}})
    assert client.post("/api/voice/tts", json={"text": "Xin chào bạn"}).status_code == 200
    assert spoken[-1] == ("v-mine", "good", "eleven_flash_v2_5")
    client.put("/api/voice/elevenlabs", json={"model": "eleven_multilingual_v2"})
    client.post("/api/voice/tts", json={"text": "Chào buổi sáng"})
    assert spoken[-1][2] == "eleven_flash_v2_5"  # that model has no Vietnamese
    client.post("/api/voice/tts", json={"text": "fail now"})
    assert spoken[-1][1] == "edge"  # quota used up: a free voice reads it
    o = client.put("/api/voice/elevenlabs", json={"api_key": ""}).json()
    assert not o["keys"]["elevenlabs"] and o["settings"]["tts"] == "edge"
