"""Tool plugins: drop a Python file in the ``plugins`` folder and every model gets new tools.

A plugin is ``plugins/<name>.py`` or ``plugins/<name>/plugin.py``. It marks its functions with ``@tool``::

    from agentx.plugins import tool

    @tool("Weather now in a city.", level="read")
    async def weather(city: str) -> str:
        ...

Parameters come from the type hints (str, int, float, bool, list). A function that takes ``ctx`` also gets the
call's context (brain name, who is calling). Plain (non-async) functions run in a worker thread.

Safety: a plugin is code, so nothing is imported until you turn it on, and it is turned off again on its own
when its file changes, until you look at it and turn it on again.
"""
from __future__ import annotations

import ast
import asyncio
import hashlib
import importlib.util
import inspect
import logging
import sys
import traceback
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, get_type_hints

from agentx.core.errors import AppError, NotFound
from agentx.tools.registry import LEVELS, Tool, ToolContext

if TYPE_CHECKING:
    from agentx.container import Container

log = logging.getLogger("agentx.plugins")
ENABLED = "plugins.enabled"  # {name: sha256 of the files you approved}
TYPES = {str: "string", int: "integer", float: "number", bool: "boolean", list: "array", dict: "object"}
README = """# Plugin công cụ cho AgentX

Mỗi tệp `.py` ở đây (hoặc thư mục có `plugin.py`) là một plugin. Bật nó ở trang Công cụ, mọi model sẽ dùng được.
Plugin là mã chạy trên máy bạn: chỉ thả vào đây mã bạn tin. Sửa tệp thì plugin tự tắt, chờ bạn bật lại.

```python
from agentx.plugins import tool


@tool("Đổi độ C sang độ F.", level="read")
def c_to_f(celsius: float) -> str:
    return f"{celsius * 9 / 5 + 32:.1f} F"
```

level: "read" (chỉ đọc), "write" (ghi dữ liệu), "danger" (lệnh nguy hiểm, chỉ chạy ở chế độ Toàn quyền).
"""

_collected: list[dict[str, Any]] | None = None


def tool(description: str, level: str = "read", name: str = "") -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Mark a plugin function as a tool."""
    if level not in LEVELS:
        raise ValueError(f"level must be one of {', '.join(LEVELS)}")

    def mark(fn: Callable[..., Any]) -> Callable[..., Any]:
        if _collected is not None:
            _collected.append({"fn": fn, "description": description, "level": level, "name": name or fn.__name__})
        return fn
    return mark


def params_of(fn: Callable[..., Any]) -> dict[str, Any]:
    try:
        hints = get_type_hints(fn)
    except Exception:  # noqa: BLE001 - a hint that cannot be resolved is treated as text
        hints = {}
    props: dict[str, Any] = {}
    required = []
    for p in inspect.signature(fn).parameters.values():
        if p.name == "ctx" or p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        hint = hints.get(p.name, str)
        props[p.name] = {"type": TYPES.get(getattr(hint, "__origin__", hint), "string")}
        if p.default is p.empty:
            required.append(p.name)
    return {"type": "object", "properties": props, "required": required}


def _files(path: Path) -> list[Path]:
    return sorted(p for p in path.rglob("*.py") if "__pycache__" not in p.parts) if path.is_dir() else [path]


def _digest(path: Path) -> str:
    h = hashlib.sha256()
    for f in _files(path):
        h.update(f.name.encode() + b"\0" + f.read_bytes())
    return h.hexdigest()


def _declared(entry: Path) -> tuple[str, list[str]]:
    """Docstring and tool names, read without running the file."""
    try:
        tree = ast.parse(entry.read_text(encoding="utf-8", errors="replace"))
    except SyntaxError as exc:
        return f"Lỗi cú pháp: {exc}", []
    names = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for d in node.decorator_list:
                call = d if isinstance(d, ast.Call) else None
                fn = call.func if call else d
                if (isinstance(fn, ast.Name) and fn.id == "tool") or (isinstance(fn, ast.Attribute) and fn.attr == "tool"):
                    named = next((k.value.value for k in (call.keywords if call else []) if k.arg == "name"
                                  and isinstance(k.value, ast.Constant)), None)
                    names.append(str(named or node.name))
    return (ast.get_docstring(tree) or "").strip(), names


class PluginService:
    def __init__(self, c: "Container") -> None:
        self.c = c
        self.folder: Path = c.config.data_dir / "plugins"
        self.loaded: dict[str, list[Tool]] = {}
        self.errors: dict[str, str] = {}

    # ---- the folder ----------------------------------------------------------------------------
    def _ensure(self) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        readme = self.folder / "README.md"
        if not readme.exists():
            readme.write_text(README, encoding="utf-8")

    def _found(self) -> dict[str, tuple[Path, Path]]:
        """name -> (what to hash, the file to import)."""
        self._ensure()
        out: dict[str, tuple[Path, Path]] = {}
        for p in sorted(self.folder.iterdir()):
            if p.name.startswith((".", "_")):
                continue
            if p.is_file() and p.suffix == ".py":
                out[p.stem] = (p, p)
            elif p.is_dir() and (p / "plugin.py").is_file():
                out[p.name] = (p, p / "plugin.py")
        return out

    def list(self) -> dict[str, Any]:
        approved = self.c.settings.get(ENABLED) or {}
        items = []
        for name, (path, entry) in self._found().items():
            doc, declared = _declared(entry)
            digest = _digest(path)
            state = "off"
            if name in approved:
                state = "changed" if approved[name] != digest else ("error" if name in self.errors else "on")
            items.append({"name": name, "file": str(entry), "description": doc.splitlines()[0] if doc else "",
                          "tools": [t.name for t in self.loaded.get(name, [])] or declared, "state": state,
                          "error": self.errors.get(name, "")})
        return {"folder": str(self.folder), "plugins": items}

    # ---- turning on and off ---------------------------------------------------------------------
    def set_enabled(self, name: str, enabled: bool) -> dict[str, Any]:
        found = self._found()
        if name not in found:
            raise NotFound("Không tìm thấy plugin")
        approved = dict(self.c.settings.get(ENABLED) or {})
        if enabled:
            approved[name] = _digest(found[name][0])
        else:
            approved.pop(name, None)
        self.c.settings.set(ENABLED, approved)
        self.reload()
        return self.list()

    def reload(self) -> None:
        """Import every plugin that is on and whose files are the ones you approved."""
        approved = self.c.settings.get(ENABLED) or {}
        found = self._found()
        self.loaded, self.errors = {}, {}
        builtin = {t.name for t in self.c.tools.all() if not t.group.startswith("plugin:")}
        for name, sha in approved.items():
            if name not in found or _digest(found[name][0]) != sha:
                continue
            try:
                tools = self._import(name, found[name][1])
            except Exception as exc:  # noqa: BLE001 - a broken plugin must not stop AgentX
                self.errors[name] = "".join(traceback.format_exception_only(type(exc), exc)).strip()[-600:]
                log.warning("plugin %s failed to load: %s", name, exc)
                continue
            for t in tools:
                if t.name in builtin:
                    t.name = f"{name}_{t.name}"
            self.loaded[name] = tools

    def _import(self, name: str, entry: Path) -> list[Tool]:
        global _collected
        mod_name = f"agentx_plugin_{name}"
        spec = importlib.util.spec_from_file_location(mod_name, entry,
                                                      submodule_search_locations=[str(entry.parent)]
                                                      if entry.name == "plugin.py" else None)
        if not spec or not spec.loader:
            raise AppError("Không nạp được tệp")
        module = importlib.util.module_from_spec(spec)
        sys.modules.pop(mod_name, None)
        _collected = []
        try:
            spec.loader.exec_module(module)
            marked = _collected
        finally:
            _collected = None
        if not marked:
            raise AppError("Plugin không khai báo công cụ nào (dùng @tool)")
        return [self._wrap(name, m) for m in marked]

    def _wrap(self, plugin: str, m: dict[str, Any]) -> Tool:
        fn = m["fn"]
        wants_ctx = "ctx" in inspect.signature(fn).parameters

        async def handler(ctx: ToolContext, args: dict[str, Any]) -> Any:
            kwargs = {**args, **({"ctx": ctx} if wants_ctx else {})}
            if inspect.iscoroutinefunction(fn):
                return await fn(**kwargs)
            return await asyncio.to_thread(fn, **kwargs)

        tool_name = "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in m["name"])[:60]
        return Tool(tool_name, m["description"], params_of(fn), m["level"], handler, f"plugin:{plugin}",
                    summary=f"Plugin {plugin}: {m['description']}")

    def tools(self) -> list[Tool]:
        return [t for tools in self.loaded.values() for t in tools]
