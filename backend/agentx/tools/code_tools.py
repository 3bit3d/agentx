"""Tools for API engines working on a coding project. CLI engines (Claude Code, Codex) use their own file tools in
the project folder instead. Every path is relative to the project and cannot leave it."""
from __future__ import annotations

import asyncio
import re
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

from agentx.code.files import ProjectFiles
from agentx.code.terminal import clean_env
from agentx.tools.registry import Tool, ToolContext, schema

if TYPE_CHECKING:
    from agentx.container import Container

S = {"type": "string"}
OUTPUT_MAX = 30_000
SHELL = "PowerShell" if sys.platform == "win32" else "bash"
# Commands that wreck a machine rather than a project. Danger level already needs Full access; this is a seatbelt.
BLOCKED = [r"\brm\s+-[a-z]*r[a-z]*f?\s+(/|~|\*)(\s|$)", r"Remove-Item\b.*\s[A-Za-z]:\\?(\s|$)", r"\bformat\s+[A-Za-z]:",
           r"\bmkfs\b", r"\bdd\s+if=", r"\bshutdown\b", r"\bRestart-Computer\b", r"\bStop-Computer\b",
           r":\(\)\s*\{", r"\bgit\s+push\b.*--force\b", r"\bdiskpart\b", r"\breg\s+delete\b"]

SUMMARY_VI = {
    "code_list": "Xem danh sách tệp trong dự án.",
    "code_read": "Đọc một tệp trong dự án.",
    "code_search": "Tìm chữ trong các tệp của dự án.",
    "code_edit": "Sửa một đoạn trong tệp của dự án.",
    "code_write": "Tạo mới hoặc ghi đè tệp trong dự án.",
    "code_run": "Chạy lệnh (test, build…) trong thư mục dự án.",
}


def _files(ctx: ToolContext) -> ProjectFiles:
    root = ctx.extra.get("project_path")
    if not root:
        raise RuntimeError("This chat is not working on a coding project.")
    return ProjectFiles(Path(root))


def _numbered(text: str, start: int, end: int) -> str:
    lines = text.split("\n")
    end = min(end, len(lines))
    width = len(str(end))
    return "\n".join(f"{str(i).rjust(width)}| {lines[i - 1]}" for i in range(start, end + 1))


def clip(out: str, limit: int = OUTPUT_MAX) -> str:
    if len(out) <= limit:
        return out
    head = int(limit * 0.4)
    return out[:head] + f"\n…({len(out) - limit} characters cut)…\n" + out[-(limit - head):]


def register_code_tools(c: "Container") -> None:
    reg = c.tools

    async def code_list(ctx, a):
        rows = _files(ctx).list(a.get("path", ""))
        return "\n".join(f"{'📁' if r['dir'] else '📄'} {r['path']}{'/' if r['dir'] else ''}"
                         f"{'  (dependencies, skip)' if r['heavy'] else ''}" for r in rows) or "(empty)"

    async def code_read(ctx, a):
        f = _files(ctx).read(a["path"])
        if f.get("binary") or f.get("too_big"):
            return f"{a['path']} is {'binary' if f.get('binary') else 'too big'} ({f['size']} bytes)."
        ctx.extra.setdefault("read", set()).add(f["path"])
        lines = f["content"].split("\n")
        start = max(1, int(a.get("start_line") or 1))
        end = int(a.get("end_line") or min(len(lines), start + 799))
        head = f"{f['path']} ({len(lines)} lines)"
        if end < len(lines) or start > 1:
            head += f", showing {start}-{min(end, len(lines))}"
        return head + "\n" + _numbered(f["content"], start, end)

    async def code_search(ctx, a):
        hits = _files(ctx).search(a["query"], a.get("glob", ""), limit=100, regex=bool(a.get("regex")))
        return "\n".join(f"{h['path']}:{h['line']}: {h['text']}" for h in hits) or "No matches."

    async def code_edit(ctx, a):
        files = _files(ctx)
        f = files.read(a["path"])
        if f.get("binary") or f.get("too_big"):
            raise RuntimeError("Cannot edit a binary or very large file")
        text, old, new = f["content"], a["old_text"].replace("\r\n", "\n"), a["new_text"].replace("\r\n", "\n")
        count = text.count(old) if old else 0
        if count == 0:
            # forgive differences in trailing spaces and indentation width, but only when that finds one place
            pat = r"\n".join(r"[ \t]*" + re.escape(line.strip()) + r"[ \t]*" for line in old.strip("\n").split("\n"))
            matches = list(re.finditer(pat, text))
            if len(matches) != 1:
                raise RuntimeError("old_text was not found exactly. Read the file again and copy the passage exactly.")
            m = matches[0]
            text = text[:m.start()] + new + text[m.end():]
        elif count > 1 and not a.get("replace_all"):
            raise RuntimeError(f"old_text appears {count} times. Include more surrounding lines so it is unique, "
                               "or set replace_all.")
        else:
            text = text.replace(old, new) if a.get("replace_all") else text.replace(old, new, 1)
        res = files.write(a["path"], text, f["version"], f.get("eol"))
        ctx.extra.setdefault("read", set()).add(res["path"])
        return f"Edited {res['path']}."

    async def code_write(ctx, a):
        files = _files(ctx)
        p = files.path(a["path"], for_write=True)
        if p.exists() and files.rel(p) not in ctx.extra.get("read", set()):
            raise RuntimeError("This file exists and you have not read it in this turn. Read it first, or use "
                               "code_edit for a partial change.")
        res = files.write(a["path"], a["content"])
        ctx.extra.setdefault("read", set()).add(res["path"])
        return f"Wrote {res['path']} ({res['size']} bytes)."

    async def code_run(ctx, a):
        files = _files(ctx)
        cmd = a["command"]
        for pat in BLOCKED:
            if re.search(pat, cmd, re.IGNORECASE):
                raise RuntimeError("This command is blocked: it could damage the machine, not just the project.")
        timeout = min(float(a.get("timeout") or 180), 600)
        if sys.platform == "win32":
            argv = ["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", cmd]
        else:
            argv = ["/bin/bash", "-lc", cmd]
        proc = await asyncio.create_subprocess_exec(*argv, cwd=str(files.root), env=clean_env(),
                                                    stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
                                                    stderr=asyncio.subprocess.STDOUT)
        try:
            out, _ = await asyncio.wait_for(proc.communicate(), timeout)
        except asyncio.TimeoutError:
            proc.kill()
            return f"Stopped after {int(timeout)} s (no exit). Long-running servers should be started by the owner."
        return f"exit {proc.returncode}\n" + clip(out.decode("utf-8", "replace"))

    defs: list[tuple[str, str, dict, str, Any]] = [
        ("code_list", "List a folder of the coding project (relative path, empty for the root).",
         schema({"path": S}, []), "read", code_list),
        ("code_read", "Read a text file of the coding project with line numbers (up to 800 lines per call).",
         schema({"path": S, "start_line": {"type": "integer"}, "end_line": {"type": "integer"}}, ["path"]),
         "read", code_read),
        ("code_search", "Search the project's text files (case-insensitive). glob filters file names, e.g. '*.py'.",
         schema({"query": S, "glob": S, "regex": {"type": "boolean"}}, ["query"]), "read", code_search),
        ("code_edit", "Replace one passage of a project file. old_text must be copied exactly from the file and be "
                      "unique (add surrounding lines if needed); replace_all changes every occurrence.",
         schema({"path": S, "old_text": S, "new_text": S, "replace_all": {"type": "boolean"}},
                ["path", "old_text", "new_text"]), "write", code_edit),
        ("code_write", "Create a project file, or overwrite one you have read in this turn.",
         schema({"path": S, "content": S}), "write", code_write),
        ("code_run", f"Run a {SHELL} command in the project folder (tests, build, linters, git status). Not for "
                     "servers that never exit. Timeout in seconds, default 180, max 600.",
         schema({"command": S, "timeout": {"type": "number"}}, ["command"]), "danger", code_run),
    ]
    for name, desc, params, level, fn in defs:
        reg.register(Tool(name, desc, params, level, fn, "code", summary=SUMMARY_VI[name]))
