"""Models, settings, tools, connections, channels, usage, inbox, live events, terminal, overview."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import os
import secrets
import time
from urllib.parse import quote, urlencode
from typing import Any

import httpx
from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from agentx.api.deps import current_user, get_container
from agentx.api.sse import sse
from agentx.container import Container
from agentx.core.errors import AppError, NotFound
from agentx.engines import cli_login
from agentx.engines.base import EngineError, Message
from agentx.engines.providers import BY_ID, PROVIDERS, build_engine, provider_status
from agentx.services.connections import CATALOG
from agentx.services import model_catalog, routing
from agentx.services.telegram import tg_call

router = APIRouter(prefix="/api", tags=["system"], dependencies=[Depends(current_user)])

PUBLIC_SETTINGS = {"assistant_name", "language", "tasks.auto_dispatch", "learning.auto", "chat.suggest_next"}


class ProviderConf(BaseModel):
    api_key: str | None = None
    base_url: str | None = None
    models: list[str] | None = None


class ModelChoice(BaseModel):
    provider: str
    model: str = ""


class SettingsPatch(BaseModel):
    values: dict[str, Any]


class ToggleBody(BaseModel):
    enabled: bool


class ConnectBody(BaseModel):
    template: str
    name: str = ""
    url: str = ""
    secret: str = ""
    perm: str = Field("readonly", pattern="^(readonly|safe|full)$")
    client_id: str = ""
    client_secret: str = ""


class ConnPatch(BaseModel):
    name: str | None = None
    perm: str | None = Field(None, pattern="^(readonly|safe|full)$")
    enabled: bool | None = None


class TelegramBody(BaseModel):
    token: str | None = None
    allowed_chat_ids: list[str] = []
    enabled: bool = False


class CommandBody(BaseModel):
    command: str = Field(min_length=1, max_length=4000)
    cwd: str = ""


# ---- overview --------------------------------------------------------------------------------
@router.get("/overview")
def overview(c: Container = Depends(get_container)):
    brain = c.brains.get(c.settings.get("active_brain"))
    main = c.settings.get("model.main")
    return {
        "assistant_name": c.settings.get("assistant_name"),
        "brain": {"name": brain.name, **brain.stats()},
        "chat": c.chat.stats(),
        "tasks": c.tasks.counts(),
        "schedules": len(c.schedules.list()),
        "usage": c.usage.totals(),
        "usage_by_day": c.usage.by_day(14),
        "model": main,
        "model_name": BY_ID.get(main["provider"]).name if main["provider"] in BY_ID else main["provider"],
        "recent_sessions": c.chat.list_sessions(6),
        "recent_tasks": c.tasks.list()[:6],
        "inbox_unread": c.inbox.unread(),
        "connections": len(c.connections.list()),
        "tools": len(c.tools.all()),
    }


# ---- models ----------------------------------------------------------------------------------
def _statuses(c: Container) -> list[dict[str, Any]]:
    conf, listed = c.settings.get("providers") or {}, model_catalog.catalog(c.settings)
    return [provider_status(p, conf.get(p.id, {}), listed.get(p.id)) for p in PROVIDERS]


def _status(c: Container, pid: str) -> dict[str, Any]:
    return next(p for p in _statuses(c) if p["id"] == pid)


@router.get("/models")
async def models(c: Container = Depends(get_container)):
    providers = await asyncio.to_thread(_statuses, c)  # the CLI checks start a process
    model_catalog.refresh_stale(c.settings, {p["id"]: p["ready"] for p in providers})
    return {"providers": providers, "main": c.settings.get("model.main"), "background": c.settings.get("model.background"),
            "routing": routing.clean(c.settings.get("model.routing"))}


@router.post("/models/providers/{pid}/refresh")
async def refresh_models(pid: str, c: Container = Depends(get_container)):
    """Ask the provider for its newest models now."""
    if pid not in BY_ID:
        raise NotFound("Không có nhà cung cấp này")
    await model_catalog.refresh(c.settings, pid)
    return await asyncio.to_thread(_status, c, pid)


@router.put("/models/providers/{pid}")
async def save_provider(pid: str, body: ProviderConf, c: Container = Depends(get_container)):
    if pid not in BY_ID:
        raise NotFound("Không có nhà cung cấp này")
    conf = c.settings.get("providers") or {}
    current = conf.get(pid, {})
    for k, v in body.model_dump(exclude_none=True).items():
        if k == "api_key" and "…" in v:  # masked value sent back unchanged
            continue
        current[k] = v
    conf[pid] = current
    c.settings.set("providers", conf)
    # asking for the model list also tells at once whether the provider accepts the key
    await model_catalog.refresh(c.settings, pid)
    return await asyncio.to_thread(_status, c, pid)


def _login(pid: str, account: str, c: Container):
    pdef = BY_ID.get(pid)
    if not pdef or pdef.kind != "cli":
        raise NotFound("Nhà cung cấp này không đăng nhập bằng CLI")
    if account and account != "main" and account not in {a["id"] for a in c.plan_accounts.accounts(pid)}:
        raise NotFound("Không tìm thấy tài khoản")
    return cli_login.login_for(pdef.binary, c.plan_accounts.home(pdef.binary, account or "main"))


class LoginCode(BaseModel):
    code: str = Field(min_length=1, max_length=4000)


@router.post("/models/providers/{pid}/login")
def start_login(pid: str, account: str = "", c: Container = Depends(get_container)):
    """Run the CLI's own sign-in: it opens the vendor's page in the browser of this computer."""
    return _login(pid, account, c).start()


@router.get("/models/providers/{pid}/login")
def login_state(pid: str, account: str = "", c: Container = Depends(get_container)):
    return _login(pid, account, c).state()


@router.post("/models/providers/{pid}/login/code")
def login_code(pid: str, body: LoginCode, account: str = "", c: Container = Depends(get_container)):
    return _login(pid, account, c).code(body.code)


@router.delete("/models/providers/{pid}/login")
def cancel_login(pid: str, account: str = "", c: Container = Depends(get_container)):
    _login(pid, account, c).stop()
    return {"state": "idle"}


# ---- more plan accounts for a CLI ----------------------------------------------------------------
class AccountBody(BaseModel):
    name: str = Field(min_length=1, max_length=40)


@router.get("/models/providers/{pid}/accounts")
async def plan_accounts(pid: str, c: Container = Depends(get_container)):
    """Every plan account of this CLI with its sign-in state; the CLI checks start a process, so off the loop."""
    return await asyncio.to_thread(c.plan_accounts.with_status, pid)


@router.post("/models/providers/{pid}/accounts")
def add_plan_account(pid: str, body: AccountBody, c: Container = Depends(get_container)):
    return c.plan_accounts.add(pid, body.name)


@router.delete("/models/providers/{pid}/accounts/{aid}")
def remove_plan_account(pid: str, aid: str, c: Container = Depends(get_container)):
    _login(pid, aid, c).stop()
    c.plan_accounts.remove(pid, aid)
    return {"ok": True}


class OAuthStart(BaseModel):
    origin: str = Field(pattern=r"^https?://[^/\s]+$")


_OPENROUTER: dict[str, tuple[float, str]] = {}  # state -> (started, code_verifier)


@router.post("/models/openrouter/login")
def openrouter_login(body: OAuthStart):
    """OpenRouter sign-in (OAuth PKCE): the owner approves on openrouter.ai and AgentX receives a key for itself,
    no copying. ``origin`` is the address the browser uses for AgentX, so the callback comes back to the same tab."""
    for k in [k for k, (at, _) in _OPENROUTER.items() if time.time() - at > 900]:
        _OPENROUTER.pop(k, None)
    verifier, state = secrets.token_urlsafe(48), secrets.token_urlsafe(16)
    _OPENROUTER[state] = (time.time(), verifier)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    callback = f"{body.origin}/api/models/openrouter/callback"
    query = urlencode({"callback_url": callback, "code_challenge": challenge, "code_challenge_method": "S256",
                       "state": state, "key_label": "AgentX"})
    return {"url": f"https://openrouter.ai/auth?{query}"}


@router.get("/models/openrouter/callback", include_in_schema=False)
async def openrouter_callback(code: str = "", state: str = "", c: Container = Depends(get_container)):
    started = _OPENROUTER.pop(state, None)
    if not code or not started:
        return RedirectResponse("/models?openrouter=" + quote("Phiên đăng nhập không hợp lệ hoặc đã hết hạn. Thử lại."))
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            r = await client.post("https://openrouter.ai/api/v1/auth/keys",
                                  json={"code": code, "code_verifier": started[1], "code_challenge_method": "S256"})
        key = r.json().get("key") if r.status_code < 400 else None
    except (httpx.HTTPError, ValueError):
        key = None
    if not key:
        return RedirectResponse("/models?openrouter=" + quote("OpenRouter không cấp key. Thử đăng nhập lại."))
    conf = c.settings.get("providers") or {}
    conf["openrouter"] = {**conf.get("openrouter", {}), "api_key": key}
    c.settings.set("providers", conf)
    await model_catalog.refresh(c.settings, "openrouter")
    return RedirectResponse("/models?openrouter=ok")


@router.delete("/models/providers/{pid}")
def forget_provider(pid: str, c: Container = Depends(get_container)):
    conf = c.settings.get("providers") or {}
    conf.pop(pid, None)
    c.settings.set("providers", conf)
    model_catalog.forget(c.settings, pid)
    return {"ok": True}


@router.put("/models/main")
def set_main(body: ModelChoice, c: Container = Depends(get_container)):
    if body.provider not in BY_ID:
        raise NotFound("Không có nhà cung cấp này")
    c.settings.set("model.main", body.model_dump())
    return body


@router.put("/models/background")
def set_background(body: ModelChoice, c: Container = Depends(get_container)):
    if body.provider not in BY_ID:
        raise NotFound("Không có nhà cung cấp này")
    c.settings.set("model.background", body.model_dump())
    return body


class RoutingBody(BaseModel):
    enabled: bool = False
    fast: str = Field(default="", max_length=200)
    deep: str = Field(default="", max_length=200)


class RouteTry(BaseModel):
    text: str = Field(min_length=1, max_length=8000)


def _check_spec(spec: str) -> None:
    if spec and spec.split(":", 1)[0] not in BY_ID:
        raise AppError(f"Không có nhà cung cấp: {spec.split(':', 1)[0]}")


@router.put("/models/routing")
def set_routing(body: RoutingBody, c: Container = Depends(get_container)):
    _check_spec(body.fast)
    _check_spec(body.deep)
    conf = routing.clean(body.model_dump())
    c.settings.set("model.routing", conf)
    return conf


@router.post("/models/routing/try")
def try_routing(body: RouteTry, c: Container = Depends(get_container)):
    """Which tier and model a message would get, without sending it."""
    tier = routing.classify(body.text)
    spec = routing.pick(c.settings.get("model.routing"), tier)
    main = c.settings.get("model.main")
    return {"tier": tier, "model": spec or f"{main['provider']}:{main.get('model', '')}"}


@router.post("/models/test")
async def test_model(body: ModelChoice, c: Container = Depends(get_container)):
    started = time.time()
    try:
        engine = build_engine(body.provider, body.model, c.settings.get("providers") or {})
        text = ""
        if engine.agentic:
            from agentx.engines.base import AgenticRequest
            async for ev in engine.run(AgenticRequest("Reply with the single word: pong", "Be terse.",
                                                      str(c.config.data_dir))):
                if ev["type"] == "text":
                    text += ev["text"]
        else:
            async for ev in engine.step("Be terse.", [Message("user", "Reply with the single word: pong")], []):
                if ev["type"] == "text":
                    text += ev["text"]
        return {"ok": True, "reply": text.strip()[:200], "ms": int((time.time() - started) * 1000)}
    except (EngineError, Exception) as exc:
        return {"ok": False, "error": str(exc)[:400]}


# ---- settings --------------------------------------------------------------------------------
@router.get("/settings")
def get_settings(c: Container = Depends(get_container)):
    return c.settings.all_public()


@router.patch("/settings")
def patch_settings(body: SettingsPatch, c: Container = Depends(get_container)):
    for k, v in body.values.items():
        if k not in PUBLIC_SETTINGS:
            raise AppError(f"Không đổi được cài đặt '{k}' ở đây")
        c.settings.set(k, v)
    return c.settings.all_public()


# ---- tools (plugins) -------------------------------------------------------------------------
@router.get("/tools")
def tools(c: Container = Depends(get_container)):
    off = set(c.settings.get("tools.disabled") or [])
    return [{"name": t.name, "description": t.description, "summary": t.summary or t.description,
             "level": t.level, "group": t.group,
             "enabled": t.name not in off, "parameters": t.parameters} for t in c.tools.all()]


@router.put("/tools/{name}/enabled")
def toggle_tool(name: str, body: ToggleBody, c: Container = Depends(get_container)):
    off = set(c.settings.get("tools.disabled") or [])
    (off.discard if body.enabled else off.add)(name)
    c.settings.set("tools.disabled", sorted(off))
    return {"name": name, "enabled": body.enabled}


# ---- push notifications to browsers and phones ----------------------------------------------------
class PushSub(BaseModel):
    endpoint: str = Field(min_length=10, max_length=2000)
    p256dh: str = Field(min_length=10, max_length=200)
    auth: str = Field(min_length=8, max_length=100)
    name: str = Field("", max_length=60)


@router.get("/push")
def push_info(c: Container = Depends(get_container)):
    return {"public_key": c.webpush.public_key(), "devices": c.webpush.devices()}


@router.post("/push/subscribe")
def push_subscribe(body: PushSub, c: Container = Depends(get_container)):
    return c.webpush.subscribe(body.endpoint, body.p256dh, body.auth, body.name)


@router.delete("/push/{sid}")
def push_remove(sid: str, c: Container = Depends(get_container)):
    c.webpush.remove(sid)
    return {"ok": True}


@router.post("/push/test")
async def push_test(c: Container = Depends(get_container)):
    n = await c.webpush.send_all("AgentX", "Thông báo đẩy đã hoạt động trên thiết bị này.", "/channels")
    if not n:
        raise AppError("Chưa gửi được tới thiết bị nào. Bật thông báo trên trình duyệt trước.")
    return {"sent": n}


@router.get("/plugins")
def plugins(c: Container = Depends(get_container)):
    return c.plugins.list()


@router.put("/plugins/{name}/enabled")
def toggle_plugin(name: str, body: ToggleBody, c: Container = Depends(get_container)):
    return c.plugins.set_enabled(name, body.enabled)


@router.post("/plugins/reload")
def reload_plugins(c: Container = Depends(get_container)):
    c.plugins.reload()
    return c.plugins.list()


@router.get("/audit")
def audit(c: Container = Depends(get_container)):
    return c.audit.recent(200)


# ---- connections -----------------------------------------------------------------------------
@router.get("/connections/catalog")
def catalog():
    return CATALOG


@router.get("/connections")
def connections(c: Container = Depends(get_container)):
    return c.connections.list()


@router.post("/connections")
async def connect(body: ConnectBody, c: Container = Depends(get_container)):
    return await c.connection_service.connect(body.template, body.name, body.url, body.secret, body.perm,
                                              body.client_id, body.client_secret)


class ConnKey(BaseModel):
    url: str = ""
    secret: str = ""


@router.put("/connections/{cid}/key")
async def connection_key(cid: int, body: ConnKey, c: Container = Depends(get_container)):
    return await c.connection_service.set_key(cid, body.url, body.secret)


@router.post("/connections/{cid}/login")
async def connection_login(cid: int, body: OAuthStart, c: Container = Depends(get_container)):
    """Sign in on the service's own page (MCP OAuth). ``origin`` is the address the browser uses for AgentX."""
    return {"url": await c.connection_service.login_url(cid, body.origin)}


@router.get("/connections/oauth/callback", include_in_schema=False)
async def connection_callback(code: str = "", state: str = "", error: str = "", error_description: str = "",
                              c: Container = Depends(get_container)):
    if error:
        return RedirectResponse("/connections?login=" + quote(f"Đăng nhập không thành công: {error_description or error}"))
    try:
        conn = await c.connection_service.login_done(state, code)
    except AppError as exc:
        return RedirectResponse("/connections?login=" + quote(exc.message))
    ok = conn["status"].startswith("ok")
    msg = "ok" if ok else f"Đã đăng nhập nhưng chưa gọi được: {conn['status']}"
    return RedirectResponse("/connections?login=" + quote(msg))


@router.post("/connections/{cid}/refresh")
async def refresh(cid: int, c: Container = Depends(get_container)):
    return await c.connection_service.refresh(cid)


@router.patch("/connections/{cid}")
def patch_connection(cid: int, body: ConnPatch, c: Container = Depends(get_container)):
    fields = body.model_dump(exclude_none=True)
    if "enabled" in fields:
        fields["enabled"] = int(fields["enabled"])
    c.connections.update(cid, **fields)
    return c.connections.get(cid)


@router.delete("/connections/{cid}")
def delete_connection(cid: int, c: Container = Depends(get_container)):
    c.connections.delete(cid)
    return {"ok": True}


# ---- channels --------------------------------------------------------------------------------
@router.get("/channels")
def channels(c: Container = Depends(get_container)):
    tg = c.settings.all_public().get("channels.telegram", {})
    return {"telegram": {**tg, "status": c.telegram.status}}


@router.put("/channels/telegram")
def save_telegram(body: TelegramBody, c: Container = Depends(get_container)):
    current = c.settings.get("channels.telegram") or {}
    if body.token and "…" not in body.token:
        current["token"] = body.token.strip()
    current["allowed_chat_ids"] = [x.strip() for x in body.allowed_chat_ids if x.strip()]
    current["enabled"] = body.enabled
    c.settings.set("channels.telegram", current)
    return {"ok": True}


@router.post("/channels/telegram/test")
async def test_telegram(c: Container = Depends(get_container)):
    conf = c.settings.get("channels.telegram") or {}
    if not conf.get("token"):
        raise AppError("Hãy lưu bot token trước")
    try:
        me = await tg_call(conf["token"], "getMe")
        sent = 0
        for chat_id in conf.get("allowed_chat_ids", []):
            await tg_call(conf["token"], "sendMessage", chat_id=chat_id, text="✅ AgentX is connected.")
            sent += 1
        return {"ok": True, "bot": me.get("username"), "sent": sent}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


# ---- you on your own chat apps: owner contacts and quiet hours -------------------------------
class QuietBody(BaseModel):
    enabled: bool | None = None
    start: str | None = None
    end: str | None = None
    offset_min: int | None = None
    reminders: bool | None = None


class OwnerContactBody(BaseModel):
    conversation_id: int


class OwnerNotifyBody(BaseModel):
    notify: bool


@router.get("/owner")
def owner_state(c: Container = Depends(get_container)):
    from agentx.services.owner import machine_offset_min
    return {"contacts": c.owner.contacts(), "quiet": c.owner.quiet_conf(), "quiet_now": c.owner.is_quiet(),
            "held": len(c.owner.held()), "machine_offset_min": machine_offset_min()}


@router.put("/owner/quiet")
def owner_quiet(body: QuietBody, c: Container = Depends(get_container)):
    return c.owner.save_quiet(body.model_dump(exclude_none=True))


@router.post("/owner/contacts")
def owner_add(body: OwnerContactBody, c: Container = Depends(get_container)):
    contact = c.owner.add_from_conversation(body.conversation_id)
    c.bus.publish("customers.changed", {"conversation": body.conversation_id})
    return contact


@router.put("/owner/contacts/{key:path}")
def owner_update(key: str, body: OwnerNotifyBody, c: Container = Depends(get_container)):
    return c.owner.update(key, body.notify)


@router.delete("/owner/contacts/{key:path}")
def owner_remove(key: str, c: Container = Depends(get_container)):
    c.owner.remove(key)
    c.bus.publish("customers.changed", {"conversation": None})
    return {"ok": True}


@router.post("/owner/test")
async def owner_test(c: Container = Depends(get_container)):
    sent = await c.owner.broadcast("✅ AgentX đã kết nối. Thông báo sẽ đến đây.")
    if not sent:
        raise AppError("Chưa có kênh nào để gửi: bật Telegram hoặc đánh dấu một chat là của bạn trong Hộp thư khách")
    return {"sent": sent}


# ---- usage and inbox -------------------------------------------------------------------------
@router.get("/usage")
def usage(days: int = 30, c: Container = Depends(get_container)):
    return {"by_day": c.usage.by_day(days), "by_provider": c.usage.by_provider(), "by_source": c.usage.by_source(),
            "totals": c.usage.totals()}


@router.get("/inbox")
def inbox(c: Container = Depends(get_container)):
    return {"items": c.inbox.list(), "unread": c.inbox.unread()}


@router.post("/inbox/read")
def inbox_read(item_id: int | None = None, c: Container = Depends(get_container)):
    c.inbox.mark_read(item_id)
    return {"unread": c.inbox.unread()}


@router.delete("/inbox")
def inbox_clear_read(c: Container = Depends(get_container)):
    """Delete the notifications already read."""
    return {"deleted": c.inbox.clear_read(), "unread": c.inbox.unread()}


@router.delete("/inbox/{item_id}")
def inbox_delete(item_id: int, c: Container = Depends(get_container)):
    if not c.inbox.delete(item_id):
        raise NotFound("Không tìm thấy thông báo")
    return {"unread": c.inbox.unread()}


@router.get("/events")
async def events(request: Request, c: Container = Depends(get_container)):
    q = c.bus.subscribe()

    async def gen():
        try:
            while not await request.is_disconnected():
                try:
                    yield await asyncio.wait_for(q.get(), timeout=20)
                except asyncio.TimeoutError:
                    yield {"topic": "ping"}
        finally:
            c.bus.unsubscribe(q)

    return sse(gen())


@router.get("/plan")
def plan_limits(c: Container = Depends(get_container)):
    """Subscription plan meters (5-hour and weekly windows) for Codex and Claude Code."""
    return c.plan.current()


# ---- terminal --------------------------------------------------------------------------------
@router.post("/terminal/exec")
async def terminal_exec(body: CommandBody, c: Container = Depends(get_container)):
    """Owner-only shell, streamed. Runs inside the active brain unless a cwd is given."""
    cwd = body.cwd or str(c.brains.get(c.settings.get("active_brain")).root)
    if not os.path.isdir(cwd):
        raise AppError("Thư mục không tồn tại")

    async def gen():
        yield {"type": "start", "cwd": cwd, "command": body.command}
        proc = await asyncio.create_subprocess_shell(body.command, cwd=cwd, stdout=asyncio.subprocess.PIPE,
                                                     stderr=asyncio.subprocess.STDOUT)
        assert proc.stdout
        try:
            while True:
                chunk = await asyncio.wait_for(proc.stdout.read(4096), timeout=600)
                if not chunk:
                    break
                yield {"type": "output", "text": chunk.decode("utf-8", errors="replace")}
            code = await proc.wait()
            yield {"type": "exit", "code": code}
        finally:
            if proc.returncode is None:
                proc.kill()

    return sse(gen())


# ---- open as a desktop app -------------------------------------------------------------------
def _app_browser() -> str | None:
    """Google Chrome (or another Chromium browser that is not Edge: the owner does not want Microsoft's browser),
    which can open a page as its own app window, no tabs or address bar."""
    import shutil
    import sys
    from pathlib import Path

    if sys.platform == "win32":
        roots = [os.environ.get(k, "") for k in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
        rels = [r"Google\Chrome\Application\chrome.exe", r"BraveSoftware\Brave-Browser\Application\brave.exe",
                r"Chromium\Application\chrome.exe"]
        for rel in rels:
            for root in filter(None, roots):
                p = Path(root) / rel
                if p.is_file():
                    return str(p)
    elif sys.platform == "darwin":
        for p in ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                  "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
                  "/Applications/Chromium.app/Contents/MacOS/Chromium"):
            if Path(p).is_file():
                return p
    for name in ("google-chrome", "google-chrome-stable", "brave-browser", "chromium", "chromium-browser"):
        if shutil.which(name):
            return shutil.which(name)
    return None


@router.post("/app/open")
def open_app_window(request: Request):
    """Open AgentX in its own window on this computer. Only from this computer: it starts a program here."""
    import subprocess

    from agentx.api.deps import is_local

    if not is_local(request):
        raise AppError("Chỉ mở được ngay trên máy đang chạy AgentX", 403)
    exe = _app_browser()
    if not exe:
        raise AppError("Không tìm thấy Google Chrome trên máy. Cài Chrome ở google.com/chrome rồi thử lại.", 404)
    url = str(request.base_url).rstrip("/") + "/"
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen([exe, f"--app={url}", "--window-size=1440,900"], stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags, close_fds=True)
    return {"ok": True, "browser": os.path.basename(exe)}
