"""Inbox numbers: messages per channel, time to answer, share the bot handled alone."""
import time


def _msg(container, vid, sender, at, status="ok", meta=None):
    mid = container.customers.add_message(vid, sender, "x", status=status, meta=meta)
    container.db.execute("UPDATE conv_messages SET created_at=? WHERE id=?", (at, mid))


def test_inbox_stats(client, container):
    now = time.time()
    zalo = container.customers.create_account("zalo_personal", "Zalo", None, {}, {})
    web = container.customers.create_account("webchat", "Web", None, {}, {})
    cid = container.customers.find_or_create_customer(zalo["id"], "u1", "Lan")
    a = container.customers.open_conversation(zalo["id"], "u1", cid, "Lan", "ai")["id"]
    b = container.customers.open_conversation(zalo["id"], "u2", cid, "Hùng", "ai")["id"]
    w = container.customers.open_conversation(web["id"], "s1", cid, "Khách web", "ai")["id"]
    me = container.customers.open_conversation(zalo["id"], "me", cid, "Tôi", "ai")["id"]

    t0 = now - 3600
    # a: two questions in a row, the bot answers 20 s after the first; later a second wait answered in 40 s
    _msg(container, a, "customer", t0)
    _msg(container, a, "customer", t0 + 5)
    _msg(container, a, "ai", t0 + 20)
    _msg(container, a, "customer", t0 + 100)
    _msg(container, a, "ai", t0 + 140)
    # b: handed to staff, who answers after 10 minutes; a failed bot reply does not count
    _msg(container, b, "customer", t0)
    _msg(container, b, "ai", t0 + 3, status="failed")
    _msg(container, b, "system", t0 + 4, meta={"t": "Chuyển cho nhân viên: {reason}", "v": {"reason": "giá sỉ"}})
    _msg(container, b, "human", t0 + 600)
    # w: still waiting
    _msg(container, w, "customer", now - 60)
    # an old message outside the period
    _msg(container, w, "customer", now - 30 * 86400)
    # the owner's own chat is not a customer
    container.owner.add_from_conversation(me)
    _msg(container, me, "customer", t0)

    s = client.get("/api/inbox/stats?days=7").json()
    assert s["customer_messages"] == 5 and s["replies"] == {"ai": 2, "human": 1}
    assert s["conversations"] == 3 and s["bot_only"] == 2 and s["bot_share"] == 67 and s["unanswered"] == 1
    assert s["median_wait_ai"] == 30 and s["median_wait_human"] == 600 and s["median_wait"] == 40
    assert s["within_5min"] == 67
    zl = next(c for c in s["channels"] if c["channel"] == "zalo_personal")
    assert zl["conversations"] == 2 and zl["customer"] == 4 and zl["human"] == 1
    assert len(s["series"]) == 7 and sum(d["customer"] for d in s["series"]) == 5
