"""The assistant can see and re-check every connection: customer channels (Zalo…) and MCP apps (Composio…)."""
import asyncio

from agentx.tools.registry import ToolContext


def _call(container, name, args=None):
    ctx = ToolContext(brain=container.settings.get("active_brain"), actor="test", mode="auto")
    return asyncio.run(container.tools.call(ctx, name, args or {}))


def test_connection_tools(container):
    ok, out = _call(container, "connections_status")
    assert ok and "chưa có kênh nào" in out and "MÔ HÌNH AI" in out

    bot = container.customers.save_bot(None, "Bot bán hàng", container.settings.get("active_brain"), "", True, {})
    acc = container.customers.create_account("zalo_personal", "Zalo shop", bot["id"], {}, {})
    container.customer_bots.status[acc["id"]] = "error: Zalo Web đang mở ở nơi khác"
    cid = container.customers.find_or_create_customer(acc["id"], "u1", "Lan")
    conv = container.customers.open_conversation(acc["id"], "u1", cid, "Lan", "auto")
    container.customers.add_message(conv["id"], "customer", "còn hàng không ạ")
    conn = container.connections.create("Composio", "composio", "http://127.0.0.1:9/mcp", {}, "full")

    ok, out = _call(container, "connections_status")
    assert ok and f"#{acc['id']}" in out and "LỖI Zalo Web đang mở ở nơi khác" in out and "Bot bán hàng" in out
    assert f"mcp #{conn['id']} Composio" in out and "chưa kiểm tra" in out

    ok, out = _call(container, "connection_check", {"kind": "channel", "id": acc["id"]})  # no QR session yet
    assert ok and "Kiểm tra thất bại" in out and "Phiên đăng nhập" in out
    ok, out = _call(container, "connection_check", {"kind": "mcp", "id": conn["id"]})  # nothing listens there
    assert ok and "Kiểm tra thất bại" in out and "LỖI" in out
    assert not _call(container, "connection_check", {"kind": "channel", "id": 999})[0]

    ok, out = _call(container, "customer_conversations", {"limit": 5})
    assert ok and "chat riêng với Lan" in out and "còn hàng không ạ" in out


def test_customer_send(container, monkeypatch):
    from agentx.channels import CHANNELS
    sent = []

    async def fake_send(account, chat_id, text, meta):
        sent.append((chat_id, text))
        return "m1"

    monkeypatch.setattr(CHANNELS["zalo_personal"], "send", fake_send)
    acc = container.customers.create_account("zalo_personal", "Zalo shop", None, {}, {})
    cid = container.customers.find_or_create_customer(acc["id"], "u1", "Lan")
    conv = container.customers.open_conversation(acc["id"], "u1", cid, "Lan", "auto")

    ok, out = _call(container, "customer_send", {"conversation_id": conv["id"], "text": "Bản tin hôm nay"})
    assert ok and "Đã gửi tin cho Lan (chat riêng)" in out and sent == [("u1", "Bản tin hôm nay")]
    assert container.customers.messages(conv["id"])[-1]["text"] == "Bản tin hôm nay"
    assert not _call(container, "customer_send", {"conversation_id": 999, "text": "x"})[0]

    # a group conversation (Telegram, Zalo OA, Discord… key it "<group>:<person>") is labelled as a group
    group = container.customers.open_conversation(acc["id"], "-100123:u1", cid, "Nhóm khách", "auto")
    ok, out = _call(container, "customer_send", {"conversation_id": group["id"], "text": "Chào cả nhóm"})
    assert ok and "(nhóm)" in out
    ok, out = _call(container, "customer_conversations", {"limit": 5})
    assert f"[{group['id']}] nhóm với" in out and f"[{conv['id']}] chat riêng với" in out
