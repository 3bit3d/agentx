"""Tool plugins: a Python file in the plugins folder adds tools, only once the owner turns it on."""
import asyncio

from agentx.tools.registry import ToolContext

PLUGIN = '''"""Đổi đơn vị đo."""
from agentx.plugins import tool


@tool("Celsius to Fahrenheit.")
def c_to_f(celsius: float, digits: int = 1) -> str:
    return f"{celsius * 9 / 5 + 32:.{digits}f} F"


@tool("Who is calling.", level="write", name="datetime_now")
async def whoami(ctx) -> str:
    return ctx.actor
'''


def _ctx(container, mode="auto"):
    return ToolContext(brain=container.settings.get("active_brain"), actor="test", mode=mode)


def test_plugin_off_until_turned_on_and_off_again_when_changed(client, container):
    folder = container.plugins.folder
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "units.py").write_text(PLUGIN, encoding="utf-8")
    listed = client.get("/api/plugins").json()
    p = listed["plugins"][0]
    assert p["name"] == "units" and p["state"] == "off" and p["tools"] == ["c_to_f", "datetime_now"]
    assert p["description"] == "Đổi đơn vị đo." and (folder / "README.md").exists()
    assert container.tools.get("c_to_f") is None  # nothing imported yet

    p = client.put("/api/plugins/units/enabled", json={"enabled": True}).json()["plugins"][0]
    assert p["state"] == "on" and p["tools"] == ["c_to_f", "units_datetime_now"]  # datetime_now is a built-in tool
    tool = container.tools.get("c_to_f")
    assert tool.parameters["required"] == ["celsius"] and tool.parameters["properties"]["digits"]["type"] == "integer"
    assert asyncio.run(container.tools.call(_ctx(container), "c_to_f", {"celsius": 100})) == (True, "212.0 F")
    assert asyncio.run(container.tools.call(_ctx(container), "units_datetime_now", {})) == (True, "test")
    ok, msg = asyncio.run(container.tools.call(_ctx(container, "suggest"), "units_datetime_now", {}))
    assert not ok and "Permission denied" in msg

    (folder / "units.py").write_text(PLUGIN + "\n# changed\n", encoding="utf-8")
    p = client.post("/api/plugins/reload").json()["plugins"][0]
    assert p["state"] == "changed" and container.tools.get("c_to_f") is None


def test_broken_plugin_is_reported_not_fatal(client, container):
    folder = container.plugins.folder
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "broken.py").write_text("raise RuntimeError('boom')\n", encoding="utf-8")
    (folder / "empty.py").write_text("x = 1\n", encoding="utf-8")
    client.put("/api/plugins/broken/enabled", json={"enabled": True})
    got = {p["name"]: p for p in client.put("/api/plugins/empty/enabled", json={"enabled": True}).json()["plugins"]}
    assert got["broken"]["state"] == "error" and "boom" in got["broken"]["error"]
    assert got["empty"]["state"] == "error" and "@tool" in got["empty"]["error"]
    assert client.get("/api/tools").status_code == 200
