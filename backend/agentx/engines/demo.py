"""Offline engine: needs no key, used for first run and for tests.

It is a real step engine: when the user writes "remember: X" it calls the ``memory_save``
tool, "task: X" calls ``task_create``, "search: X" calls ``brain_search``. That keeps the
whole tool loop testable without a network.
"""
from __future__ import annotations

import asyncio
import json
import re
from collections.abc import AsyncIterator

from agentx.engines.base import Event, Message, ToolSpec

COMMANDS = {
    "remember": ("memory_save", lambda x: {"title": x[:60], "body": x}),
    "task": ("task_create", lambda x: {"title": x[:80], "goal": x}),
    "search": ("brain_search", lambda x: {"query": x}),
}

# "blocks" shows every interactive card the web chat can draw (see services/cards.py).
DEMO_BLOCKS = (
    "Here is what the web chat can draw.\n\n"
    '<!-- AGENTX_CARD: {"type": "stats", "title": "This week", "items": [{"label": "Notes", "value": 128, '
    '"delta": "+12%"}, {"label": "Tasks done", "value": 9, "delta": "-1"}, {"label": "Tokens", "value": "48K"}]} -->\n'
    '<!-- AGENTX_CARD: {"type": "chart", "title": "Messages per day", "kind": "bar", "labels": ["Mon", "Tue", "Wed", '
    '"Thu", "Fri"], "series": [{"name": "Messages", "data": [4, 9, 6, 12, 7]}]} -->\n'
    '<!-- AGENTX_ASK: {"question": "What next?", "options": [{"label": "Summarise my notes", "desc": "Read the brain '
    'and write a short summary"}, {"label": "Plan tomorrow"}]} -->'
)


class DemoEngine:
    agentic = False
    provider = "demo"

    def __init__(self, model: str = "demo") -> None:
        self.model = model

    async def step(self, system: str, messages: list[Message], tools: list[ToolSpec]) -> AsyncIterator[Event]:
        last = messages[-1]
        names = {t.name for t in tools}
        if last.role == "user":
            m = re.match(r"^\s*(remember|task|search)\s*:\s*(.+)$", last.content, flags=re.I | re.S)
            if m and COMMANDS[m.group(1).lower()][0] in names:
                tool, build = COMMANDS[m.group(1).lower()]
                yield {"type": "text", "text": f"Running `{tool}`…\n\n"}
                yield {"type": "usage", "input_tokens": len(system + last.content) // 4, "output_tokens": 8}
                yield {"type": "tool_call", "id": "demo_1", "name": tool, "args": build(m.group(2).strip())}
                return
            seen = f" kèm {len(last.images)} ảnh" if last.images else ""
            if re.match(r"^\s*blocks\s*$", last.content, flags=re.I):
                reply = DEMO_BLOCKS
            elif '"score": <integer 1-10>' in last.content:
                # the task judge (services/agents.py): a first attempt scores 5, a retry with notes scores 8
                retried = "(Lần làm lại)" in last.content
                reply = json.dumps({"score": 8 if retried else 5, "lesson": "" if retried else
                                    "Luôn kèm số liệu và nguồn cụ thể trong báo cáo.",
                                    "notes": "Đã sửa đủ ý." if retried else "Báo cáo còn chung chung, thiếu số liệu."},
                                   ensure_ascii=False)
            elif '{"steps": [' in last.content:
                # a team lead planning: hand the first steps to the listed members, the last one builds on the rest
                ids = re.findall(r"^- `([^`]+)`", last.content, flags=re.M) or ["lead"]
                steps = [{"title": f"Phần {i + 1}", "agent": a, "instructions": f"Làm phần {i + 1} của việc.",
                          "after": []} for i, a in enumerate(ids[:2])]
                steps.append({"title": "Hoàn thiện", "agent": ids[-1], "instructions": "Ghép và hoàn thiện.",
                              "after": list(range(1, len(steps) + 1))})
                reply = json.dumps({"steps": steps}, ensure_ascii=False)
            elif "You keep a short CRM profile of one customer" in last.content:
                said = [ln.split("CUSTOMER: ", 1)[1] for ln in last.content.splitlines() if "CUSTOMER: " in ln]
                reply = json.dumps({"summary": f"Khách đã nhắn {len(said)} tin, gần nhất: {said[-1][:120] if said else ''}",
                                    "needs": ["Hỏi thông tin sản phẩm"], "stage": "interested",
                                    "next_step": "Gửi báo giá", "language": "vi"}, ensure_ascii=False)
            elif "Write your next reply to the customer." in last.content:
                # a customer bot (services/customers.py): answer from the knowledge it was given, hand off refunds
                said = [ln[10:] for ln in last.content.splitlines() if ln.startswith("CUSTOMER: ")]
                q = said[-1].strip() if said else ""
                know = system.split("# KNOWLEDGE (from the owner's documents)\n", 1)[-1].split("\n\n# CONTEXT", 1)[0]
                facts = [ln for ln in know.splitlines()[1:] if ln.strip() and not ln.startswith(("#", "["))]
                if re.search(r"hoàn tiền|refund|khiếu nại", q, flags=re.I):
                    reply = "Dạ, việc này cần nhân viên hỗ trợ trực tiếp ạ.\n[HANDOFF] Khách hỏi về hoàn tiền"
                elif q.lower().strip(" .!") in ("ok", "cảm ơn", "thanks", "👍"):
                    reply = "[SILENT]"
                elif facts and "(nothing relevant found)" not in know:
                    reply = f"Dạ, theo thông tin của shop: {facts[0].strip()[:300]}"
                else:
                    reply = f"Chào bạn! Mình là bot thử (demo), đã nhận câu hỏi: “{q[:200]}”."
            elif '{"lesson": "..."}' in last.content:
                reply = json.dumps({"lesson": "Trả lời ngắn gọn, đi thẳng vào ý chính."}, ensure_ascii=False)
            else:
                redo = "(Lần làm lại) " if "A reviewer scored your previous attempt" in last.content else ""
                reply = (f"{redo}**Demo engine** received{seen}: “{last.content.strip()[:400]}”.\n\n"
                     "Connect a real model on the **Models** page (Claude Code, OpenAI, Gemini, OpenRouter…). "
                     "Try `remember: …`, `task: …`, `search: …` or `blocks` to see tools and cards working.")
        else:
            reply = f"Done. Tool result:\n\n```\n{last.content[:1500]}\n```"
        for word in re.findall(r"\S+\s*", reply):
            await asyncio.sleep(0.004)
            yield {"type": "text", "text": word}
        yield {"type": "usage", "input_tokens": len(system) // 4, "output_tokens": len(reply) // 4}
