"""The Tools page shows Vietnamese summaries; the model keeps reading the English descriptions."""


def test_builtin_tools_have_vietnamese_summary(client):
    tools = {t["name"]: t for t in client.get("/api/tools").json()}
    assert tools["datetime_now"]["summary"] == "Xem ngày giờ hiện tại trên máy."
    assert tools["datetime_now"]["description"] == "Current local date and time."
    missing = [n for n, t in tools.items() if t["group"] != "mcp" and t["summary"] == t["description"]]
    assert not missing, f"no Vietnamese summary: {missing}"
