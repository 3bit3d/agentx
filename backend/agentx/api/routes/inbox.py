"""Customer inbox: chatbots, channel accounts, conversations, customers. Plus the public side: platform
webhooks and the website chat widget, which strangers reach without an AgentX login."""
from __future__ import annotations

import json
import re
import time
from collections import defaultdict, deque
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response
from pydantic import BaseModel, Field

from agentx.api.deps import current_user, get_container
from agentx.channels import CHANNELS, ChannelError, Inbound
from agentx.container import Container
from agentx.core.errors import AppError, NotFound
import secrets as secrets_mod

from agentx.channels.zalo import site_code
from agentx.channels.zalo_personal import GROUPS, LOGINS as ZALO_LOGINS, PRIVATE_ONLY

from agentx.services.customers import DEFAULT_BOT, bot_config

router = APIRouter(prefix="/api/inbox", tags=["inbox"], dependencies=[Depends(current_user)])
public = APIRouter(prefix="/api/public", tags=["public"])
STATIC = Path(__file__).resolve().parents[2] / "static"


# ---- settings and catalog ----------------------------------------------------------------------
def public_url(c: Container) -> str:
    return (c.settings.get("inbox.public_url") or "").strip().rstrip("/")


@router.get("/channels")
def channel_catalog(c: Container = Depends(get_container)):
    return {"channels": [ch.describe() for ch in CHANNELS.values()], "public_url": public_url(c),
            "default_bot": DEFAULT_BOT}


class SettingsBody(BaseModel):
    public_url: str = ""


@router.put("/settings")
def save_settings(body: SettingsBody, c: Container = Depends(get_container)):
    url = body.public_url.strip().rstrip("/")
    if url and not re.match(r"^https?://[^\s/]+", url):
        raise AppError("Địa chỉ phải bắt đầu bằng https://")
    c.settings.set("inbox.public_url", url)
    return {"public_url": url}


# ---- bots --------------------------------------------------------------------------------------
class BotBody(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    brain: str = ""
    agent: str = ""
    enabled: bool = False
    config: dict[str, Any] = {}


@router.get("/bots")
def list_bots(c: Container = Depends(get_container)):
    return [{**b, "config": bot_config(b["config"])} for b in c.customers.bots()]


@router.post("/bots")
def create_bot(body: BotBody, c: Container = Depends(get_container)):
    return _save_bot(None, body, c)


@router.put("/bots/{bid}")
def update_bot(bid: int, body: BotBody, c: Container = Depends(get_container)):
    if not c.customers.bot(bid):
        raise NotFound("Không tìm thấy chatbot")
    return _save_bot(bid, body, c)


def _save_bot(bid: int | None, body: BotBody, c: Container) -> dict[str, Any]:
    brain = body.brain or c.settings.get("active_brain")
    if brain not in c.brains.names():
        raise AppError("Bộ não không tồn tại")
    bot = c.customers.save_bot(bid, body.name.strip(), brain, body.agent.strip(), body.enabled, bot_config(body.config))
    c.customer_bots.changed()
    return {**bot, "config": bot_config(bot["config"])}


class Toggle(BaseModel):
    enabled: bool


@router.post("/bots/{bid}/enabled")
def toggle_bot(bid: int, body: Toggle, c: Container = Depends(get_container)):
    if not c.customers.bot(bid):
        raise NotFound("Không tìm thấy chatbot")
    c.customers.set_bot_enabled(bid, body.enabled)
    c.customer_bots.changed()
    return {"ok": True}


@router.delete("/bots/{bid}")
def delete_bot(bid: int, c: Container = Depends(get_container)):
    c.customers.delete_bot(bid)
    c.customer_bots.changed()
    return {"ok": True}


class TryBody(BaseModel):
    messages: list[dict[str, str]]


@router.post("/bots/{bid}/try")
async def try_bot(bid: int, body: TryBody, c: Container = Depends(get_container)):
    return await c.customer_bots.try_bot(bid, body.messages)


# ---- channel accounts --------------------------------------------------------------------------
class AccountBody(BaseModel):
    channel: str = ""
    name: str = Field("", max_length=80)
    bot_id: int | None = None
    enabled: bool = True
    secrets: dict[str, str] = {}
    config: dict[str, Any] = {}


def _account_view(acc: dict[str, Any], c: Container) -> dict[str, Any]:
    ch = CHANNELS.get(acc["channel"])
    out = {**acc, "status": c.customer_bots.account_status(acc)}
    base = public_url(c)
    if ch and ch.kind == "webhook":
        if ch.id == "api" and not base:  # your own software usually runs on this computer
            base = f"http://127.0.0.1:{c.config.port}"
        out["webhook_url"] = f"{base}/api/public/ch/{acc['hook_key']}" if base else ""
    if ch and ch.kind == "web":
        out["chat_url"] = f"/api/public/web/{acc['hook_key']}"
    out.pop("hook_key", None) if ch and ch.kind == "listen" else None
    return out


@router.get("/accounts")
def list_accounts(c: Container = Depends(get_container)):
    return [_account_view(a, c) for a in c.customers.accounts()]


async def _verify(channel: str, secrets: dict[str, str], config: dict[str, Any], c: Container) -> dict[str, Any]:
    ch = CHANNELS[channel]
    missing = [f.label for f in ch.fields if f.required and not f.options and not secrets.get(f.key)]
    if missing:
        raise AppError("Còn thiếu: " + ", ".join(missing))
    if channel == "telegram" and secrets.get("token") and \
            secrets["token"] == (c.settings.get("channels.telegram") or {}).get("token"):
        raise AppError("Token này đang dùng cho kênh Telegram của chính bạn. Tạo một bot riêng cho khách với @BotFather.")
    try:
        facts = await ch.verify(secrets, config)
    except ChannelError as exc:
        raise AppError(f"{ch.name} báo lỗi: {exc}") from exc
    return {**facts, "verified": True, "verified_at": time.time()}


def _clean(channel: str, config: dict[str, Any]) -> None:
    """Zalo's domain check code may be pasted as a file name or a meta tag: keep only the code."""
    if channel == "zalo_oa" and config.get("site_code"):
        code = site_code(config["site_code"])
        if not code:
            raise AppError("Mã xác thực tên miền không đúng dạng: dán tên file zalo_verifier….html hoặc thẻ meta Zalo đưa")
        config["site_code"] = code


def _split(channel: str, body: AccountBody) -> tuple[dict[str, str], dict[str, Any]]:
    """Fields marked not-secret (App ID, cloud…) live in config so the form can show them back."""
    ch = CHANNELS[channel]
    plain = {f.key for f in ch.fields if not f.secret}
    hidden = {f.key for f in ch.fields if f.secret}
    values = {k: str(v).strip() for k, v in {**body.config, **body.secrets}.items()}
    secrets = {k: v for k, v in values.items() if k in hidden}
    config = {k: v for k, v in values.items() if k in plain | {"greeting"}}
    return secrets, config


@router.post("/accounts")
async def create_account(body: AccountBody, c: Container = Depends(get_container)):
    if body.channel not in CHANNELS:
        raise AppError("Kênh không hỗ trợ")
    if body.bot_id and not c.customers.bot(body.bot_id):
        raise AppError("Chatbot không tồn tại")
    secrets, config = _split(body.channel, body)
    _clean(body.channel, config)
    facts = await _verify(body.channel, {**config, **secrets}, config, c)
    secrets.update(facts.pop("secrets", None) or {})  # tokens the check already rotated (Zalo OA)
    if CHANNELS[body.channel].kind == "webhook":
        config["verify_token"] = secrets_mod.token_hex(16)  # letters and digits only: WeChat refuses anything else
    name = body.name.strip() or facts.get("display") or CHANNELS[body.channel].name
    acc = c.customers.create_account(body.channel, name, body.bot_id, secrets, {**config, **facts})
    if not body.enabled:
        c.customers.update_account(acc["id"], enabled=False)
    c.customer_bots.changed()
    return _account_view(c.customers.account(acc["id"]), c)


@router.put("/accounts/{aid}")
async def update_account(aid: int, body: AccountBody, c: Container = Depends(get_container)):
    acc = c.customers.account(aid, secrets=True)
    if not acc:
        raise NotFound("Không tìm thấy kênh")
    if body.bot_id and not c.customers.bot(body.bot_id):
        raise AppError("Chatbot không tồn tại")
    secrets, config = _split(acc["channel"], body)
    _clean(acc["channel"], config)
    fresh = {k: v for k, v in secrets.items() if v and "…" not in v and v != "••••"}
    if fresh or any(acc["config"].get(k) != v for k, v in config.items() if k not in ("title", "color", "greeting", "site_code")):
        merged = {**acc["config"], **config}
        facts = await _verify(acc["channel"], {**merged, **acc["secrets"], **fresh}, merged, c)
        fresh.update(facts.pop("secrets", None) or {})
        config.update(facts)
    c.customers.update_account(aid, name=body.name.strip() or acc["name"], bot_id=body.bot_id, enabled=body.enabled,
                               secrets=fresh, config=config)
    c.customer_bots.changed()
    return _account_view(c.customers.account(aid), c)


@router.post("/accounts/{aid}/verify")
async def verify_account(aid: int, c: Container = Depends(get_container)):
    acc = c.customers.account(aid, secrets=True)
    if not acc:
        raise NotFound("Không tìm thấy kênh")
    try:
        facts = await _verify(acc["channel"], {**acc["config"], **acc["secrets"]}, acc["config"], c)
    except AppError as exc:
        c.customers.update_account(aid, config={"verified": False, "verify_error": exc.message})
        return {"ok": False, "error": exc.message}
    rotated = facts.pop("secrets", None)
    c.customers.update_account(aid, config={**facts, "verify_error": ""}, secrets=rotated)
    return {"ok": True, **facts}


# ---- personal Zalo: QR login ------------------------------------------------------------------
class ZaloLoginBody(BaseModel):
    bot_id: int | None = None
    name: str = Field("", max_length=80)
    account_id: int | None = None  # log an existing channel in again
    reply_scope: str = ""


REPLY_SCOPES = (PRIVATE_ONLY, GROUPS)


@router.post("/zalo-personal/login")
async def zalo_login(body: ZaloLoginBody, c: Container = Depends(get_container)):
    if body.bot_id and not c.customers.bot(body.bot_id):
        raise AppError("Chatbot không tồn tại")

    def on_ok(res: dict[str, Any]) -> int:
        secrets = {"session": json.dumps(res["session"], ensure_ascii=False)}
        config = {"uid": res["uid"], "display": res["name"], "verified": True, "verified_at": time.time(), "verify_error": ""}
        same = next((a for a in c.customers.accounts() if a["channel"] == "zalo_personal"
                     and (a["id"] == body.account_id or (res["uid"] and a["config"].get("uid") == res["uid"]))), None)
        if same:  # the same Zalo account again: refresh its session instead of making a second channel
            c.customers.update_account(same["id"], secrets=secrets, config=config)
            aid = same["id"]
        else:
            acc = c.customers.create_account("zalo_personal", body.name.strip() or res["name"] or "Zalo cá nhân", body.bot_id,
                                             secrets, {**config, "reply_scope": body.reply_scope if body.reply_scope in REPLY_SCOPES else PRIVATE_ONLY})
            aid = acc["id"]
        c.customer_bots.changed()
        return aid

    return {"sid": ZALO_LOGINS.start(on_ok)}


@router.get("/zalo-personal/login/{sid}")
def zalo_login_status(sid: str):
    status = ZALO_LOGINS.status(sid)
    if not status:
        raise NotFound("Phiên đăng nhập đã hết hạn")
    return status


@router.delete("/zalo-personal/login/{sid}")
def zalo_login_cancel(sid: str):
    ZALO_LOGINS.cancel(sid)
    return {"ok": True}


@router.delete("/accounts/{aid}")
def delete_account(aid: int, c: Container = Depends(get_container)):
    c.customers.delete_account(aid)
    c.customer_bots.changed()
    return {"ok": True}


# ---- numbers -----------------------------------------------------------------------------------
@router.get("/stats")
def inbox_stats(days: int = 7, c: Container = Depends(get_container)):
    """Messages per channel, how fast customers got an answer, how much the bot handled alone."""
    from agentx.services import inbox_stats as stats
    from agentx.services.owner import machine_offset_min
    skip = {(int(ct["account_id"]), str(ct["chat_id"])) for ct in c.owner.contacts()}
    return stats.compute(c.db, max(1, min(days, 90)), skip=skip, tz_offset_min=machine_offset_min())


# ---- conversations -----------------------------------------------------------------------------
@router.get("/conversations")
def list_conversations(status: str = "", q: str = "", account: int | None = None, customer: int | None = None,
                       unread: bool = False, c: Container = Depends(get_container)):
    rows = c.customers.conversations(status, q.strip(), account, customer, unread)
    for r in rows:
        r["typing"] = r["id"] in c.customer_bots.typing
        r["is_owner"] = c.owner.is_owner(r["account_id"], r["external_chat_id"])
    return {"items": rows, "counts": c.customers.counts()}


def _conv_or_404(vid: int, c: Container) -> dict[str, Any]:
    conv = c.customers.conversation(vid)
    if not conv:
        raise NotFound("Không tìm thấy cuộc trò chuyện")
    return conv


@router.get("/conversations/{vid}")
def get_conversation(vid: int, c: Container = Depends(get_container)):
    conv = _conv_or_404(vid, c)
    ch = CHANNELS.get(conv["channel"])
    window = ch.window_hours if ch else 0
    return {**conv, "typing": vid in c.customer_bots.typing, "messages": c.customers.messages(vid),
            "is_owner": c.owner.is_owner(conv["account_id"], conv["external_chat_id"]),
            "customer": c.customers.customer(conv["customer_id"]),
            "window_closes_at": conv["last_customer_at"] + window * 3600 if window and conv["last_customer_at"] else None}


class TextBody(BaseModel):
    text: str = Field(min_length=1, max_length=8000)


@router.post("/conversations/{vid}/reply")
async def reply(vid: int, body: TextBody, c: Container = Depends(get_container)):
    return await c.customer_bots.reply(vid, body.text)


class DraftBody(BaseModel):
    text: str | None = None


@router.post("/conversations/{vid}/draft/send")
async def send_draft(vid: int, body: DraftBody, c: Container = Depends(get_container)):
    return await c.customer_bots.send_draft(vid, body.text)


@router.post("/conversations/{vid}/draft/discard")
def discard_draft(vid: int, c: Container = Depends(get_container)):
    return c.customer_bots.discard_draft(vid)


class WriteBody(BaseModel):
    instruction: str = Field("", max_length=2000)


@router.post("/conversations/{vid}/draft/write")
async def write_draft(vid: int, body: WriteBody, c: Container = Depends(get_container)):
    return await c.customer_bots.write_draft(vid, body.instruction)


class ModeBody(BaseModel):
    mode: str


@router.post("/conversations/{vid}/mode")
async def set_mode(vid: int, body: ModeBody, c: Container = Depends(get_container)):
    return c.customer_bots.set_mode(vid, body.mode)


class StatusBody(BaseModel):
    status: str


@router.post("/conversations/{vid}/status")
def set_status(vid: int, body: StatusBody, c: Container = Depends(get_container)):
    return c.customer_bots.set_status(vid, body.status)


@router.post("/conversations/{vid}/read")
def mark_read(vid: int, c: Container = Depends(get_container)):
    _conv_or_404(vid, c)
    c.customers.update_conversation(vid, unread=0)
    c.customer_bots.changed(vid)
    return {"ok": True}


class NoteBody(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


@router.post("/conversations/{vid}/notes")
def add_note(vid: int, body: NoteBody, c: Container = Depends(get_container)):
    """An internal note in the thread: never sent, but the bot reads the conversation note field."""
    _conv_or_404(vid, c)
    mid = c.customers.add_message(vid, "note", body.text.strip())
    c.customer_bots.changed(vid)
    return {"id": mid}


class ConvNoteBody(BaseModel):
    note: str = Field("", max_length=4000)


@router.put("/conversations/{vid}/note")
def set_conv_note(vid: int, body: ConvNoteBody, c: Container = Depends(get_container)):
    _conv_or_404(vid, c)
    c.customers.update_conversation(vid, note=body.note.strip())
    return {"ok": True}


@router.delete("/conversations/{vid}")
def delete_conversation(vid: int, c: Container = Depends(get_container)):
    c.customers.delete_conversation(vid)
    c.customer_bots.changed(vid)
    return {"ok": True}


@router.get("/stats")
def stats(days: int = 30, c: Container = Depends(get_container)):
    return c.customers.stats(days)


# ---- customers ---------------------------------------------------------------------------------
@router.get("/customers")
def list_customers(q: str = "", c: Container = Depends(get_container)):
    return c.customers.customers(q.strip())


@router.get("/customers/{cid}")
def get_customer(cid: int, c: Container = Depends(get_container)):
    cust = c.customers.customer(cid)
    if not cust:
        raise NotFound("Không tìm thấy khách")
    return {**cust, "conversations": c.customers.conversations(customer_id=cid)}


class CustomerBody(BaseModel):
    name: str | None = Field(None, max_length=120)
    phone: str | None = Field(None, max_length=40)
    email: str | None = Field(None, max_length=200)
    tags: list[str] | None = None
    note: str | None = Field(None, max_length=8000)


@router.patch("/customers/{cid}")
def update_customer(cid: int, body: CustomerBody, c: Container = Depends(get_container)):
    if not c.customers.customer(cid):
        raise NotFound("Không tìm thấy khách")
    fields = body.model_dump(exclude_unset=True)
    if "tags" in fields:
        fields["tags"] = sorted({t.strip()[:40] for t in fields["tags"] or [] if t.strip()})
    out = c.customers.update_customer(cid, **fields)
    c.customer_bots.changed()
    return out


class MergeBody(BaseModel):
    other: int


@router.post("/customers/{cid}/merge")
def merge_customer(cid: int, body: MergeBody, c: Container = Depends(get_container)):
    if cid == body.other or not c.customers.customer(cid) or not c.customers.customer(body.other):
        raise AppError("Chọn hai khách khác nhau")
    out = c.customers.merge_customers(cid, body.other)
    for conv in c.customers.conversations(customer_id=cid):
        if conv["meta"].get("merge_hint") in (cid, body.other):
            c.customers.update_conversation(conv["id"], meta={k: v for k, v in conv["meta"].items() if k != "merge_hint"})
    c.customer_bots.changed()
    return out


@router.post("/customers/{cid}/profile")
async def refresh_profile(cid: int, c: Container = Depends(get_container)):
    out = await c.customer_bots.update_profile(cid)
    if not out:
        raise NotFound("Không tìm thấy khách")
    return out


@router.delete("/customers/{cid}")
def delete_customer(cid: int, c: Container = Depends(get_container)):
    """Erase a customer and every conversation with them (a customer asked to be forgotten)."""
    for conv in c.customers.conversations(customer_id=cid, limit=10_000):
        c.customers.delete_conversation(conv["id"])
    c.customers.db.execute("DELETE FROM customers WHERE id=?", (cid,))
    c.customer_bots.changed()
    return {"ok": True}


# ---- public: platform webhooks -----------------------------------------------------------------
@public.api_route("/ch/{key}", methods=["GET", "POST"], include_in_schema=False)
async def channel_webhook(key: str, request: Request, c: Container = Depends(get_container)):
    acc = c.customers.account_by_key(key)
    ch = CHANNELS.get(acc["channel"]) if acc else None
    if not acc or not ch or ch.kind != "webhook":
        return PlainTextResponse("not found", status_code=404)
    body = await request.body()
    if len(body) > 1_000_000:
        return PlainTextResponse("too large", status_code=413)

    async def emit(ev: Inbound) -> None:
        if acc["enabled"]:
            await c.customer_bots.receive(acc, ev)

    try:
        code, out = await ch.webhook(acc, request.method, {k.lower(): v for k, v in request.headers.items()},
                                     dict(request.query_params), body, emit)
    except (ValueError, KeyError) as exc:
        return PlainTextResponse(f"bad payload: {exc}", status_code=400)
    return JSONResponse(out, status_code=code) if isinstance(out, dict) else PlainTextResponse(out, status_code=code)


# ---- public: website chat ----------------------------------------------------------------------
VISITOR = re.compile(r"^[A-Za-z0-9_-]{16,64}$")
_hits: dict[str, deque] = defaultdict(deque)


def _limited(key: str, per_minute: int) -> bool:
    now = time.time()
    q = _hits[key]
    while q and q[0] < now - 60:
        q.popleft()
    if len(q) >= per_minute:
        return True
    q.append(now)
    if len(_hits) > 5000:
        _hits.pop(next(iter(_hits)))
    return False


def _web_account(key: str, c: Container) -> dict[str, Any]:
    acc = c.customers.account_by_key(key)
    if not acc or acc["channel"] != "web" or not acc["enabled"]:
        raise NotFound("Khung chat không tồn tại hoặc đã tắt")
    return acc


def _cors(resp: Response) -> Response:
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Cache-Control"] = "no-store"
    return resp


@public.get("/web/{key}/config")
def web_config(key: str, c: Container = Depends(get_container)):
    acc = _web_account(key, c)
    bot = c.customers.bot(acc["bot_id"])
    conf = bot_config(bot["config"]) if bot else {}
    return _cors(JSONResponse({"title": acc["config"].get("title") or (bot["name"] if bot else acc["name"]), "color": acc["config"].get("color") or "#4680FF",
                               "greeting": acc["config"].get("greeting") or conf.get("greeting") or "",
                               "online": bool(bot and bot["enabled"])}))


@public.get("/web/{key}/messages")
def web_messages(key: str, v: str, after: int = 0, c: Container = Depends(get_container)):
    acc = _web_account(key, c)
    if not VISITOR.match(v):
        raise AppError("Mã khách không hợp lệ")
    conv = c.customers.conversation_for(acc["id"], v)
    rows = []
    if conv:
        rows = [{"id": m["id"], "from": "me" if m["sender"] == "customer" else "them", "text": m["text"],
                 "at": m["created_at"]}
                for m in c.customers.messages(conv["id"], after=after)
                if m["sender"] in ("customer", "ai", "human") and m["status"] == "ok"]
    return _cors(JSONResponse({"messages": rows, "typing": bool(conv and conv["id"] in c.customer_bots.typing)}))


@public.post("/web/{key}/messages")
async def web_send(key: str, request: Request, c: Container = Depends(get_container)):
    acc = _web_account(key, c)
    try:  # sent as text/plain so browsers skip the CORS preflight
        data = json.loads((await request.body())[:20000] or b"{}")
    except ValueError:
        raise AppError("Dữ liệu không hợp lệ")
    visitor, text = str(data.get("visitor", "")), str(data.get("text", "")).strip()[:4000]
    if not VISITOR.match(visitor) or not text:
        raise AppError("Thiếu nội dung")
    ip = request.client.host if request.client else "?"
    if _limited(f"v:{key}:{visitor}", 12) or _limited(f"ip:{ip}", 40):
        return _cors(JSONResponse({"detail": "Bạn nhắn nhanh quá, đợi một chút nhé."}, status_code=429))
    name = str(data.get("name", "")).strip()[:80] or f"Khách web {visitor[:4]}"
    await c.customer_bots.receive(acc, Inbound(visitor, visitor, text, name, f"w{int(time.time() * 1000)}{visitor[:6]}",
                                               title=acc["config"].get("title") or "Website"))
    return _cors(JSONResponse({"ok": True}))


@public.get("/web/{key}", response_class=HTMLResponse, include_in_schema=False)
def web_page(key: str, c: Container = Depends(get_container)):
    _web_account(key, c)
    html = (STATIC / "webchat.html").read_text(encoding="utf-8").replace("__KEY__", key)
    return HTMLResponse(html, headers={"Cache-Control": "no-store"})


@public.get("/widget.js", include_in_schema=False)
def widget_js():
    return Response((STATIC / "widget.js").read_text(encoding="utf-8"), media_type="application/javascript",
                    headers={"Access-Control-Allow-Origin": "*", "Cache-Control": "max-age=300"})
