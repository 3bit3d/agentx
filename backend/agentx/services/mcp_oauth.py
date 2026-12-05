"""Sign-in for MCP servers that only accept OAuth (Notion, Asana, Cloudflare…), per the MCP authorization spec.

1. Find the authorization server: the 401's WWW-Authenticate ``resource_metadata``, else
   ``/.well-known/oauth-protected-resource`` on the MCP host.
2. Read its metadata (``/.well-known/oauth-authorization-server``, else ``openid-configuration``).
3. Register AgentX as a client (dynamic client registration), with AgentX's own callback address.
4. Send the owner to the authorization page (PKCE S256); the callback swaps the code for tokens.
5. Refresh the access token before it runs out, and once more when the server answers 401.
"""
from __future__ import annotations

import base64
import hashlib
import re
import secrets
import time
from typing import Any
from urllib.parse import urlencode, urlparse

import httpx

TIMEOUT = 20
_PENDING: dict[str, dict[str, Any]] = {}  # state -> sign-in in progress


class OAuthError(Exception):
    pass


def _origin(url: str) -> str:
    u = urlparse(url)
    return f"{u.scheme}://{u.netloc}"


def _well_known(base: str, name: str) -> list[str]:
    """RFC 8414 / 9728 put the path after the well-known part; older servers serve it at the root."""
    u = urlparse(base)
    path = u.path.rstrip("/")
    root = f"{u.scheme}://{u.netloc}/.well-known/{name}"
    return [root + path, root] if path else [root]


async def _get_json(client: httpx.AsyncClient, urls: list[str]) -> dict[str, Any] | None:
    for url in urls:
        try:
            r = await client.get(url, headers={"Accept": "application/json", "MCP-Protocol-Version": "2025-06-18"})
        except httpx.HTTPError:
            continue
        if r.status_code == 200:
            try:
                return r.json()
            except ValueError:
                continue
    return None


async def discover(mcp_url: str, challenge: str = "") -> dict[str, Any]:
    """Where to sign in for this MCP server, or OAuthError if it does not use OAuth."""
    async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=True) as client:
        urls = []
        m = re.search(r'resource_metadata="([^"]+)"', challenge or "")
        if m:
            urls.append(m.group(1))
        urls += _well_known(mcp_url, "oauth-protected-resource")
        prm = await _get_json(client, urls) or {}
        issuer = (prm.get("authorization_servers") or [_origin(mcp_url)])[0]
        meta = await _get_json(client, _well_known(issuer, "oauth-authorization-server")
                               + _well_known(issuer, "openid-configuration"))
    if not meta or not meta.get("authorization_endpoint") or not meta.get("token_endpoint"):
        raise OAuthError("Máy chủ này không có trang đăng nhập OAuth. Hãy dùng API key hoặc token.")
    return {"issuer": issuer, "resource": prm.get("resource") or mcp_url, "scopes": prm.get("scopes_supported") or [],
            "authorization_endpoint": meta["authorization_endpoint"], "token_endpoint": meta["token_endpoint"],
            "registration_endpoint": meta.get("registration_endpoint", ""),
            "methods": meta.get("token_endpoint_auth_methods_supported") or ["none"]}


async def register(info: dict[str, Any], redirect_uri: str) -> dict[str, str]:
    if not info["registration_endpoint"]:
        raise OAuthError("Máy chủ này không cho ứng dụng tự đăng ký (không có registration_endpoint).")
    method = "none" if "none" in info["methods"] else "client_secret_post"
    body = {"client_name": "AgentX", "redirect_uris": [redirect_uri], "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"], "token_endpoint_auth_method": method}
    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        r = await client.post(info["registration_endpoint"], json=body)
    if r.status_code >= 400:
        raise OAuthError(f"Đăng ký ứng dụng bị từ chối (HTTP {r.status_code}): {r.text[:200]}")
    data = r.json()
    return {"client_id": data["client_id"], "client_secret": data.get("client_secret", ""), "redirect_uri": redirect_uri}


async def start(conn: dict[str, Any], origin: str, challenge: str = "") -> str:
    """The authorization page to send the owner to. Reuses the client registration when it is still valid."""
    redirect_uri = f"{origin}/api/connections/oauth/callback"
    info = await discover(conn["url"], challenge)
    old = conn.get("oauth") or {}
    client = old.get("client") if old.get("issuer") == info["issuer"] and \
        (old.get("client") or {}).get("redirect_uri") == redirect_uri else None
    manual = old.get("manual_client") or {}
    if not client and manual.get("client_id"):  # a client the owner registered by hand (Asana)
        client = {**manual, "redirect_uri": redirect_uri}
    if not client and not info["registration_endpoint"]:
        raise OAuthError("Dịch vụ này không cho ứng dụng tự đăng ký. Tạo một ứng dụng OAuth trên trang dành cho nhà "
                         f"phát triển của dịch vụ, đặt Redirect URI là {redirect_uri}, rồi dán Client ID và Client "
                         "secret vào kết nối.")
    client = client or await register(info, redirect_uri)
    for k in [k for k, v in _PENDING.items() if time.time() - v["at"] > 900]:
        _PENDING.pop(k, None)
    verifier, state = secrets.token_urlsafe(48), secrets.token_urlsafe(16)
    _PENDING[state] = {"at": time.time(), "cid": conn["id"], "verifier": verifier, "info": info, "client": client}
    challenge_s = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    query = {"response_type": "code", "client_id": client["client_id"], "redirect_uri": redirect_uri,
             "code_challenge": challenge_s, "code_challenge_method": "S256", "state": state, "resource": info["resource"]}
    if info["scopes"]:
        query["scope"] = " ".join(info["scopes"])
    sep = "&" if "?" in info["authorization_endpoint"] else "?"
    return info["authorization_endpoint"] + sep + urlencode(query)


def _tokens(data: dict[str, Any], old: dict[str, Any]) -> dict[str, Any]:
    if not data.get("access_token"):
        raise OAuthError("Không nhận được access token")
    expires = data.get("expires_in")
    return {"access_token": data["access_token"], "refresh_token": data.get("refresh_token") or old.get("refresh_token", ""),
            "expires_at": time.time() + float(expires) if expires else 0}


async def _token_call(info: dict[str, Any], client: dict[str, str], form: dict[str, str]) -> dict[str, Any]:
    form = {**form, "client_id": client["client_id"]}
    if client.get("client_secret"):
        form["client_secret"] = client["client_secret"]
    async with httpx.AsyncClient(timeout=TIMEOUT) as http:
        r = await http.post(info["token_endpoint"], data=form, headers={"Accept": "application/json"})
    try:
        data = r.json()
    except ValueError:
        data = {}
    if r.status_code >= 400:
        raise OAuthError(f"Máy chủ từ chối cấp token: {data.get('error_description') or data.get('error') or r.status_code}")
    return data


async def finish(state: str, code: str) -> tuple[int, dict[str, Any]]:
    """Swap the code for tokens. Returns (connection id, oauth blob to store)."""
    p = _PENDING.pop(state, None)
    if not p or not code:
        raise OAuthError("Phiên đăng nhập không hợp lệ hoặc đã hết hạn. Thử lại.")
    data = await _token_call(p["info"], p["client"], {
        "grant_type": "authorization_code", "code": code, "redirect_uri": p["client"]["redirect_uri"],
        "code_verifier": p["verifier"], "resource": p["info"]["resource"]})
    return p["cid"], {"issuer": p["info"]["issuer"], "info": p["info"], "client": p["client"], **_tokens(data, {})}


def expiring(oauth: dict[str, Any]) -> bool:
    return bool(oauth.get("expires_at")) and oauth["expires_at"] - time.time() < 120


async def refresh(oauth: dict[str, Any]) -> dict[str, Any]:
    if not oauth.get("refresh_token"):
        raise OAuthError("Phiên đăng nhập đã hết hạn: bấm Đăng nhập lại.")
    data = await _token_call(oauth["info"], oauth["client"], {
        "grant_type": "refresh_token", "refresh_token": oauth["refresh_token"], "resource": oauth["info"]["resource"]})
    return {**oauth, **_tokens(data, oauth)}
