"""A run missed while AgentX was off: made up when it comes back, unless the next regular run is close."""
import asyncio
import time
from datetime import datetime, timedelta


def daily_at(dt: datetime) -> str:
    return f"{dt.minute} {dt.hour} * * *"


def test_missed_run(client, container, monkeypatch):
    ran = []

    async def fake_run(s):
        ran.append(s["id"])
        return True, "ok"

    monkeypatch.setattr(container.scheduler, "run_schedule", fake_run)

    # daily at (now + 1 h): yesterday's run was missed, today's comes soon, so the make-up run is skipped
    soon = client.post("/api/schedules", json={"name": "Bản tin", "prompt": "x",
                                                "cron": daily_at(datetime.now() + timedelta(hours=1))}).json()
    # daily at (now + 10 h): the next run is far away, so the missed one is made up now
    far = client.post("/api/schedules", json={"name": "Báo cáo", "prompt": "x",
                                               "cron": daily_at(datetime.now() + timedelta(hours=10))}).json()
    yesterday = time.time() - 23 * 3600
    for s in (soon, far):
        container.schedules.update(s["id"], next_run_at=yesterday)

    async def tick():
        await container.scheduler.tick()
        await asyncio.sleep(0)

    asyncio.run(tick())
    assert ran == [far["id"]]
    skipped = container.schedules.get(soon["id"])
    assert skipped["last_status"].startswith("skipped:")
    assert skipped["next_run_at"] > time.time() + 3000  # moved on to today's run

    # a run that is only a few seconds late (a normal tick) still runs
    container.schedules.update(soon["id"], next_run_at=time.time() - 20)
    asyncio.run(tick())
    assert ran == [far["id"], soon["id"]]
