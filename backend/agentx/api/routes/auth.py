from __future__ import annotations

import hmac
import time
from typing import Any

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field

from agentx.api.deps import COOKIE, GUEST, current_user, get_container, open_mode, token_user
from agentx.container import Container
from agentx.core import totp
from agentx.core.errors import AppError, Forbidden, Unauthorized
from agentx.core.security import new_token

router = APIRouter(prefix="/api/auth", tags=["auth"])


class Credentials(BaseModel):
    username: str = Field(min_length=2, max_length=40)
    password: str = Field(min_length=8, max_length=200)
    display_name: str = ""
    setup_token: str = ""   # first account on a server started with AGENTX_SETUP_TOKEN


class PasswordChange(BaseModel):
    old_password: str
    new_password: str = Field(min_length=8, max_length=200)


class Profile(BaseModel):
    display_name: str = Field(min_length=1, max_length=60)


class SecondStep(BaseModel):
    ticket: str
    code: str = Field(min_length=6, max_length=20)


class Enable2FA(BaseModel):
    code: str = Field(min_length=6, max_length=12)


class Confirm(BaseModel):
    password: str
    code: str = ""


# ---- guessing protection -----------------------------------------------------------------------
FAIL_LIMIT, FAIL_WINDOW = 5, 15 * 60
_fails: dict[str, list[float]] = {}
_tickets: dict[str, dict[str, Any]] = {}   # password passed, waiting for the second step
_pending: dict[int, str] = {}              # 2FA being set up, not confirmed yet


def _keys(request: Request, username: str) -> list[str]:
    return [f"ip:{request.client.host if request.client else '?'}", f"user:{username.lower()}"]


def _check_throttle(keys: list[str]) -> None:
    now = time.time()
    for k in keys:
        recent = [t for t in _fails.get(k, []) if now - t < FAIL_WINDOW]
        _fails[k] = recent
        if len(recent) >= FAIL_LIMIT:
            wait = int(FAIL_WINDOW - (now - recent[0])) // 60 + 1
            raise AppError(f"Sai quá nhiều lần. Thử lại sau {wait} phút.", 429)


def _failed(keys: list[str]) -> None:
    for k in keys:
        _fails.setdefault(k, []).append(time.time())


def _cleared(keys: list[str]) -> None:
    for k in keys:
        _fails.pop(k, None)


def _set_cookie(request: Request, response: Response, token: str, days: int) -> None:
    response.set_cookie(COOKIE, token, max_age=days * 86400, httponly=True, samesite="lax",
                        secure=request.url.scheme == "https")


@router.get("/status")
def status(request: Request, c: Container = Depends(get_container)) -> dict[str, Any]:
    is_open = open_mode(request, c)
    user = token_user(request, c)
    user = c.users.get(user["id"]) if user else (GUEST if is_open else None)
    needs = c.users.count() == 0
    return {"needs_setup": needs, "setup_token": needs and bool(c.config.setup_token), "open": is_open, "user": user,
            "assistant_name": c.settings.get("assistant_name")}


@router.post("/setup")
def setup(body: Credentials, request: Request, response: Response, c: Container = Depends(get_container)):
    if c.users.count() > 0:
        raise Forbidden("Tài khoản quản trị đã tồn tại")
    if c.config.setup_token and not hmac.compare_digest(body.setup_token.strip(), c.config.setup_token):
        raise Forbidden("Mã cài đặt không đúng. Mã nằm trong biến AGENTX_SETUP_TOKEN của máy chủ.")
    if c.users.find(body.username.strip()):
        raise AppError("Tên đăng nhập đã có")
    uid = c.users.create(body.username.strip(), body.password, body.display_name.strip())
    _set_cookie(request, response, c.users.open_session(uid), c.config.session_days)
    return {"user": c.users.get(uid)}


@router.post("/login")
def login(body: Credentials, request: Request, response: Response, c: Container = Depends(get_container)):
    keys = _keys(request, body.username.strip())
    _check_throttle(keys)
    user = c.users.authenticate(body.username.strip(), body.password)
    if not user:
        _failed(keys)
        raise Unauthorized("Sai tên đăng nhập hoặc mật khẩu")
    if user["totp_secret"]:
        ticket = new_token()
        now = time.time()
        for k in [k for k, v in _tickets.items() if v["expires"] < now]:
            _tickets.pop(k, None)
        _tickets[ticket] = {"uid": user["id"], "expires": now + 300, "keys": keys}
        return {"need_2fa": True, "ticket": ticket}
    _cleared(keys)
    _set_cookie(request, response, c.users.open_session(user["id"]), c.config.session_days)
    return {"user": c.users.get(user["id"])}


@router.post("/login/2fa")
def login_second_step(body: SecondStep, request: Request, response: Response, c: Container = Depends(get_container)):
    t = _tickets.get(body.ticket)
    if not t or t["expires"] < time.time():
        _tickets.pop(body.ticket, None)
        raise Unauthorized("Phiên đăng nhập đã hết hạn, nhập lại mật khẩu")
    _check_throttle(t["keys"])
    if not c.users.check_second_factor(t["uid"], body.code):
        _failed(t["keys"])
        raise Unauthorized("Mã không đúng")
    _tickets.pop(body.ticket, None)
    _cleared(t["keys"])
    _set_cookie(request, response, c.users.open_session(t["uid"]), c.config.session_days)
    return {"user": c.users.get(t["uid"])}


# ---- two-step login settings -------------------------------------------------------------------
@router.post("/2fa/setup")
def setup_2fa(user=Depends(current_user), c: Container = Depends(get_container)):
    _real(user)
    secret = totp.new_secret()
    _pending[user["id"]] = secret
    return {"secret": secret, "uri": totp.otpauth_uri(secret, user["username"], c.settings.get("assistant_name") or "AgentX")}


@router.post("/2fa/enable")
def enable_2fa(body: Enable2FA, user=Depends(current_user), c: Container = Depends(get_container)):
    _real(user)
    secret = _pending.get(user["id"])
    if not secret:
        raise AppError("Bấm Bật lại để lấy mã QR mới")
    step = totp.verify(secret, body.code)
    if step is None:
        raise AppError("Mã không đúng. Kiểm tra giờ trên điện thoại rồi thử mã mới.")
    codes = totp.backup_codes()
    c.users.set_totp(user["id"], secret, [totp.hash_backup(x) for x in codes])
    c.db.execute("UPDATE users SET totp_last=? WHERE id=?", (step, user["id"]))
    _pending.pop(user["id"], None)
    return {"backup_codes": codes, "user": c.users.get(user["id"])}


def _confirm(c: Container, user: dict[str, Any], body: Confirm, request: Request) -> None:
    keys = _keys(request, user["username"])
    _check_throttle(keys)
    if not c.users.authenticate(user["username"], body.password) or not c.users.check_second_factor(user["id"], body.code):
        _failed(keys)
        raise AppError("Mật khẩu hoặc mã không đúng")


@router.post("/2fa/disable")
def disable_2fa(body: Confirm, request: Request, user=Depends(current_user), c: Container = Depends(get_container)):
    _real(user)
    _confirm(c, user, body, request)
    c.users.set_totp(user["id"], "", [])
    return {"user": c.users.get(user["id"])}


@router.post("/2fa/backup-codes")
def new_backup_codes(body: Confirm, request: Request, user=Depends(current_user), c: Container = Depends(get_container)):
    _real(user)
    _confirm(c, user, body, request)
    codes = totp.backup_codes()
    c.users.set_backup_codes(user["id"], [totp.hash_backup(x) for x in codes])
    return {"backup_codes": codes, "user": c.users.get(user["id"])}


@router.post("/logout")
def logout(request: Request, response: Response, c: Container = Depends(get_container)):
    c.users.close_session(request.cookies.get(COOKIE, ""))
    response.delete_cookie(COOKIE)
    return {"ok": True}


class RemoveAccount(BaseModel):
    password: str
    code: str = ""


@router.post("/remove")
def remove_account(body: RemoveAccount, request: Request, response: Response, user=Depends(current_user),
                   c: Container = Depends(get_container)):
    """Delete the account and go back to using AgentX without login (on this machine only)."""
    if user.get("guest"):
        raise AppError("Chưa có tài khoản nào")
    if not c.users.authenticate(user["username"], body.password):
        raise AppError("Mật khẩu không đúng")
    if not c.users.check_second_factor(user["id"], body.code):
        raise AppError("Mã xác thực không đúng")
    c.users.delete(user["id"])
    response.delete_cookie(COOKIE)
    return {"ok": True, "open": open_mode(request, c)}


def _real(user: dict[str, Any]) -> None:
    if user.get("guest"):
        raise AppError("Hãy tạo tài khoản trước")


@router.post("/password")
def change_password(body: PasswordChange, user=Depends(current_user), c: Container = Depends(get_container)):
    _real(user)
    if not c.users.change_password(user["id"], body.old_password, body.new_password):
        raise AppError("Mật khẩu hiện tại không đúng")
    return {"ok": True, "note": "Đã đổi mật khẩu. Vui lòng đăng nhập lại."}


@router.put("/profile")
def update_profile(body: Profile, user=Depends(current_user), c: Container = Depends(get_container)):
    _real(user)
    c.users.update_profile(user["id"], body.display_name)
    return {"user": c.users.get(user["id"])}


# ---- other people on this AgentX ---------------------------------------------------------------
# Everyone with an account shares the same brains, agents and channels. Only the owner (the first account) adds
# or removes people. For a private workspace per person, run one AgentX per person (see docs/deploy.md).
class NewUser(BaseModel):
    username: str = Field(min_length=2, max_length=40)
    password: str = Field(min_length=8, max_length=200)
    display_name: str = ""


def _owner(user: dict[str, Any], c: Container) -> None:
    _real(user)
    owner = c.users.first()
    if not owner or owner["id"] != user["id"]:
        raise Forbidden("Chỉ chủ AgentX (tài khoản tạo đầu tiên) mới quản lý người dùng")


@router.get("/users")
def list_users(user=Depends(current_user), c: Container = Depends(get_container)):
    owner = c.users.first()
    return [{**u, "owner": bool(owner and u["id"] == owner["id"]), "me": u["id"] == user.get("id")}
            for u in c.users.all()]


@router.post("/users")
def add_user(body: NewUser, user=Depends(current_user), c: Container = Depends(get_container)):
    _owner(user, c)
    if c.users.count() >= 20:
        raise AppError("Tối đa 20 tài khoản")
    if c.users.find(body.username.strip()):
        raise AppError("Tên đăng nhập đã có")
    uid = c.users.create(body.username.strip(), body.password, body.display_name.strip())
    return c.users.get(uid)


@router.delete("/users/{uid}")
def delete_user(uid: int, user=Depends(current_user), c: Container = Depends(get_container)):
    _owner(user, c)
    if uid == user["id"]:
        raise AppError("Không tự xoá tài khoản chủ ở đây. Dùng mục Xoá tài khoản.")
    if not c.users.get(uid):
        raise AppError("Không có tài khoản này")
    c.users.delete(uid)
    return {"ok": True}
