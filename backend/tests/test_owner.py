"""You on your own chat apps: commands from a chat marked as yourself, notifications out, quiet hours."""
import asyncio
import time

import pytest

from agentx.channels import CHANNELS, Inbound
from agentx.core.errors import AppError
from agentx.services.owner import in_window


@pytest.fixture
def zalo(container, monkeypatch):
    sent = []

    async def fake_send(account, chat_id, text, meta):
        sent.append((chat_id, text))
        return "m"

    monkeypatch.setattr(CHANNELS["zalo_personal"], "send", fake_send)
    acc = container.customers.create_account("zalo_personal", "Zalo shop", None, {}, {})
    cid = container.customers.find_or_create_customer(acc["id"], "me", "Minh")
    mine = container.customers.open_conversation(acc["id"], "me", cid, "Minh", "auto")
    group = container.customers.open_conversation(acc["id"], "g123:me", cid, "Nhóm", "auto")
    return acc, mine, group, sent


def test_in_window():
    assert in_window("22:00", "07:00", 23 * 60) and in_window("22:00", "07:00", 6 * 60 + 59)
    assert not in_window("22:00", "07:00", 7 * 60) and not in_window("22:00", "07:00", 12 * 60)
    assert in_window("12:00", "13:30", 12 * 60 + 45) and not in_window("12:00", "13:30", 14 * 60)
    assert not in_window("09:00", "09:00", 9 * 60)


def test_mark_yourself_and_get_notifications(container, zalo):
    acc, mine, group, sent = zalo
    with pytest.raises(AppError):
        container.owner.add_from_conversation(group["id"])  # a group is never "you"
    ct = container.owner.add_from_conversation(mine["id"])
    assert ct["key"] == f"{acc['id']}:me" and ct["notify"] and container.owner.is_owner(acc["id"], "me")

    asyncio.run(container.push("schedule", "Báo cáo tuần", "Doanh thu 12 triệu"))
    assert sent == [("me", "Báo cáo tuần\n\nDoanh thu 12 triệu")]
    container.owner.update(ct["key"], False)
    asyncio.run(container.push("schedule", "Lần hai", ""))
    assert len(sent) == 1
    container.owner.remove(ct["key"])
    assert not container.owner.contacts()


def test_quiet_hours_hold_then_summarise(container, zalo):
    acc, mine, group, sent = zalo
    container.owner.add_from_conversation(mine["id"])
    now = time.localtime()
    start = f"{now.tm_hour:02d}:00"
    end = f"{(now.tm_hour + 1) % 24:02d}:00"
    container.owner.save_quiet({"enabled": True, "start": start, "end": end})
    assert container.owner.is_quiet()
    asyncio.run(container.push("watch", "Giá đối thủ giảm", "..."))
    asyncio.run(container.push("reminder", "⏰ Gọi khách", ""))  # your own reminders still come through
    assert sent == [("me", "⏰ Gọi khách")] and len(container.owner.held()) == 1
    asyncio.run(container.owner.tick())  # still quiet: nothing yet
    assert len(sent) == 1
    container.owner.save_quiet({"enabled": False})
    asyncio.run(container.owner.tick())
    assert "1 thông báo" in sent[-1][1] and "Giá đối thủ giảm" in sent[-1][1] and not container.owner.held()
    with pytest.raises(AppError):
        container.owner.save_quiet({"start": "25:00"})


def test_message_from_yourself_skips_the_bot(container, zalo, monkeypatch):
    acc, mine, group, sent = zalo
    container.owner.add_from_conversation(mine["id"])
    handled = []

    async def fake_handle(account, ev):
        handled.append(ev.text)

    monkeypatch.setattr(container.owner, "handle", fake_handle)

    async def go():
        await container.customer_bots.receive(container.customers.account(acc["id"], secrets=True),
                                              Inbound("me", "me", "báo cáo doanh thu hôm nay", "Minh", "x1"))
        await asyncio.sleep(0)

    before = len(container.customers.messages(mine["id"]))
    asyncio.run(go())
    assert handled == ["báo cáo doanh thu hôm nay"]
    assert len(container.customers.messages(mine["id"])) == before  # not stored as a customer message


def test_owner_turn_answers_in_the_chat(container, zalo):
    acc, mine, group, sent = zalo
    container.owner.add_from_conversation(mine["id"])
    account = container.customers.account(acc["id"], secrets=True)
    asyncio.run(container.owner.handle(account, Inbound("me", "me", "xin chào", "Minh", "x2")))
    assert sent and sent[-1][0] == "me" and sent[-1][1]
    asyncio.run(container.owner.handle(account, Inbound("me", "me", "/new", "Minh", "x3")))
    assert sent[-1][1] == "Đã bắt đầu cuộc trò chuyện mới."
