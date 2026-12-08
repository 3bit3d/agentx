"""Live voice calls: provider messages both ways, and the relay between the browser and the voice model."""
import asyncio
import base64

from agentx.voice import realtime as R


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def test_openai_messages():
    s = R.openai_session("Hi", "marin", [R.ToolDef("ask_agentx", "d", {"type": "object"})])
    assert s["type"] == "session.update" and s["session"]["type"] == "realtime"
    assert s["session"]["audio"]["input"]["format"] == {"type": "audio/pcm", "rate": 24000}
    assert s["session"]["audio"]["output"]["voice"] == "marin"
    assert s["session"]["tools"][0] == {"type": "function", "name": "ask_agentx", "description": "d", "parameters": {"type": "object"}}
    assert R.openai_audio(b"\x01\x02") == {"type": "input_audio_buffer.append", "audio": b64(b"\x01\x02")}
    done = R.openai_tool_result("c1", "kết quả")
    assert done[0]["item"] == {"type": "function_call_output", "call_id": "c1", "output": "kết quả"}
    assert done[1] == {"type": "response.create"}

    p = R.openai_parse
    assert p({"type": "response.output_audio.delta", "delta": b64(b"abc")}) == [{"type": "audio", "data": b"abc"}]
    assert p({"type": "response.audio.delta", "delta": b64(b"x")})[0]["data"] == b"x"  # beta name
    assert p({"type": "response.output_audio_transcript.done", "transcript": "Chào"}) == [{"type": "assistant", "text": "Chào", "final": True}]
    assert p({"type": "conversation.item.input_audio_transcription.completed", "transcript": " xin chào "}) == [{"type": "user", "text": "xin chào"}]
    assert p({"type": "input_audio_buffer.speech_started"}) == [{"type": "interrupt"}]
    assert p({"type": "response.function_call_arguments.done", "call_id": "c9", "name": "ask_agentx",
              "arguments": '{"request": "xem lịch"}'}) == [{"type": "tool_call", "id": "c9", "name": "ask_agentx", "args": {"request": "xem lịch"}}]
    assert p({"type": "error", "error": {"message": "bad key"}}) == [{"type": "error", "message": "bad key"}]
    assert p({"type": "error", "error": {"code": "response_cancel_not_active", "message": "x"}}) == []
    assert p({"type": "session.updated"}) == []


def test_gemini_messages():
    s = R.gemini_setup("gemini-4-live", "Hi", "Kore", [R.ToolDef("ask_agentx", "d", {"type": "object"})])["setup"]
    assert s["model"] == "models/gemini-4-live"
    assert s["generationConfig"]["responseModalities"] == ["AUDIO"]
    assert s["tools"][0]["functionDeclarations"][0]["name"] == "ask_agentx"
    assert R.gemini_audio(b"\x00")["realtimeInput"]["audio"]["mimeType"] == "audio/pcm;rate=16000"
    assert R.gemini_tool_result("i1", "ask_agentx", "ok") == {
        "toolResponse": {"functionResponses": [{"id": "i1", "name": "ask_agentx", "response": {"result": "ok"}}]}}

    g = R.GeminiTurn()
    assert g.parse({"setupComplete": {}}) == [{"type": "ready"}]
    assert g.parse({"serverContent": {"inputTranscription": {"text": "xin "}}}) == []
    assert g.parse({"serverContent": {"inputTranscription": {"text": "chào"}}}) == []
    out = g.parse({"serverContent": {"modelTurn": {"parts": [{"inlineData": {"data": b64(b"pcm")}}]},
                                     "outputTranscription": {"text": "Chào bạn"}}})
    assert out == [{"type": "user", "text": "xin chào"}, {"type": "audio", "data": b"pcm"},
                   {"type": "assistant", "text": "Chào bạn", "final": False}]
    assert g.parse({"serverContent": {"turnComplete": True}}) == [
        {"type": "assistant", "text": "Chào bạn", "final": True}, {"type": "turn_done"}]
    assert g.parse({"serverContent": {"interrupted": True}}) == [{"type": "interrupt"}]
    assert g.parse({"toolCall": {"functionCalls": [{"id": "f1", "name": "ask_agentx", "args": {"request": "x"}}]}}) == [
        {"type": "tool_call", "id": "f1", "name": "ask_agentx", "args": {"request": "x"}}]


def test_connection_needs_key():
    try:
        R.Connection("openai", "", "marin", "", "hi", [])
    except R.RealtimeError as exc:
        assert "API key" in str(exc)
    else:
        raise AssertionError("no key must fail")


def test_voice_settings(client):
    o = client.get("/api/voice/options").json()
    assert o["settings"]["call_mode"] == "turns"
    assert {r["id"] for r in o["realtime"]} == {"openai", "gemini"}
    assert client.put("/api/voice/settings", json={"values": {"rt_voice_openai": "nobody"}}).status_code == 400
    assert client.put("/api/voice/settings", json={"values": {"rt_provider": "x"}}).status_code == 400
    assert client.put("/api/voice/settings", json={"values": {"rt_model_gemini": "bad model!"}}).status_code == 400
    r = client.put("/api/voice/settings", json={"values": {"call_mode": "realtime", "rt_provider": "gemini",
                                                           "rt_voice_gemini": "Puck"}})
    assert r.status_code == 200 and r.json()["settings"]["rt_voice_gemini"] == "Puck"


class FakeConnection:
    """Stands in for OpenAI/Gemini: hears audio, says hello, asks AgentX something, then answers."""
    last = None

    def __init__(self, provider, model, voice, key, instructions, tools):
        self.provider, self.model, self.voice, self.instructions = provider, model or "fake-model", voice, instructions
        self.audio_in: list[bytes] = []
        self.results: list[tuple] = []
        self.answered = asyncio.Event()
        FakeConnection.last = self

    async def connect(self):
        pass

    async def audio(self, pcm):
        self.audio_in.append(pcm)

    async def tool_result(self, call_id, name, result):
        self.results.append((call_id, name, result))
        self.answered.set()

    async def events(self):
        while not self.audio_in:
            await asyncio.sleep(0.01)
        yield {"type": "user", "text": "việc hôm nay là gì"}
        yield {"type": "audio", "data": b"\x01\x00" * 10}
        yield {"type": "tool_call", "id": "t1", "name": "ask_agentx", "args": {"request": "Liệt kê việc hôm nay"}}
        await self.answered.wait()
        yield {"type": "assistant", "text": "Hôm nay bạn có hai việc.", "final": True}
        await asyncio.sleep(30)

    async def close(self):
        pass


def test_live_call(client, container, monkeypatch):
    monkeypatch.setattr(R, "Connection", FakeConnection)
    asked = []

    async def fake_ask(sid, request, mode):
        asked.append((sid, request, mode))
        return "Hai việc: gọi khách, gửi báo giá"

    monkeypatch.setattr(container.calls, "ask", fake_ask)
    container.settings.set("providers", {"openai": {"api_key": "sk-test"}})
    s = client.post("/api/chat/sessions", json={}).json()
    with client.websocket_connect(f"/api/voice/realtime/ws?session={s['id']}&mode=suggest") as ws:
        ready = ws.receive_json()
        assert ready["type"] == "ready" and ready["in_rate"] == 24000
        ws.send_bytes(b"\x00\x00" * 100)
        assert ws.receive_json() == {"type": "user", "text": "việc hôm nay là gì"}
        assert ws.receive_bytes() == b"\x01\x00" * 10
        got = [ws.receive_json() for _ in range(3)]
        assert got[0]["type"] == "tool" and got[0]["status"] == "running"
        assert got[1] == {"type": "tool", "status": "done"}
        assert got[2] == {"type": "assistant", "text": "Hôm nay bạn có hai việc.", "final": True}
        ws.send_json({"type": "stop"})
    assert asked == [(s["id"], "Liệt kê việc hôm nay", "suggest")]
    assert FakeConnection.last.results == [("t1", "ask_agentx", "Hai việc: gọi khách, gửi báo giá")]
    assert "LIVE VOICE CALL" in FakeConnection.last.instructions
    msgs = container.chat.messages(s["id"])
    assert [(m["role"], m["content"]) for m in msgs] == [("user", "việc hôm nay là gì"),
                                                         ("assistant", "Hôm nay bạn có hai việc.")]
    assert msgs[1]["meta"]["realtime"] == "openai"
    assert container.chat.get_session(s["id"])["title"] == "Cuộc gọi thoại"
    assert container.calls.active == 0


def test_live_call_without_key(client, container):
    s = client.post("/api/chat/sessions", json={}).json()
    with client.websocket_connect(f"/api/voice/realtime/ws?session={s['id']}") as ws:
        msg = ws.receive_json()
        assert msg["type"] == "error" and "API key" in msg["message"]


def test_ask_runs_a_chat_turn(client, container):
    s = client.post("/api/chat/sessions", json={}).json()
    answer = asyncio.run(container.calls.ask(s["id"], "Xin chào AgentX", "auto"))
    assert answer and not answer.startswith("AgentX gặp lỗi")
    msgs = container.chat.messages(s["id"])
    assert msgs[0]["content"] == "Xin chào AgentX" and msgs[-1]["role"] == "assistant"
