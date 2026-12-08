"""``agentx``: talk to the AgentX running on this machine from a terminal.

    agentx ask "tóm tắt doanh thu tuần này"         answer streams in the terminal
    agentx ask --agent tro-ly-marketing "viết 3 tiêu đề"
    echo "nội dung" | agentx ask "tóm tắt đoạn này"   piped text is added to the question
    agentx task "Báo cáo tuần" "Tổng hợp doanh thu"   queue background work
    agentx tasks | agentx agents | agentx status

It signs in with the key AgentX keeps in its data folder (``cli-token``), which only works from this machine.
Point it at another data folder with ``AGENTX_DATA_DIR``, or another port with ``--url``.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any

import httpx

from agentx.core.config import Settings


class CliError(Exception):
    pass


def _token(settings: Settings) -> str:
    path = settings.data_dir / "cli-token"
    try:
        return path.read_text(encoding="ascii").strip()
    except OSError as exc:
        raise CliError(f"Không thấy {path}. Hãy mở AgentX ít nhất một lần trên máy này.") from exc


class Client:
    def __init__(self, url: str, token: str) -> None:
        self.http = httpx.Client(base_url=url.rstrip("/") + "/api", headers={"Authorization": f"Bearer {token}"},
                                 timeout=httpx.Timeout(30, read=None))

    def call(self, method: str, path: str, **kw: Any) -> Any:
        try:
            r = self.http.request(method, path, **kw)
        except httpx.ConnectError as exc:
            raise CliError("AgentX chưa chạy. Mở AgentX trước rồi thử lại.") from exc
        if r.status_code >= 400:
            try:
                detail = r.json().get("detail")
            except ValueError:
                detail = r.text[:300]
            raise CliError(f"{r.status_code}: {detail}")
        return r.json() if r.content else None

    def events(self, path: str):
        with self.http.stream("GET", path) as r:
            for line in r.iter_lines():
                if line.startswith("data:"):
                    yield json.loads(line[5:])


def ask(cl: Client, args: argparse.Namespace, out=sys.stdout) -> int:
    text = " ".join(args.text).strip()
    if not sys.stdin.isatty() and args.stdin:
        piped = sys.stdin.read().strip()
        if piped:
            text = f"{text}\n\n{piped}" if text else piped
    if not text:
        raise CliError("Chưa có câu hỏi")
    sid = args.chat or cl.call("POST", "/chat/sessions", json={"title": text[:60], "agent": args.agent})["id"]
    run = cl.call("POST", f"/chat/sessions/{sid}/messages", json={"text": text, "mode": args.mode})["run_id"]
    failed = False
    for ev in cl.events(f"/chat/runs/{run}/events"):
        kind = ev.get("type")
        if kind == "text":
            out.write(ev.get("text", ""))
            out.flush()
        elif kind == "tool_call" and args.verbose:
            out.write(f"\n[tool] {ev.get('name')}\n")
        elif kind == "error":
            failed = True
            sys.stderr.write(f"\nLỗi: {ev.get('message')}\n")
        elif kind in ("final", "done"):
            break
    out.write("\n")
    if args.verbose:
        sys.stderr.write(f"(cuộc trò chuyện {sid})\n")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # Vietnamese in a Windows console
        sys.stderr.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(prog="agentx", description="Ra lệnh cho AgentX từ terminal.")
    p.add_argument("--url", default="", help="mặc định http://127.0.0.1:<cổng AgentX>")
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("ask", help="hỏi và nhận câu trả lời ngay trong terminal")
    a.add_argument("text", nargs="*")
    a.add_argument("--agent", default=None, help="slug của trợ lý")
    a.add_argument("--mode", default="auto", choices=["suggest", "auto", "full"])
    a.add_argument("--chat", default=None, help="nói tiếp trong cuộc trò chuyện có sẵn (id)")
    a.add_argument("--no-stdin", dest="stdin", action="store_false", help="không đọc thêm từ ống dẫn")
    a.add_argument("-v", "--verbose", action="store_true")
    t = sub.add_parser("task", help="giao một việc chạy nền")
    t.add_argument("title")
    t.add_argument("goal", nargs="?", default="")
    t.add_argument("--agent", default="")
    t.add_argument("--priority", default="normal", choices=["low", "normal", "high"])
    sub.add_parser("tasks", help="danh sách việc")
    sub.add_parser("agents", help="danh sách trợ lý")
    sub.add_parser("status", help="AgentX có đang chạy không")
    args = p.parse_args(argv)

    settings = Settings()
    url = args.url or os.environ.get("AGENTX_URL") or f"http://127.0.0.1:{settings.port}"
    try:
        cl = Client(url, _token(settings))
        if args.cmd == "ask":
            return ask(cl, args)
        if args.cmd == "task":
            t = cl.call("POST", "/tasks", json={"title": args.title, "goal": args.goal or args.title,
                                                "agent": args.agent, "priority": args.priority})
            print(f"Đã giao việc #{t['id']}: {t['title']} ({t['status']})")
        elif args.cmd == "tasks":
            tasks = cl.call("GET", "/tasks")["tasks"]
            if not tasks:
                print("Bảng việc đang trống.")
            for t in tasks[:40]:
                print(f"#{t['id']:<4} {t['status']:<10} {t['title']}")
        elif args.cmd == "agents":
            for ag in cl.call("GET", "/agents"):
                print(f"{ag['slug']:<24} {ag['name']}  {ag.get('role', '')}")
        elif args.cmd == "status":
            info = cl.call("GET", "/health")
            print(f"AgentX {info.get('version', '')} đang chạy ở {url}")
        return 0
    except CliError as exc:
        sys.stderr.write(f"{exc}\n")
        return 2


if __name__ == "__main__":
    sys.exit(main())
