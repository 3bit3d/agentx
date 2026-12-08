"""Work stopped by a plan limit waits for the reset instead of failing."""
import asyncio
import time

from agentx.services import limits


def test_is_limit_error():
    for text in ("Claude AI usage limit reached|1733400000", "You've hit your usage limit. Try again in 2h 5m.",
                 "5-hour limit reached ∙ resets 3pm", "HTTP 429 Too Many Requests", "insufficient_quota"):
        assert limits.is_limit_error(text), text
    for text in ("", "File not found", "Permission denied: run_command"):
        assert not limits.is_limit_error(text), text


def test_resume_at():
    now = 1_800_000_000.0
    assert limits.resume_at("usage limit reached|1800003600", now=now) == 1800003600 + limits.MARGIN
    assert limits.resume_at("limit reached|1800003600000", now=now) == 1800003600 + limits.MARGIN
    assert limits.resume_at("You've hit your usage limit. Try again in 2h 15m", now=now) == now + 8100 + limits.MARGIN
    plan = {"claude-cli": {"windows": [{"used": 100, "resets_at": now + 600}, {"used": 40, "resets_at": now + 86400}]}}
    assert limits.resume_at("rate limit", plan, now=now) == now + 600 + limits.MARGIN
    assert limits.resume_at("rate limit", {}, now=now) == now + limits.FALLBACK
    assert limits.resume_at("limit reached|1700000000", now=now) == now + limits.FALLBACK  # a time already past


def test_task_and_schedule_wait(container, monkeypatch):
    async def limited(*a, **k):
        return False, "Claude AI usage limit reached|%d" % int(time.time() + 3600)

    monkeypatch.setattr(container.chat_service, "complete", limited)
    brain = container.settings.get("active_brain")
    t = container.tasks.create("Báo cáo", "Viết báo cáo", brain, None, "normal")
    claimed = container.tasks.claim_next()
    asyncio.run(container.dispatcher.run_task(claimed))
    got = container.tasks.get(t["id"])
    assert got["status"] == "queued" and got["run_after"] > time.time() + 3000 and "Hết hạn mức" in got["error"]
    assert container.tasks.claim_next() is None  # waits for the reset

    s = container.schedules.create("Bản tin", "0 9 * * *", "viết bản tin", brain, None, time.time() + 86400)
    ok, _ = asyncio.run(container.scheduler.run_schedule(container.schedules.get(s["id"])))
    got = container.schedules.get(s["id"])
    assert not ok and got["enabled"] and got["last_status"].startswith("waiting")
    assert got["next_run_at"] < time.time() + 3600 + limits.MARGIN + 60 and container.scheduler.fails.get(s["id"], 0) == 0
