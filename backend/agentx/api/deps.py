from __future__ import annotations

import hmac
from typing import Any

from fastapi import Depends, Request

from agentx.container import Container
from agentx.core.errors import Unauthorized

COOKIE = "agentx_session"


def get_container(request: Request) -> Container:
    return request.app.state.container


# Until the owner creates an account, AgentX runs without login, but only for requests made on this
# machine. The Host check keeps a web page from reaching the open API through DNS rebinding.
GUEST: dict[str, Any] = {"id": 0, "username": "local", "display_name": "Bạn", "guest": True}
_LOOPBACK = {"127.0.0.1", "::1"}
_LOCAL_NAMES = {"localhost", "127.0.0.1", "::1"}


def is_local(request: Request) -> bool:
    if not request.client or request.client.host not in _LOOPBACK:
        return False
    if "x-forwarded-for" in request.headers or "x-real-ip" in request.headers:
        return False  # came through a proxy, so the real caller may be anywhere
    return (request.url.hostname or "").lower() in _LOCAL_NAMES  # from the Host header


def token_user(request: Request, c: Container) -> dict[str, Any] | None:
    token = request.cookies.get(COOKIE) or request.headers.get("authorization", "").removeprefix("Bearer ").strip()
    if not token:
        return None
    if is_local(request) and hmac.compare_digest(token, c.cli_token):
        return {**(c.users.first() or GUEST), "cli": True}  # the agentx command on this machine
    return c.users.user_for_token(token)


def open_mode(request: Request, c: Container) -> bool:
    """No account yet and the request comes from this machine."""
    return c.users.count() == 0 and is_local(request)


def current_user(request: Request, c: Container = Depends(get_container)) -> dict[str, Any]:
    user = token_user(request, c)
    if user:
        return user
    if c.users.count() == 0:
        if is_local(request):
            return GUEST
        raise Unauthorized("Chưa có tài khoản. Mở AgentX ngay trên máy đang chạy nó để dùng hoặc tạo tài khoản.")
    raise Unauthorized("Vui lòng đăng nhập")


def brain_name(c: Container, brain: str | None) -> str:
    return brain or c.settings.get("active_brain")
