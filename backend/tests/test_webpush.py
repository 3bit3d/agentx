"""Web Push: the browser can decrypt what AgentX sends, the request is signed, dead subscriptions are dropped."""
import asyncio
import json
import os
import struct

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from agentx.services import webpush as W


class Browser:
    """The receiving side of RFC 8291, written from the RFC, to check AgentX's encryption."""

    def __init__(self):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.auth = os.urandom(16)
        self.public = self.key.public_key().public_bytes(serialization.Encoding.X962,
                                                         serialization.PublicFormat.UncompressedPoint)

    def sub(self):
        return W.b64u(self.public), W.b64u(self.auth)

    def decrypt(self, body: bytes) -> bytes:
        salt, (rs, idlen) = body[:16], struct.unpack("!IB", body[16:21])
        as_public = body[21:21 + idlen]
        sealed = body[21 + idlen:]
        shared = self.key.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_public))
        ikm = HKDF(hashes.SHA256(), 32, self.auth, b"WebPush: info\x00" + self.public + as_public).derive(shared)
        cek = HKDF(hashes.SHA256(), 16, salt, b"Content-Encoding: aes128gcm\x00").derive(ikm)
        nonce = HKDF(hashes.SHA256(), 12, salt, b"Content-Encoding: nonce\x00").derive(ikm)
        plain = AESGCM(cek).decrypt(nonce, sealed, None)
        assert rs == 4096 and plain.endswith(b"\x02")
        return plain[:-1]


def test_encrypt_roundtrip_and_vapid_signature():
    b = Browser()
    p256dh, auth = b.sub()
    assert b.decrypt(W.encrypt("Xin chào 👋".encode(), p256dh, auth)) == "Xin chào 👋".encode()

    key = ec.generate_private_key(ec.SECP256R1())
    header = W.vapid_header(key, "https://fcm.googleapis.com/fcm/send/abc", now=1_800_000_000)
    token, k = header.removeprefix("vapid t=").split(", k=")
    head, claims, sig = token.split(".")
    assert json.loads(W.unb64u(claims)) == {"aud": "https://fcm.googleapis.com", "exp": 1_800_043_200, "sub": W.SUBJECT}
    raw = W.unb64u(sig)
    pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), W.unb64u(k))
    pub.verify(encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")),
               f"{head}.{claims}".encode(), ec.ECDSA(hashes.SHA256()))  # raises if the signature is wrong


def test_subscribe_send_and_drop_gone(client, container, monkeypatch):
    b = Browser()
    p256dh, auth = b.sub()
    info = client.get("/api/push").json()
    assert len(W.unb64u(info["public_key"])) == 65 and info["devices"] == []
    assert client.get("/api/push").json()["public_key"] == info["public_key"]  # the key is kept
    assert client.post("/api/push/subscribe", json={"endpoint": "http://x/y", "p256dh": p256dh, "auth": auth}).status_code == 400
    client.post("/api/push/subscribe", json={"endpoint": "https://push.example/ok", "p256dh": p256dh, "auth": auth, "name": "Điện thoại"})
    client.post("/api/push/subscribe", json={"endpoint": "https://push.example/gone", "p256dh": p256dh, "auth": auth})
    got = []

    async def post(self, url, content=None, headers=None, **kw):
        got.append((url, json.loads(b.decrypt(content)), headers))
        return httpx.Response(410 if url.endswith("gone") else 201)

    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    asyncio.run(container.push("schedule", "Báo cáo tuần", "Doanh thu 12 triệu"))
    assert {g[0] for g in got} == {"https://push.example/ok", "https://push.example/gone"}
    assert got[0][1] == {"title": "Báo cáo tuần", "body": "Doanh thu 12 triệu", "url": "/"}
    assert got[0][2]["Content-Encoding"] == "aes128gcm" and got[0][2]["Authorization"].startswith("vapid t=")
    assert [d["name"] for d in client.get("/api/push").json()["devices"]] == ["Điện thoại"]  # the gone one dropped
