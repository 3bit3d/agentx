"""The channel contract for customer-facing bots.

A channel turns one platform into two calls: inbound messages become ``Inbound`` events handed to ``emit``, and
``send`` delivers a reply. How inbound arrives depends on ``kind``:

- ``web``: AgentX's own website widget; the visitor's browser polls AgentX, so ``send`` does nothing.
- ``listen``: AgentX opens the connection itself (long polling, Socket Mode, a gateway websocket). Works on a
  computer with no public address.
- ``webhook``: the platform calls AgentX at ``/api/public/ch/<hook_key>``. Needs a public HTTPS address
  (a tunnel such as Cloudflare Tunnel or ngrok when AgentX runs at home).
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

import httpx


class ChannelError(Exception):
    pass


@dataclass
class Inbound:
    chat_id: str            # one conversation on this account
    user_id: str            # the person who wrote (stable on this account)
    text: str
    user_name: str = ""
    external_id: str = ""   # the platform's message id, used to drop duplicates
    title: str = ""         # conversation title shown in the inbox (group or channel name)
    staff: bool = False     # written by a person on the owner's side (e.g. a Page admin in Messenger)
    meta: dict[str, Any] = field(default_factory=dict)  # merged into the conversation meta (e.g. reply target)
    audio_url: str = ""     # a voice message: AgentX downloads and transcribes it, the text replaces ``text``


Emit = Callable[[Inbound], Awaitable[None]]


@dataclass
class Field:
    key: str
    label: str
    help: str = ""
    secret: bool = True
    required: bool = True
    options: list[str] = field(default_factory=list)


class Channel:
    id = ""
    name = ""
    kind = "listen"           # web | listen | webhook
    limit = 4000              # characters per outgoing message; longer replies are split
    window_hours = 0          # platforms that only allow replies within N hours of the customer's last message
    fields: list[Field] = []
    setup: list[str] = []     # numbered steps shown in the connect dialog
    color = "#4680FF"

    async def verify(self, secrets: dict[str, str], config: dict[str, Any]) -> dict[str, Any]:
        """Check the credentials. Returns facts to keep in the account config (bot name, page id…)."""
        return {}

    async def send(self, account: dict[str, Any], chat_id: str, text: str, meta: dict[str, Any]) -> str:
        """Deliver one message; returns the platform's message id when there is one."""
        raise NotImplementedError

    async def listen(self, account: dict[str, Any], emit: Emit, set_status: Callable[[str], None]) -> None:
        raise NotImplementedError

    async def webhook(self, account: dict[str, Any], method: str, headers: dict[str, str], query: dict[str, str],
                      body: bytes, emit: Emit) -> tuple[int, str | dict[str, Any]]:
        raise NotImplementedError

    def describe(self) -> dict[str, Any]:
        return {"id": self.id, "name": self.name, "kind": self.kind, "limit": self.limit, "color": self.color,
                "window_hours": self.window_hours, "setup": self.setup,
                "fields": [f.__dict__ for f in self.fields]}


def split_text(text: str, limit: int) -> list[str]:
    """Split on paragraph, then line, then sentence boundaries so no message breaks mid-word."""
    text = text.strip()
    parts: list[str] = []
    while len(text) > limit:
        cut = max(text.rfind("\n\n", 0, limit), text.rfind("\n", 0, limit), text.rfind(". ", 0, limit) + 1,
                  text.rfind(" ", 0, limit))
        if cut <= limit // 3:
            cut = limit
        parts.append(text[:cut].strip())
        text = text[cut:].strip()
    if text:
        parts.append(text)
    return parts


async def http_json(method: str, url: str, *, ok_key: str | None = None, **kwargs: Any) -> dict[str, Any]:
    """One HTTP call that raises ``ChannelError`` with the platform's own message."""
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            r = await client.request(method, url, **kwargs)
    except httpx.HTTPError as exc:
        raise ChannelError(f"Không gọi được {httpx.URL(url).host}: {exc}") from exc
    try:
        data = r.json()
    except ValueError:
        data = {}
    if r.status_code >= 400 or (ok_key and not data.get(ok_key)):
        err = data.get("error") if isinstance(data, dict) else None
        if isinstance(err, dict):
            err = err.get("message") or err
        msg = err or data.get("msg") or data.get("message") or data.get("description") or r.text[:200]
        raise ChannelError(f"{httpx.URL(url).host}: {msg}")
    return data


# ---- credentials a channel renews by itself -------------------------------------------------------
# Some platforms hand out a new token pair on every refresh and kill the old one (Zalo OA). The channel must store
# the new pair at once, or the account is lost until the owner grants access again. The customer service registers
# the writer here; a channel calls ``persist_secrets`` and never touches the database itself.
_secret_writer: Callable[[int, dict[str, str]], None] | None = None


def set_secret_writer(fn: Callable[[int, dict[str, str]], None] | None) -> None:
    global _secret_writer
    _secret_writer = fn


def persist_secrets(account: dict[str, Any], updates: dict[str, str]) -> None:
    account.setdefault("secrets", {}).update(updates)
    if _secret_writer and account.get("id"):
        _secret_writer(int(account["id"]), updates)


class Recent:
    """The last few thousand ids seen, for platforms that may deliver one message twice."""

    def __init__(self, size: int = 2000) -> None:
        self.size = size
        self._seen: dict[str, None] = {}

    def has(self, key: str) -> bool:
        return bool(key) and key in self._seen

    def seen(self, key: str) -> bool:
        """True when ``key`` came before; remembers it otherwise. An empty key is never a duplicate."""
        if not key:
            return False
        if key in self._seen:
            return True
        self._seen[key] = None
        while len(self._seen) > self.size:
            self._seen.pop(next(iter(self._seen)))
        return False
