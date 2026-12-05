"""MCP connections: catalog templates, connect + discover, and exposing their tools.

Each connection's tools become AgentX tools named ``<conn>__<tool>``. A tool's level comes
from the server's ``readOnlyHint`` annotation, else from its verb; the connection's ``perm``
then caps it (readonly / safe / full), enforced in ``tools.registry.allowed``.
"""
from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any
from urllib.parse import urlparse

from agentx.core.errors import AppError, NotFound
from agentx.services import mcp_oauth
from agentx.tools.mcp_client import MCPAuthError, MCPClient
from agentx.tools.registry import PERM_CAP, Tool

if TYPE_CHECKING:
    from agentx.container import Container

READ_VERBS = re.compile(r"^(get|list|search|read|find|fetch|query|describe|show|count|lookup|view)", re.I)

# auth: "header" = a key sent in a header, "oauth" = sign in on the service's own page, "none" = public.
# For "header", ``header``/``prefix`` say how the key is sent; ``header_by_host`` picks another header for some hosts.
CATALOG: list[dict[str, Any]] = [
    {"id": "composio", "name": "Composio", "category": "Tự động hoá", "auth": "header", "login": True,
     "url": "https://connect.composio.dev/mcp", "header": "x-api-key",
     "header_by_host": {"connect.composio.dev": "x-consumer-api-key"},
     "description": "Hàng trăm ứng dụng (Facebook, Gmail, Google Sheets, Slack…) qua một kết nối.",
     "key_label": "Composio API key", "key_url": "https://dashboard.composio.dev",
     "help": "Cách dễ nhất: bấm Đăng nhập bằng tài khoản Composio, không cần key. Hoặc dán Consumer API key "
             "(dashboard Composio › AI Clients). Với MCP riêng của project: dán địa chỉ MCP Composio cấp cùng Project "
             "API key. Các ứng dụng như Facebook được cấp quyền bên trong Composio; trợ lý sẽ đưa link khi cần."},
    {"id": "zapier", "name": "Zapier", "category": "Tự động hoá", "auth": "header", "login": True,
     "url": "https://mcp.zapier.com/api/v1/connect", "header": "Authorization", "prefix": "Bearer ",
     "description": "Các hành động Zapier bạn đã bật (8.000+ ứng dụng).", "key_label": "Connection token",
     "key_url": "https://mcp.zapier.com",
     "help": "Cách dễ nhất: bấm Đăng nhập bằng tài khoản Zapier. Hoặc vào mcp.zapier.com › Add MCP server › Other › "
             "Settings › API token › Generate token. "
             "Nếu bạn có Connection URL chứa ?token=… thì dán vào ô địa chỉ và để trống ô token."},
    {"id": "github", "name": "GitHub", "category": "Lập trình", "auth": "header",
     "url": "https://api.githubcopilot.com/mcp/", "header": "Authorization", "prefix": "Bearer ",
     "description": "Kho mã, issue và pull request.", "key_label": "Personal access token",
     "key_url": "https://github.com/settings/personal-access-tokens/new",
     "help": "Tạo token (fine-grained) và chọn các kho, quyền cần dùng."},
    {"id": "notion", "name": "Notion", "category": "Năng suất", "auth": "oauth",
     "url": "https://mcp.notion.com/mcp", "description": "Trang và cơ sở dữ liệu trong workspace.",
     "help": "Bấm Đăng nhập, chọn workspace và các trang cho AgentX xem. Không cần key."},
    {"id": "asana", "name": "Asana", "category": "Năng suất", "auth": "oauth",
     "url": "https://mcp.asana.com/v2/mcp", "description": "Dự án và công việc.", "manual_client": True,
     "key_url": "https://app.asana.com/0/my-apps",
     "help": "Asana không cho ứng dụng tự đăng ký: vào Asana › My apps › Create new app, thêm Redirect URL như bên "
             "dưới, bật quyền MCP, rồi dán Client ID và Client secret vào đây và bấm Đăng nhập."},
    {"id": "cloudflare", "name": "Cloudflare", "category": "Hạ tầng", "auth": "oauth",
     "url": "https://mcp.cloudflare.com/mcp", "description": "Tài khoản Cloudflare: Workers, DNS, log…",
     "help": "Bấm Đăng nhập bằng tài khoản Cloudflare. Không cần key."},
    {"id": "http-api", "name": "Deepwiki (không cần key)", "category": "Kiến thức", "auth": "none",
     "url": "https://mcp.deepwiki.com/mcp", "description": "Hỏi đáp về các kho GitHub công khai."},
    {"id": "custom", "name": "MCP tuỳ chỉnh", "category": "Lập trình", "auth": "header", "url": "",
     "header": "Authorization", "prefix": "Bearer ", "key_label": "API key / token (nếu có)",
     "description": "Bất kỳ máy chủ MCP nào hỗ trợ Streamable HTTP.",
     "login": True,
     "help": "Có key thì dán vào, AgentX gửi dạng Bearer. Máy chủ cần đăng nhập OAuth thì để trống và bấm Đăng nhập."},
]
CATALOG_BY_ID = {c["id"]: c for c in CATALOG}
LOGIN = "login"  # status prefix: the server wants a sign-in


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:24] or "conn"


class ConnectionService:
    def __init__(self, c: "Container") -> None:
        self.c = c
        self._challenges: dict[int, str] = {}  # last WWW-Authenticate per connection, to find its sign-in page

    @staticmethod
    def headers_for(tpl: dict[str, Any], url: str, secret: str) -> dict[str, str]:
        if not secret or tpl.get("auth") != "header":
            return {}
        host = urlparse(url).hostname or ""
        name = (tpl.get("header_by_host") or {}).get(host) or tpl.get("header", "Authorization")
        prefix = tpl.get("prefix", "") if name.lower() == "authorization" else ""
        return {name: secret if secret.lower().startswith("bearer ") else prefix + secret}

    async def _client(self, conn: dict[str, Any]) -> MCPClient:
        """A client for the connection, with a fresh access token when it signs in with OAuth."""
        headers = dict(conn["headers"])
        oauth = conn.get("oauth") or {}
        if oauth.get("access_token"):
            if mcp_oauth.expiring(oauth):
                oauth = await self._refresh_token(conn)
            headers["Authorization"] = "Bearer " + oauth["access_token"]
        return MCPClient(conn["url"], headers)

    async def _refresh_token(self, conn: dict[str, Any]) -> dict[str, Any]:
        try:
            oauth = await mcp_oauth.refresh(conn["oauth"])
        except mcp_oauth.OAuthError as exc:
            self.c.connections.update(conn["id"], status=f"{LOGIN}: {exc}")
            raise AppError(f"{conn['name']}: {exc}") from exc
        self.c.connections.update(conn["id"], oauth=oauth)
        conn["oauth"] = oauth
        return oauth

    async def _with_client(self, conn: dict[str, Any], fn):
        """Run ``fn(client)``; on a 401 with a refresh token, refresh once and retry."""
        try:
            return await fn(await self._client(conn))
        except MCPAuthError:
            if not (conn.get("oauth") or {}).get("refresh_token"):
                raise
            await self._refresh_token(conn)
            return await fn(await self._client(conn))

    async def connect(self, template: str, name: str, url: str, secret: str, perm: str,
                      client_id: str = "", client_secret: str = "") -> dict[str, Any]:
        tpl = CATALOG_BY_ID.get(template)
        if not tpl:
            raise AppError("Không có dịch vụ kết nối này")
        url = (url or tpl.get("url", "")).strip()
        if not url.startswith(("http://", "https://")):
            raise AppError("Cần một địa chỉ MCP hợp lệ (bắt đầu bằng https://)")
        conn = self.c.connections.create(name.strip() or tpl["name"], template, url,
                                         self.headers_for(tpl, url, secret.strip()), perm)
        if client_id.strip():
            self.c.connections.update(conn["id"], oauth={"manual_client": {
                "client_id": client_id.strip(), "client_secret": client_secret.strip()}})
        await self.refresh(conn["id"])
        return self.c.connections.get(conn["id"])

    async def set_key(self, cid: int, url: str, secret: str) -> dict[str, Any]:
        """Change the address or key of a connection, then check it again."""
        conn = self.c.connections.get(cid, with_secrets=True)
        if not conn:
            raise NotFound("Không tìm thấy kết nối")
        tpl = CATALOG_BY_ID.get(conn["template"]) or CATALOG_BY_ID["custom"]
        url = (url or conn["url"]).strip()
        if not url.startswith(("http://", "https://")):
            raise AppError("Cần một địa chỉ MCP hợp lệ (bắt đầu bằng https://)")
        fields: dict[str, Any] = {"url": url}
        if secret.strip():
            fields["headers"] = self.headers_for(tpl, url, secret.strip())
        if url != conn["url"]:
            fields["oauth"] = {}  # a sign-in belongs to one server
        self.c.connections.update(cid, **fields)
        return await self.refresh(cid)

    async def refresh(self, cid: int) -> dict[str, Any]:
        conn = self.c.connections.get(cid, with_secrets=True)
        if not conn:
            raise NotFound("Không tìm thấy kết nối")
        try:
            tools = await self._with_client(conn, lambda cl: cl.list_tools())
            slim = [{"name": t["name"], "description": (t.get("description") or "")[:500],
                     "schema": t.get("inputSchema") or {"type": "object", "properties": {}},
                     "read_only": bool((t.get("annotations") or {}).get("readOnlyHint"))
                     or bool(READ_VERBS.match(t["name"]))} for t in tools]
            self.c.connections.update(cid, tools=slim, status=f"ok · {len(slim)} tools")
        except MCPAuthError as exc:
            self._challenges[cid] = exc.challenge
            if conn["headers"] and not (conn.get("oauth") or {}).get("access_token"):
                status = "error: Key không đúng hoặc đã hết hạn (máy chủ trả 401)"
            else:
                status = f"{LOGIN}: Cần đăng nhập, bấm Đăng nhập"
            self.c.connections.update(cid, status=status)
        except AppError as exc:
            self.c.connections.update(cid, status=f"error: {exc.message}"[:250])
        except Exception as exc:
            self.c.connections.update(cid, status=f"error: {str(exc)[:200] or type(exc).__name__}")
        return self.c.connections.get(cid)

    async def login_url(self, cid: int, origin: str) -> str:
        conn = self.c.connections.get(cid, with_secrets=True)
        if not conn:
            raise NotFound("Không tìm thấy kết nối")
        try:
            return await mcp_oauth.start(conn, origin, self._challenges.get(cid, ""))
        except mcp_oauth.OAuthError as exc:
            raise AppError(str(exc)) from exc

    async def login_done(self, state: str, code: str) -> dict[str, Any]:
        try:
            cid, oauth = await mcp_oauth.finish(state, code)
        except mcp_oauth.OAuthError as exc:
            raise AppError(str(exc)) from exc
        old = (self.c.connections.get(cid, with_secrets=True) or {}).get("oauth") or {}
        if old.get("manual_client"):
            oauth["manual_client"] = old["manual_client"]
        self.c.connections.update(cid, oauth=oauth)
        return await self.refresh(cid)

    def tools(self) -> list[Tool]:
        out: list[Tool] = []
        for conn in self.c.connections.list():
            if not conn["enabled"]:
                continue
            prefix = f"{_slug(conn['name'])}{conn['id']}"
            for t in conn["tools"]:
                out.append(Tool(
                    name=f"{prefix}__{t['name']}"[:64],
                    description=f"[{conn['name']}] {t['description']}",
                    parameters=t["schema"],
                    level="read" if t["read_only"] else "write",
                    handler=self._handler(conn["id"], t["name"]),
                    group=f"mcp:{conn['name']}",
                    perm_cap=PERM_CAP.get(conn["perm"], 0),
                ))
        return out

    def _handler(self, cid: int, tool_name: str):
        async def call(ctx, args):
            conn = self.c.connections.get(cid, with_secrets=True)
            if not conn or not conn["enabled"]:
                raise AppError("Kết nối đang tắt")
            try:
                return await self._with_client(conn, lambda cl: cl.call_tool(tool_name, args))
            except MCPAuthError as exc:
                self.c.connections.update(cid, status=f"{LOGIN}: Cần đăng nhập lại")
                raise AppError(f"{conn['name']} cần đăng nhập lại (trang Kết nối MCP).") from exc
        return call
