"""MCP connections: the right header per service, OAuth sign-in (discovery, registration, PKCE, refresh) and paged
tool lists, against a fake MCP server."""
import json
from urllib.parse import parse_qs, urlparse

import httpx

from agentx.services.connections import CATALOG_BY_ID, ConnectionService

REAL_CLIENT = httpx.AsyncClient
MCP = "https://mcp.example.com/mcp"


def test_headers_per_service():
    h = ConnectionService.headers_for
    assert h(CATALOG_BY_ID["composio"], "https://connect.composio.dev/mcp", "ck") == {"x-consumer-api-key": "ck"}
    assert h(CATALOG_BY_ID["composio"], "https://backend.composio.dev/v3/mcp/abc", "pk") == {"x-api-key": "pk"}
    assert h(CATALOG_BY_ID["zapier"], "https://mcp.zapier.com/api/v1/connect", "tok") == {"Authorization": "Bearer tok"}
    assert h(CATALOG_BY_ID["github"], "https://api.githubcopilot.com/mcp/", "Bearer x") == {"Authorization": "Bearer x"}
    assert h(CATALOG_BY_ID["notion"], MCP, "ignored") == {}
    assert h(CATALOG_BY_ID["composio"], "https://connect.composio.dev/mcp", "") == {}


class FakeServer:
    """An MCP server behind OAuth, its protected-resource and authorization-server metadata, DCR and token endpoint."""

    def __init__(self):
        self.tokens = {"tok-1"}
        self.issued = 0
        self.registered = []
        self.refreshed = 0

    def handler(self, req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        if url.startswith(MCP):
            if req.headers.get("authorization", "").removeprefix("Bearer ") not in self.tokens:
                return httpx.Response(401, headers={"WWW-Authenticate": 'Bearer resource_metadata='
                                                    '"https://mcp.example.com/.well-known/oauth-protected-resource/mcp"'})
            msg = json.loads(req.content)
            if "id" not in msg:
                return httpx.Response(202)
            if msg["method"] == "initialize":
                result = {"protocolVersion": "2025-06-18", "capabilities": {}}
            elif msg["method"] == "tools/list":
                page = (msg.get("params") or {}).get("cursor")
                result = ({"tools": [{"name": "search_pages"}], "nextCursor": "p2"} if not page
                          else {"tools": [{"name": "create_page"}]})
            else:
                result = {"content": [{"type": "text", "text": "done"}]}
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": msg["id"], "result": result})
        if url == "https://mcp.example.com/.well-known/oauth-protected-resource/mcp":
            return httpx.Response(200, json={"resource": MCP, "authorization_servers": ["https://auth.example.com"],
                                             "scopes_supported": ["default"]})
        if url == "https://auth.example.com/.well-known/oauth-authorization-server":
            return httpx.Response(200, json={"authorization_endpoint": "https://auth.example.com/authorize",
                                             "token_endpoint": "https://auth.example.com/token",
                                             "registration_endpoint": "https://auth.example.com/register"})
        if url == "https://auth.example.com/register":
            self.registered.append(json.loads(req.content))
            return httpx.Response(201, json={"client_id": "cid-1"})
        if url == "https://auth.example.com/token":
            form = parse_qs(req.content.decode())
            if form["grant_type"] == ["authorization_code"]:
                assert form["code"] == ["the-code"] and form["code_verifier"][0] and form["client_id"] == ["cid-1"]
                return httpx.Response(200, json={"access_token": "tok-1", "refresh_token": "r-1", "expires_in": 3600})
            self.refreshed += 1
            self.tokens.add("tok-2")
            return httpx.Response(200, json={"access_token": "tok-2", "expires_in": 3600})
        return httpx.Response(404)


def _fake(monkeypatch, server):
    monkeypatch.setattr(httpx, "AsyncClient",
                        lambda *a, **kw: REAL_CLIENT(transport=httpx.MockTransport(server.handler),
                                                     **{k: v for k, v in kw.items() if k != "transport"}))


def test_oauth_sign_in_refresh_and_paged_tools(client, container, monkeypatch):
    server = FakeServer()
    _fake(monkeypatch, server)
    conn = client.post("/api/connections", json={"template": "custom", "name": "Docs", "url": MCP}).json()
    assert conn["status"].startswith("login") and not conn["signed_in"]

    r = client.post(f"/api/connections/{conn['id']}/login", json={"origin": "http://127.0.0.1:8787"})
    assert r.status_code == 200, r.text
    q = parse_qs(urlparse(r.json()["url"]).query)
    assert r.json()["url"].startswith("https://auth.example.com/authorize?")
    assert q["client_id"] == ["cid-1"] and q["code_challenge_method"] == ["S256"] and q["resource"] == [MCP]
    assert q["redirect_uri"] == ["http://127.0.0.1:8787/api/connections/oauth/callback"]
    assert server.registered[0]["redirect_uris"] == q["redirect_uri"]

    r = client.get("/api/connections/oauth/callback", params={"code": "the-code", "state": q["state"][0]},
                   follow_redirects=False)
    assert r.status_code in (302, 307) and r.headers["location"] == "/connections?login=ok"
    conn = client.get("/api/connections").json()[0]
    assert conn["signed_in"] and conn["status"] == "ok · 2 tools"  # both pages of the tool list
    assert "access_token" not in json.dumps(conn)  # tokens never leave the server

    # the same state cannot be used twice
    r = client.get("/api/connections/oauth/callback", params={"code": "the-code", "state": q["state"][0]},
                   follow_redirects=False)
    assert "login=" in r.headers["location"] and "login=ok" not in r.headers["location"]

    # the server drops the old token: AgentX refreshes once and the tool call still works
    server.tokens = set()
    tool = next(t for t in container.tools.all() if t.name.endswith("__create_page"))
    import asyncio
    from agentx.tools.registry import ToolContext
    ctx = ToolContext(brain=container.settings.get("active_brain"), actor="test", mode="full")
    conn_full = container.connections.get(conn["id"])
    container.connections.update(conn_full["id"], perm="full")
    ok, out = asyncio.run(container.tools.call(ctx, tool.name, {}))
    assert ok and out == "done" and server.refreshed == 1


def test_key_errors_and_manual_client(client, monkeypatch):
    server = FakeServer()
    _fake(monkeypatch, server)
    # a wrong key is reported as a key problem, not as "please sign in"
    conn = client.post("/api/connections", json={"template": "custom", "url": MCP, "secret": "bad"}).json()
    assert conn["status"].startswith("error") and "Key" in conn["status"]
    # changing the key fixes it
    conn = client.put(f"/api/connections/{conn['id']}/key", json={"secret": "tok-1"}).json()
    assert conn["status"] == "ok · 2 tools"
    # Asana-style: no self-registration, so the client the owner created is used
    no_dcr = FakeServer()
    orig = no_dcr.handler

    def handler(req):
        if str(req.url) == "https://auth.example.com/.well-known/oauth-authorization-server":
            return httpx.Response(200, json={"authorization_endpoint": "https://auth.example.com/authorize",
                                             "token_endpoint": "https://auth.example.com/token"})
        return orig(req)
    no_dcr.handler = handler
    _fake(monkeypatch, no_dcr)
    plain = client.post("/api/connections", json={"template": "notion", "url": MCP}).json()
    r = client.post(f"/api/connections/{plain['id']}/login", json={"origin": "http://localhost:8787"})
    assert r.status_code >= 400 and "Client ID" in r.text
    asana = client.post("/api/connections", json={"template": "asana", "url": MCP, "client_id": "mine",
                                                   "client_secret": "s3"}).json()
    r = client.post(f"/api/connections/{asana['id']}/login", json={"origin": "http://localhost:8787"})
    assert parse_qs(urlparse(r.json()["url"]).query)["client_id"] == ["mine"] and not no_dcr.registered
