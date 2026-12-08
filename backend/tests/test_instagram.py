"""Instagram Direct: same webhook as Messenger, our own echoes are recognised without a metadata field."""
import json

from agentx.channels import CHANNELS
from agentx.channels.hooks import InstagramChannel
from tests.test_customers import conv_of, make_bot, senders, sign, wait_for


def test_instagram_webhook(client, container, monkeypatch):
    sent = []
    ig = CHANNELS["instagram"]

    async def fake_verify(self, secrets, config):
        return {"page_id": "P1", "ig_id": "IG1", "display": "@shop"}

    async def fake_http(method, url, **kw):
        if method == "GET":
            return {"name": "Lan", "username": "lan.shop"}
        sent.append(kw["json"])
        return {"message_id": "m_out"}

    monkeypatch.setattr(InstagramChannel, "verify", fake_verify)
    monkeypatch.setattr("agentx.channels.hooks.http_json", fake_http)
    client.put("/api/inbox/settings", json={"public_url": "https://shop.example.com/"})
    bot = make_bot(client)
    acc = client.post("/api/inbox/accounts", json={"channel": "instagram", "bot_id": bot["id"],
                                                    "secrets": {"page_token": "EAAG-page", "app_secret": "s3cret"}}).json()
    assert acc["name"] == "@shop"
    path = acc["webhook_url"].removeprefix("https://shop.example.com")

    def post(sender, recipient, mid, text, **msg):
        b = json.dumps({"object": "instagram", "entry": [{"id": "IG1", "messaging": [
            {"sender": {"id": sender}, "recipient": {"id": recipient}, "message": {"mid": mid, "text": text, **msg}}]}]}).encode()
        return client.post(path, content=b, headers={"X-Hub-Signature-256": sign("s3cret", b)})

    r = post("U9", "IG1", "m1", "Giá bao nhiêu?")
    assert r.status_code == 200, r.text
    wait_for(lambda: sent)
    assert conv_of(client, "U9")["customer_name"] == "Lan"
    assert sent[0]["recipient"] == {"id": "U9"} and "metadata" not in sent[0]["message"]
    reply = sent[0]["message"]["text"]
    post("IG1", "U9", "m2", reply, is_echo=True)  # our own reply coming back: ignored
    assert senders(conv_of(client, "U9")) == ["customer", "ai"]
    post("IG1", "U9", "m3", "Dạ để em báo giá", is_echo=True)  # someone answered in the Instagram app
    assert senders(conv_of(client, "U9")) == ["customer", "ai", "human"]
    assert ig._sent == {}
