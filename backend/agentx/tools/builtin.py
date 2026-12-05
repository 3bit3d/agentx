"""AgentX's own tools, available to every engine (API engines in process, CLIs via the MCP hub)."""
from __future__ import annotations

import asyncio
import base64
import re
import time
from datetime import datetime
from typing import TYPE_CHECKING, Any

import httpx

from agentx.brain.knowledge import MemoryStore, SkillStore
from agentx.services import cron
from agentx.tools.registry import Tool, ToolContext, schema

if TYPE_CHECKING:
    from agentx.container import Container

S = {"type": "string"}

# What each tool does, in the owner's words. The English ``description`` is what the model reads.
SUMMARY_VI = {
    "datetime_now": "Xem ngày giờ hiện tại trên máy.",
    "brain_search": "Tìm theo nội dung trong các ghi chú của bộ não đang dùng.",
    "brain_read": "Đọc một file trong bộ não theo đường dẫn.",
    "brain_list": "Xem danh sách file trong một thư mục của bộ não.",
    "brain_write": "Tạo mới hoặc ghi đè một file markdown trong bộ não.",
    "memory_save": "Ghi nhớ lâu dài một điều về bạn hoặc công việc của bạn (mỗi lần một ý).",
    "memory_list": "Xem các ký ức đã lưu.",
    "skill_read": "Đọc hướng dẫn đầy đủ của một kỹ năng.",
    "task_create": "Giao việc chạy nền trên bảng Kanban; làm xong sẽ báo vào hộp thông báo.",
    "task_list": "Xem các nhiệm vụ trên bảng Kanban và trạng thái của chúng.",
    "schedule_create": "Đặt việc định kỳ theo lịch (mỗi giờ, mỗi ngày, ngày thường, mỗi tuần, mỗi tháng hoặc cron).",
    "notify_owner": "Gửi một thông báo ngắn vào hộp thông báo của bạn.",
    "reminder_create": "Đặt lời nhắc gửi nguyên văn cho bạn (một lần hoặc lặp lại), qua hộp thông báo và Telegram.",
    "watch_create": "Theo dõi một trang web: báo khi trang đổi, khi xuất hiện một cụm từ hoặc khi giá xuống dưới mức đặt.",
    "watch_list": "Xem các trang đang theo dõi và kết quả lần kiểm tra gần nhất.",
    "web_fetch": "Mở một trang web công khai và lấy nội dung chữ.",
    "image_generate": "Tạo ảnh từ mô tả bằng chữ, lưu vào bộ não và hiện ngay trong câu trả lời.",
    "connections_status": "Xem tình trạng mọi kết nối: kênh khách (Zalo, Messenger, website…), ứng dụng nối qua MCP (Composio, GitHub, Notion…), Telegram của bạn và các mô hình AI.",
    "connection_check": "Kiểm tra lại ngay một kết nối (kênh khách hoặc ứng dụng MCP như Composio) và báo kết quả.",
    "customer_conversations": "Xem các cuộc trò chuyện gần đây với khách và vài tin nhắn mới nhất.",
    "customer_send": "Gửi tin nhắn cho khách trong một cuộc trò chuyện đã có (Zalo, Messenger, Telegram, website…).",
    "run_command": "Chạy lệnh shell trong thư mục bộ não (chỉ ở chế độ Toàn quyền).",
}


def register_builtin(c: "Container") -> None:
    reg = c.tools

    def vault(ctx: ToolContext):
        return c.brains.get(ctx.brain)

    async def now(ctx, a):
        return datetime.now().strftime("%A %Y-%m-%d %H:%M:%S")

    async def brain_search(ctx, a):
        return vault(ctx).search(a["query"], limit=int(a.get("limit", 10)))

    async def brain_read(ctx, a):
        return vault(ctx).read(a["path"])

    async def brain_list(ctx, a):
        return [f"{'📁' if e['type'] == 'dir' else '📄'} {e['path']}" for e in vault(ctx).tree(a.get("path", ""))]

    async def brain_write(ctx, a):
        res = vault(ctx).write(a["path"], a["content"])
        c.bus.publish("brain.changed", {"path": res["path"]})
        return f"Saved {res['path']} ({res['size']} bytes)"

    async def memory_save(ctx, a):
        res = MemoryStore(vault(ctx)).save(a["title"], a["body"], a.get("type", "fact"))
        return f"Remembered: {res['title']} ({res['path']})"

    async def memory_list(ctx, a):
        return [{"title": m["title"], "body": m["body"][:300]} for m in MemoryStore(vault(ctx)).list()]

    async def skill_read(ctx, a):
        return SkillStore(vault(ctx)).get(a["slug"])["body"]

    async def task_create(ctx, a):
        t = c.tasks.create(a["title"], a.get("goal") or a["title"], ctx.brain, a.get("agent") or None,
                           a.get("priority", "normal"))
        c.bus.publish("tasks.changed", {"id": t["id"]})
        return f"Task #{t['id']} queued: {t['title']}"

    async def task_list(ctx, a):
        return [{"id": t["id"], "title": t["title"], "status": t["status"]} for t in c.tasks.list()[:50]]

    async def schedule_create(ctx, a):
        nxt = cron.next_run(a["cron"]).timestamp()
        s = c.schedules.create(a["name"], a["cron"], a["prompt"], ctx.brain, a.get("agent") or None, nxt)
        c.bus.publish("schedules.changed", {"id": s["id"]})
        return (f"Schedule #{s['id']} '{s['name']}' ({cron.describe(s['cron'])}), "
                f"next run {datetime.fromtimestamp(nxt):%Y-%m-%d %H:%M}")

    async def reminder_create(ctx, a):
        """A reminder sent as it is (no AI run), once at a time or on a cron schedule."""
        text = a["text"].strip()
        if a.get("at"):
            when = datetime.fromisoformat(a["at"])
            if when.tzinfo:
                when = when.astimezone().replace(tzinfo=None)
            if when.timestamp() < time.time() - 60:
                raise ValueError("That time has already passed")
            expr, nxt, once = "@once", when.timestamp(), True
        elif a.get("cron"):
            expr, nxt, once = a["cron"], cron.next_run(a["cron"]).timestamp(), False
        else:
            raise ValueError("Give either 'at' (ISO local time) or 'cron'")
        s = c.schedules.create(text[:80], expr, text, ctx.brain, None, nxt, "notify", once)
        c.bus.publish("schedules.changed", {"id": s["id"]})
        when_txt = f"{datetime.fromtimestamp(nxt):%Y-%m-%d %H:%M}"
        return f"Reminder #{s['id']} set: " + (f"once at {when_txt}" if once else f"{cron.describe(expr)}, first {when_txt}")

    async def watch_create(ctx, a):
        w = c.watches.create(a.get("name") or "", a["url"], a.get("mode") or "change", a.get("target") or "",
                             int(a.get("interval_min") or 60))
        result = await c.watches.check(w["id"])
        return f"Watch #{w['id']} '{w['name']}' every {w['interval_min']} min. First check: {result.get('status')}"

    async def watch_list(ctx, a):
        return [{k: w[k] for k in ("id", "name", "url", "mode", "target", "interval_min", "enabled", "last_status")}
                for w in c.watches.list()]

    async def image_generate(ctx, a):
        """Draw an image with the OpenAI Images API (the key saved on the Models page) into attachments/."""
        key = ((c.settings.get("providers") or {}).get("openai") or {}).get("api_key")
        if not key:
            raise ValueError("Image generation needs an OpenAI API key (Models page → OpenAI API)")
        size = a.get("size") or "1024x1024"
        async with httpx.AsyncClient(timeout=180) as client:
            r = await client.post("https://api.openai.com/v1/images/generations",
                                  headers={"Authorization": f"Bearer {key}"},
                                  json={"model": "gpt-image-1", "prompt": a["prompt"], "size": size, "n": 1})
        if r.status_code != 200:
            raise ValueError(f"OpenAI Images HTTP {r.status_code}: {r.text[:300]}")
        b64 = r.json()["data"][0]["b64_json"]
        rel = f"attachments/img-{datetime.now():%Y%m%d-%H%M%S}.png"

        vault(ctx).write_bytes(rel, base64.b64decode(b64))
        return f"Image saved to {rel}. Show it in the answer with ![{a['prompt'][:60]}]({rel})"

    async def notify(ctx, a):
        c.notify("note", a["title"], a.get("body", ""))
        return "Notification sent to the owner's inbox"

    async def web_fetch(ctx, a):
        from agentx.services.watch import FetchError, html_to_text, safe_get
        url = a["url"]
        try:  # every redirect hop is checked, so a public page cannot bounce the fetch to a private address
            status, ctype, body = await safe_get(url)
        except FetchError as exc:
            raise ValueError(str(exc)) from exc
        text = html_to_text(body) if "html" in ctype else body
        return f"HTTP {status} {url}\n\n{text[:15000]}"

    async def run_command(ctx, a):
        proc = await asyncio.create_subprocess_shell(
            a["command"], cwd=str(vault(ctx).root), stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        try:
            out, _ = await asyncio.wait_for(proc.communicate(), timeout=float(a.get("timeout", 120)))
        except asyncio.TimeoutError:
            proc.kill()
            return "Timed out"
        return f"exit {proc.returncode}\n{out.decode(errors='replace')[-12000:]}"

    def _when(ts: float | None) -> str:
        return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M") if ts else "chưa có"

    def _state(acc: dict[str, Any]) -> str:
        st = c.customer_bots.account_status(acc)
        if st.startswith("error"):
            return "LỖI " + st.partition(":")[2].strip()
        return {"connected": "đang kết nối", "ready": "đã xác minh, sẵn sàng", "off": "đang tắt hoặc chưa kết nối",
                "unverified": "chưa xác minh" + (f" ({acc['config'].get('verify_error')})"
                                                 if acc["config"].get("verify_error") else "")}.get(st, st)

    def _account_line(acc: dict[str, Any]) -> str:
        from agentx.channels import CHANNELS
        ch = CHANNELS.get(acc["channel"])
        bot = c.customers.bot(acc["bot_id"]) if acc.get("bot_id") else None
        convs = c.customers.conversations(account_id=acc["id"], limit=500)
        unread = sum(1 for v in convs if v.get("unread"))
        last = max((v.get("last_at") or 0 for v in convs), default=0)
        who = acc["config"].get("display") or acc["config"].get("uid") or ""
        return (f"#{acc['id']} {ch.name if ch else acc['channel']} \"{acc['name']}\"{f' ({who})' if who and who != acc['name'] else ''}: "
                f"{_state(acc)}; chatbot: {bot['name'] + ('' if bot['enabled'] else ' (đang tắt)') if bot else 'chưa gắn'}; "
                f"{len(convs)} cuộc trò chuyện, {unread} chưa đọc; tin gần nhất {_when(last)}")

    def _mcp_line(conn: dict[str, Any]) -> str:
        st = conn.get("status") or "chưa kiểm tra"
        if st.startswith("error"):
            st = "LỖI " + st.partition(":")[2].strip()
        elif st.startswith("login"):
            st = "CHƯA ĐĂNG NHẬP (trang Kết nối MCP › Đăng nhập)"
        else:
            st = st.replace("ok ·", "hoạt động ·")
        perm = {"readonly": "chỉ đọc", "safe": "an toàn", "full": "toàn quyền"}.get(conn.get("perm"), conn.get("perm"))
        return (f"mcp #{conn['id']} {conn['name']} ({conn['template']}): {st}"
                f"{'' if conn['enabled'] else ' (đang tắt)'}; quyền {perm}")

    async def connections_status(ctx, a):
        from agentx.api.routes.system import _statuses
        out = ["KÊNH KHÁCH (kind channel):"]
        accs = c.customers.accounts()
        out += [_account_line(acc) for acc in accs] or ["  chưa có kênh nào (Chatbot > Kết nối kênh)"]
        out.append("ỨNG DỤNG KẾT NỐI QUA MCP (kind mcp):")
        out += [_mcp_line(conn) for conn in c.connections.list()] or ["  chưa có (trang Kết nối: Composio, GitHub, Notion…)"]
        tg = c.settings.get("channels.telegram") or {}
        tg_st = c.telegram.status
        out.append("TELEGRAM CỦA CHỦ: " + ("chưa cài" if not tg.get("token") else
                   "đang kết nối" if tg_st == "connected" else
                   "LỖI " + tg_st.partition(":")[2].strip() if tg_st.startswith("error") else tg_st))
        out.append("MÔ HÌNH AI:")
        providers = await asyncio.to_thread(_statuses, c)
        out += [f"  {p['name']}: {p['status']}" for p in providers if p["id"] != "demo" and (p["ready"] or p.get("installed"))]
        return "\n".join(out)

    async def connection_check(ctx, a):
        kind, cid = a.get("kind") or "channel", int(a["id"])
        if kind == "mcp":
            if not c.connections.get(cid):
                raise ValueError(f"Không có kết nối mcp #{cid}. Dùng connections_status để xem số.")
            conn = await c.connection_service.refresh(cid)
            ok = str(conn.get("status")).startswith("ok")
            return ("Kiểm tra thành công." if ok else "Kiểm tra thất bại.") + "\n" + _mcp_line(conn)
        from agentx.api.routes.inbox import verify_account
        if not c.customers.account(cid):
            raise ValueError(f"Không có kênh khách #{cid}. Dùng connections_status để xem số.")
        res = await verify_account(cid, c)
        head = "Kiểm tra thành công." if res.get("ok") else f"Kiểm tra thất bại: {res.get('error')}"
        return head + "\n" + _account_line(c.customers.account(cid))

    def _chat_kind(conv: dict[str, Any]) -> str:
        """Every channel keys a group, shared channel or public thread as "<place>:<person>"; a private chat has no colon."""
        group = ":" in str(conv.get("external_chat_id") or "") or (conv.get("meta") or {}).get("group")
        return "nhóm" if group else "chat riêng"

    async def customer_conversations(ctx, a):
        rows = c.customers.conversations(account_id=int(a["account_id"]) if a.get("account_id") else None,
                                         unread=bool(a.get("unread_only")), limit=min(int(a.get("limit") or 10), 30))
        if not rows:
            return "Không có cuộc trò chuyện nào."
        out = []
        for v in rows:
            out.append(f"[{v['id']}] {_chat_kind(v)} với {v.get('customer_name') or v.get('title')} qua {v.get('account_name')} "
                       f"({v.get('status')}, {v.get('unread') or 0} chưa đọc, {_when(v.get('last_at'))})")
            for m in c.customers.messages(v["id"])[-4:]:
                out.append(f"    {m['sender']}: {str(m['text'])[:200]}")
        return "\n".join(out)

    async def customer_send(ctx, a):
        vid = int(a["conversation_id"])
        res = await c.customer_bots.send(vid, a["text"])
        conv = res["conversation"] or {}
        who = conv.get("customer_name") or conv.get("title") or f"#{vid}"
        if res["ok"]:
            return f"Đã gửi tin cho {who} ({_chat_kind(conv)}) qua {conv.get('account_name') or 'kênh'}."
        failed = next((m for m in reversed(c.customers.messages(vid)) if m.get("status") == "failed"), None)
        raise ValueError(f"Không gửi được cho {who}: {(failed or {}).get('error') or 'lỗi kênh'}")

    defs: list[tuple[str, str, dict, str, Any, str]] = [
        ("datetime_now", "Current local date and time.", schema({}), "read", now, "core"),
        ("brain_search", "Full-text search over the notes of the current brain.",
         schema({"query": S, "limit": {"type": "integer"}}, ["query"]), "read", brain_search, "brain"),
        ("brain_read", "Read a file of the brain by relative path.", schema({"path": S}), "read", brain_read, "brain"),
        ("brain_list", "List a folder of the brain.", schema({"path": S}, []), "read", brain_list, "brain"),
        ("brain_write", "Create or overwrite a markdown file in the brain (relative path).",
         schema({"path": S, "content": S}), "write", brain_write, "brain"),
        ("memory_save", "Save a long-term memory about the user or their work (one fact per call).",
         schema({"title": S, "body": S, "type": {"type": "string", "enum": ["fact", "preference", "project"]}},
                ["title", "body"]), "write", memory_save, "memory"),
        ("memory_list", "List saved memories.", schema({}), "read", memory_list, "memory"),
        ("skill_read", "Read the full instructions of a skill by slug.", schema({"slug": S}), "read", skill_read,
         "brain"),
        ("task_create", "Queue background work on the Kanban board; it runs on its own and reports to the inbox.",
         schema({"title": S, "goal": S, "agent": S, "priority": {"type": "string", "enum": ["low", "normal", "high"]}},
                ["title", "goal"]), "write", task_create, "work"),
        ("task_list", "List Kanban tasks and their status.", schema({}), "read", task_list, "work"),
        ("schedule_create", "Create a recurring job. cron is 5 fields (min hour day month weekday) or "
                            "@hourly/@daily/@weekdays/@weekly/@monthly.",
         schema({"name": S, "cron": S, "prompt": S, "agent": S}, ["name", "cron", "prompt"]), "write",
         schedule_create, "work"),
        ("notify_owner", "Send a short notification to the owner's inbox.",
         schema({"title": S, "body": S}, ["title"]), "write", notify, "work"),
        ("reminder_create", "Remind the owner of something: the text is sent as it is (inbox and Telegram), no AI "
                            "run. Use 'at' (ISO local time, e.g. 2026-12-04T08:30) for once, or 'cron' to repeat.",
         schema({"text": S, "at": S, "cron": S}, ["text"]), "write", reminder_create, "work"),
        ("watch_create", "Watch a public web page and tell the owner when it changes (mode change), when a phrase "
                         "appears (mode contains, target = phrase) or when the price drops to a number (mode below, "
                         "target = number). Checks every interval_min minutes (5 or more).",
         schema({"url": S, "name": S, "mode": {"type": "string", "enum": ["change", "contains", "below"]},
                 "target": S, "interval_min": {"type": "number"}}, ["url"]), "write", watch_create, "work"),
        ("watch_list", "List watched web pages and their latest status.", schema({}), "read", watch_list, "work"),
        ("web_fetch", "Fetch a public web page and return its text.", schema({"url": S}), "read", web_fetch, "web"),
        ("image_generate", "Create an image from a text description; it is saved in the brain and can be shown "
                           "in the answer with markdown.",
         schema({"prompt": S, "size": {"type": "string", "enum": ["1024x1024", "1536x1024", "1024x1536"]}},
                ["prompt"]), "write", image_generate, "media"),
        ("connections_status", "Status of every connection the owner set up: customer messaging channels (personal "
                               "Zalo, Zalo OA, Messenger, Telegram bots, website chat…), MCP app connections (Composio, "
                               "Zapier, GitHub, Notion…), the owner's Telegram and the AI model providers.",
         schema({}), "read", connections_status, "connections"),
        ("connection_check", "Re-check one connection now. kind 'channel' for a customer channel or 'mcp' for an app "
                             "connection such as Composio; id from connections_status.",
         schema({"kind": {"type": "string", "enum": ["channel", "mcp"]}, "id": {"type": "integer"}}, ["kind", "id"]),
         "read", connection_check, "connections"),
        ("customer_conversations", "Recent customer conversations with their latest messages; each line says "
                                   "whether it is a private chat (chat riêng) or a group (nhóm). Optional account_id, "
                                   "unread_only, limit (max 30).",
         schema({"account_id": {"type": "integer"}, "unread_only": {"type": "boolean"}, "limit": {"type": "integer"}}, []),
         "read", customer_conversations, "connections"),
        ("customer_send", "Send a text message to a customer in an existing conversation through its channel "
                          "(Zalo, Messenger, Telegram, website chat…). conversation_id from customer_conversations; "
                          "check there whether it is a private chat or a group before sending. "
                          "Only when the owner asked for it.",
         schema({"conversation_id": {"type": "integer"}, "text": S}), "write", customer_send, "connections"),
        ("run_command", "Run a shell command inside the brain folder (Full access mode only).",
         schema({"command": S, "timeout": {"type": "number"}}, ["command"]), "danger", run_command, "system"),
    ]
    for name, desc, params, level, fn, group in defs:
        reg.register(Tool(name, desc, params, level, fn, group, summary=SUMMARY_VI.get(name, "")))
