"""Push notifications to the browser or phone (Web Push), even when no AgentX tab is open.

Each browser that turns notifications on gives a *subscription* (an address at its push service plus two keys).
AgentX encrypts each message for that browser (RFC 8291, aes128gcm) and signs the request with its own key
(VAPID, RFC 8292), so the push service only ever sees ciphertext. Made with the ``cryptography`` package that
AgentX already uses, no extra library.

Browsers allow this only on https or on localhost.
"""
from __future__ import annotations

import base64
import json
import logging
import os
import struct
import time
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from agentx.core.errors import AppError, NotFound

if TYPE_CHECKING:
    from agentx.container import Container

log = logging.getLogger("agentx.webpush")
KEY = "push.vapid"    # {"api_key": private key (base64url, encrypted at rest), "public": ...}
SUBS = "push.subs"    # [{"id", "endpoint", "p256dh", "auth", "name", "created"}]
SUBJECT = "mailto:push@agentx.invalid"  # who sends: a neutral address, never the owner's
MAX_SUBS = 20
RECORD = 4096


def b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64u(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _hkdf(salt: bytes, ikm: bytes, info: bytes, length: int) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(ikm)


def _public_bytes(key: ec.EllipticCurvePublicKey) -> bytes:
    return key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def encrypt(payload: bytes, p256dh: str, auth: str, salt: bytes | None = None,
            server_key: ec.EllipticCurvePrivateKey | None = None) -> bytes:
    """The aes128gcm body for one subscription (RFC 8291 section 3.4, one record)."""
    ua_public = unb64u(p256dh)
    auth_secret = unb64u(auth)
    salt = salt or os.urandom(16)
    server_key = server_key or ec.generate_private_key(ec.SECP256R1())
    as_public = _public_bytes(server_key.public_key())
    shared = server_key.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_public))
    ikm = _hkdf(auth_secret, shared, b"WebPush: info\x00" + ua_public + as_public, 32)
    cek = _hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    if len(payload) > RECORD - 17 - 86:
        raise AppError("Thông báo quá dài")
    sealed = AESGCM(cek).encrypt(nonce, payload + b"\x02", None)
    return salt + struct.pack("!IB", RECORD, len(as_public)) + as_public + sealed


def vapid_header(private: ec.EllipticCurvePrivateKey, endpoint: str, now: float | None = None) -> str:
    parts = urlsplit(endpoint)
    claims = {"aud": f"{parts.scheme}://{parts.netloc}", "exp": int((now or time.time()) + 12 * 3600), "sub": SUBJECT}
    head = b64u(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode())
    body = b64u(json.dumps(claims, separators=(",", ":")).encode())
    r, s = decode_dss_signature(private.sign(f"{head}.{body}".encode(), ec.ECDSA(hashes.SHA256())))
    token = f"{head}.{body}.{b64u(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}"
    return f"vapid t={token}, k={b64u(_public_bytes(private.public_key()))}"


class WebPush:
    def __init__(self, c: "Container") -> None:
        self.c = c

    # ---- the server's key ----------------------------------------------------------------------
    def _private(self) -> ec.EllipticCurvePrivateKey:
        conf = self.c.settings.get(KEY) or {}
        if conf.get("api_key"):
            value = int.from_bytes(unb64u(conf["api_key"]), "big")
            return ec.derive_private_key(value, ec.SECP256R1())
        key = ec.generate_private_key(ec.SECP256R1())
        raw = key.private_numbers().private_value.to_bytes(32, "big")
        self.c.settings.set(KEY, {"api_key": b64u(raw), "public": b64u(_public_bytes(key.public_key()))})
        return key

    def public_key(self) -> str:
        return b64u(_public_bytes(self._private().public_key()))

    # ---- devices -------------------------------------------------------------------------------
    def subs(self) -> list[dict[str, Any]]:
        return list(self.c.settings.get(SUBS) or [])

    def devices(self) -> list[dict[str, Any]]:
        return [{"id": s["id"], "name": s.get("name", ""), "created": s.get("created", 0),
                 "service": urlsplit(s["endpoint"]).netloc} for s in self.subs()]

    def subscribe(self, endpoint: str, p256dh: str, auth: str, name: str) -> dict[str, Any]:
        if not endpoint.startswith("https://"):
            raise AppError("Địa chỉ nhận thông báo không hợp lệ")
        try:
            if len(unb64u(p256dh)) != 65 or len(unb64u(auth)) != 16:
                raise ValueError
        except ValueError as exc:
            raise AppError("Khoá của trình duyệt không hợp lệ") from exc
        subs = [s for s in self.subs() if s["endpoint"] != endpoint]
        sub = {"id": b64u(os.urandom(6)), "endpoint": endpoint, "p256dh": p256dh, "auth": auth,
               "name": name.strip()[:60] or "Trình duyệt", "created": time.time()}
        self.c.settings.set(SUBS, [*subs, sub][-MAX_SUBS:])
        return {k: sub[k] for k in ("id", "name", "created")}

    def remove(self, sid: str) -> None:
        subs = self.subs()
        keep = [s for s in subs if s["id"] != sid]
        if len(keep) == len(subs):
            raise NotFound("Không tìm thấy thiết bị")
        self.c.settings.set(SUBS, keep)

    # ---- sending -------------------------------------------------------------------------------
    async def send_all(self, title: str, body: str = "", url: str = "/") -> int:
        subs = self.subs()
        if not subs:
            return 0
        private = self._private()
        payload = json.dumps({"title": title[:120], "body": body[:600], "url": url}, ensure_ascii=False).encode()
        sent, gone = 0, set()
        async with httpx.AsyncClient(timeout=15) as client:
            for s in subs:
                try:
                    r = await client.post(s["endpoint"], content=encrypt(payload, s["p256dh"], s["auth"]), headers={
                        "Authorization": vapid_header(private, s["endpoint"]), "Content-Encoding": "aes128gcm",
                        "Content-Type": "application/octet-stream", "TTL": "86400", "Urgency": "normal"})
                except httpx.HTTPError as exc:
                    log.warning("web push to %s failed: %s", urlsplit(s["endpoint"]).netloc, exc)
                    continue
                if r.status_code in (404, 410):
                    gone.add(s["id"])  # the browser dropped this subscription
                elif r.status_code >= 400:
                    log.warning("web push %s: HTTP %s %s", urlsplit(s["endpoint"]).netloc, r.status_code, r.text[:200])
                else:
                    sent += 1
        if gone:
            self.c.settings.set(SUBS, [s for s in self.subs() if s["id"] not in gone])
        return sent
