"""Personal Zalo: the owner's own Zalo account in the customer inbox, through ``tools/zalo-personal/bridge.mjs``.

In Vietnam customers write to a shop's personal Zalo far more than to any official channel, so this is often the
inbox that matters most. It is also the riskiest: Zalo has no API for personal accounts, the bridge uses the
unofficial zca-js library, and Zalo may lock an account it catches. The owner turns it on knowingly; it is off
until they scan the QR code themselves.

Rules kept in code:
- Only private chats by default. A group counts only when the owner allows it and someone tags the account.
- What the owner types on the phone arrives as their own message: the bot steps aside for that chat, like a
  Page admin answering in Messenger. The bot's own replies come back the same way and are recognised.
- Zalo allows one web session per account. When the owner opens Zalo Web elsewhere, Zalo closes ours; AgentX then
  waits 30 minutes instead of taking the session straight back.
- The login session (cookies) is stored encrypted in the database and handed to the bridge on stdin, never written
  to a file.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any, Callable

from agentx.channels.base import Channel, ChannelError, Emit, Field, Inbound, Recent

log = logging.getLogger(__name__)
BRIDGE = Path(__file__).resolve().parents[3] / "tools" / "zalo-personal"
GROUPS = "Riêng và nhóm khi được tag"
PRIVATE_ONLY = "Chỉ tin nhắn riêng"
KICKED = (3000, 3003)  # another Zalo Web session opened / Zalo closed ours
NO_WINDOW = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0


def node() -> str | None:
    return shutil.which("node")


def installed() -> bool:
    return (BRIDGE / "node_modules" / "zca-js" / "package.json").is_file()


async def install() -> None:
    """Install the bridge's one dependency (zca-js from npm) on first use."""
    npm = shutil.which("npm")
    if not node() or not npm:
        raise ChannelError("Cần cài Node.js 18 trở lên (nodejs.org) trên máy chạy AgentX")
    proc = await asyncio.create_subprocess_exec(npm, "install", "--omit=dev", "--no-audit", "--no-fund", cwd=BRIDGE,
                                                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
                                                creationflags=NO_WINDOW)
    output, _ = await asyncio.wait_for(proc.communicate(), 300)
    if proc.returncode or not installed():
        raise ChannelError("Không cài được thư viện Zalo: " + output.decode("utf-8", "replace")[-300:])


async def spawn(mode: str) -> asyncio.subprocess.Process:
    if not node():
        raise ChannelError("Cần cài Node.js 18 trở lên (nodejs.org) trên máy chạy AgentX")
    if not installed():
        await install()
    return await asyncio.create_subprocess_exec(node(), "bridge.mjs", mode, cwd=BRIDGE, limit=2 ** 22,
                                                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                                                stderr=asyncio.subprocess.DEVNULL, creationflags=NO_WINDOW)


def stop(proc: asyncio.subprocess.Process | None) -> None:
    if proc and proc.returncode is None:
        with contextlib.suppress(ProcessLookupError):
            proc.kill()


class ZaloPersonalChannel(Channel):
    id, name, kind, limit, color = "zalo_personal", "Zalo cá nhân", "listen", 1900, "#0068FF"
    fields = [
        Field("session", "Phiên đăng nhập", "Tạo bằng cách quét mã QR, không nhập tay"),
        Field("reply_scope", "Trả lời ở đâu", secret=False, required=False, options=[PRIVATE_ONLY, GROUPS]),
    ]
    setup = [
        "Đây là cách KHÔNG chính thức: Zalo có thể khoá tài khoản dùng nó. Nên dùng một nick Zalo bán hàng riêng, đừng dùng nick chính.",
        "Bấm Quét mã QR, rồi mở Zalo trên điện thoại › biểu tượng QR › quét và xác nhận đăng nhập.",
        "Tin bạn tự nhắn từ điện thoại vẫn hiện trong Hộp thư, và bot tạm nhường cuộc đó cho bạn.",
        "Zalo chỉ cho một phiên Zalo Web mỗi tài khoản: mở Zalo Web ở nơi khác thì AgentX tạm ngừng 30 phút rồi mới nối lại.",
        "Cần Node.js trên máy chạy AgentX. Lần đầu AgentX tự cài thư viện zca-js (mã nguồn mở) từ npm.",
    ]

    def __init__(self) -> None:
        self._procs: dict[int, asyncio.subprocess.Process] = {}
        self._waiting: dict[str, asyncio.Future] = {}
        self._sent: dict[int, Recent] = {}

    async def verify(self, secrets: dict[str, str], config: dict[str, Any]) -> dict[str, Any]:
        try:
            session = json.loads(secrets.get("session") or "")
            assert session.get("cookie") and session.get("imei")
        except (ValueError, AssertionError, AttributeError) as exc:
            raise ChannelError("Chưa có phiên đăng nhập: bấm Quét mã QR để đăng nhập Zalo") from exc
        return {}

    def parse(self, m: dict[str, Any], account: dict[str, Any], me: str) -> Inbound | None:
        sent = self._sent.setdefault(int(account.get("id") or 0), Recent(300))
        text = str(m.get("text") or "").strip()
        if not text and m.get("attachment"):
            if "sticker" in str(m.get("msgType") or ""):
                return None
            text = "[Khách gửi một tệp đính kèm]"
        if not text:
            return None
        thread, sender = str(m.get("thread") or ""), str(m.get("from") or "")
        if m.get("group"):
            if m.get("self") or account["config"].get("reply_scope") != GROUPS or me not in (m.get("mentions") or []):
                return None
            return Inbound(f"g{thread}:{sender}", sender, text, str(m.get("name") or ""), str(m.get("msgId") or ""),
                           meta={"group": thread})
        if m.get("self"):
            # the bot's own reply coming back, or the owner typing on the phone: the bot steps aside
            if sent.has(str(m.get("msgId") or "")) or sent.has(f"{thread}\n{text}"):
                return None
            return Inbound(thread, thread, text, "", str(m.get("msgId") or ""), staff=True)
        return Inbound(thread, sender or thread, text, str(m.get("name") or ""), str(m.get("msgId") or ""))

    async def send(self, account: dict[str, Any], chat_id: str, text: str, meta: dict[str, Any]) -> str:
        proc = self._procs.get(int(account["id"]))
        if not proc or proc.returncode is not None or not proc.stdin:
            raise ChannelError("Zalo cá nhân chưa kết nối (xem trạng thái kênh)")
        group = chat_id.startswith("g")
        thread = chat_id[1:].split(":")[0] if group else chat_id
        sent = self._sent.setdefault(int(account["id"]), Recent(300))
        sent.seen(f"{thread}\n{text.strip()}")
        rid = uuid.uuid4().hex
        fut = self._waiting[rid] = asyncio.get_running_loop().create_future()
        try:
            proc.stdin.write((json.dumps({"id": rid, "cmd": "send", "thread": thread, "group": group, "text": text},
                                         ensure_ascii=False) + "\n").encode())
            await proc.stdin.drain()
            result = await asyncio.wait_for(fut, 30)
        except asyncio.TimeoutError as exc:
            raise ChannelError("Zalo không xác nhận đã gửi sau 30 giây") from exc
        finally:
            self._waiting.pop(rid, None)
        if result.get("event") == "failed":
            raise ChannelError(str(result.get("message") or "Zalo không nhận tin"))
        sent.seen(str(result.get("msgId") or ""))
        return str(result.get("msgId") or "")

    async def listen(self, account: dict[str, Any], emit: Emit, set_status: Callable[[str], None]) -> None:
        aid = int(account["id"])
        proc = await spawn("listen")
        self._procs[aid] = proc
        me = str(account["config"].get("uid") or "")
        try:
            assert proc.stdin and proc.stdout
            proc.stdin.write(account["secrets"]["session"].encode() + b"\n")
            await proc.stdin.drain()
            while line := await proc.stdout.readline():
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                kind = msg.get("event")
                if kind == "ready":
                    me = str(msg.get("uid") or me)
                elif kind == "connected":
                    set_status("connected")
                elif kind in ("sent", "failed"):
                    fut = self._waiting.get(str(msg.get("id")))
                    if fut and not fut.done():
                        fut.set_result(msg)
                elif kind == "message":
                    ev = self.parse(msg, account, me)
                    if ev:
                        await emit(ev)
                elif kind == "closed" and msg.get("code") in KICKED:
                    set_status("error: Zalo Web đang mở ở nơi khác nên Zalo đóng phiên của AgentX. Tự nối lại sau 30 phút.")
                    stop(proc)
                    await asyncio.sleep(1800)
                    raise ChannelError("nối lại sau khi bị đóng phiên")
                elif kind == "error":
                    raise ChannelError(str(msg.get("message") or "lỗi Zalo"))
            raise ChannelError("Phiên Zalo đã đóng. Nếu lặp lại, hãy quét mã QR để đăng nhập lại.")
        finally:
            stop(proc)
            self._procs.pop(aid, None)
            with contextlib.suppress(Exception):
                await asyncio.wait_for(proc.wait(), 5)


class ZaloLogins:
    """QR logins in progress: the bridge prints a QR code, the owner scans it, the session comes back."""
    TIMEOUT = 180

    def __init__(self) -> None:
        self.sessions: dict[str, dict[str, Any]] = {}

    def start(self, on_ok: Callable[[dict[str, Any]], dict[str, Any]]) -> str:
        for sid in [k for k, v in self.sessions.items() if time.time() - v["started"] > 900]:
            self.cancel(sid)
            self.sessions.pop(sid, None)
        sid = uuid.uuid4().hex
        self.sessions[sid] = {"state": "starting", "qr": "", "name": "", "error": "", "account": None,
                              "started": time.time(), "proc": None}
        self.sessions[sid]["task"] = asyncio.get_running_loop().create_task(self._run(sid, on_ok))
        return sid

    async def _run(self, sid: str, on_ok: Callable[[dict[str, Any]], dict[str, Any]]) -> None:
        s = self.sessions[sid]
        try:
            if not installed():
                s["state"] = "installing"
            proc = s["proc"] = await spawn("login")
            assert proc.stdout
            async with asyncio.timeout(self.TIMEOUT):
                while line := await proc.stdout.readline():
                    try:
                        msg = json.loads(line)
                    except ValueError:
                        continue
                    kind = msg.get("event")
                    if kind == "qr":
                        s.update(state="qr", qr="data:image/png;base64," + str(msg.get("image") or ""))
                    elif kind == "scanned":
                        s.update(state="scanned", name=str(msg.get("name") or ""))
                    elif kind in ("expired", "declined"):
                        s.update(state=kind, qr="")
                        return
                    elif kind == "error":
                        raise ChannelError(str(msg.get("message") or "lỗi Zalo"))
                    elif kind == "ok":
                        s.update(state="ok", qr="", name=str(msg.get("name") or s["name"]),
                                 account=on_ok({"session": msg["session"], "uid": str(msg.get("uid") or ""),
                                                "name": str(msg.get("name") or "")}))
                        return
            raise ChannelError("Trình đăng nhập Zalo dừng giữa chừng")
        except TimeoutError:
            s.update(state="expired", qr="")
        except Exception as exc:  # shown in the QR dialog
            log.warning("zalo login: %s", exc)
            s.update(state="error", qr="", error=str(exc))
        finally:
            stop(s.get("proc"))

    def status(self, sid: str) -> dict[str, Any] | None:
        s = self.sessions.get(sid)
        return {k: v for k, v in s.items() if k in ("state", "qr", "name", "error", "account")} if s else None

    def cancel(self, sid: str) -> None:
        s = self.sessions.get(sid)
        if s:
            stop(s.get("proc"))
            if s.get("task") and not s["task"].done():
                s["task"].cancel()
            s["state"] = "cancelled"


LOGINS = ZaloLogins()
